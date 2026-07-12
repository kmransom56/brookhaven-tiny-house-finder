"""
Portal-specific listing adapters for LoopNet, Crexi, and DeKalb distressed feeds.
"""

from __future__ import annotations

import asyncio
import logging
import re
import urllib.request
from typing import AsyncGenerator, Dict, List, Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.core.config import settings
from app.scrapers.camofox_fetch import should_use_camofox_for_platform
from app.scrapers.distressed_data import DistressedDataCache
from app.scrapers.listing_adapter import BaseListingAdapter, SearchPageListingAdapter
from app.scrapers.normalized_record import NormalizedListingRecord, SourceType
from app.scrapers.platform_registry import ListingPlatformConfig

logger = logging.getLogger(__name__)

TAX_DUE_PATTERN = re.compile(r"\$[\d,]+(?:\.\d{2})?")
CITY_STATE_ZIP_PATTERN = re.compile(r"^(.+?),\s*([A-Za-z]{2})\s+(\d{5}(?:-\d{4})?)$")


def parse_tax_sale_html(html: str, source_url: str) -> List[NormalizedListingRecord]:
    """Parse the DeKalb tax commissioner public tax sale schedule table."""
    records: List[NormalizedListingRecord] = []
    soup = BeautifulSoup(html, "html.parser")
    table = _find_tax_sale_table(soup)
    if not table:
        return records

    for row in table.find_all("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
        if len(cells) < 15:
            continue

        sale_date = cells[0]
        parcel_id = cells[1]
        tax_sale_id = cells[3]
        owner = cells[4]
        address = cells[5]
        tax_due_raw = cells[14]
        price = _parse_tax_due(tax_due_raw)
        if not address or not parcel_id:
            continue

        city, state, zip_code = _split_address_parts(address)
        listing_url = f"{settings.dekalb_compass_url}?pin={parcel_id.replace(' ', '')}"
        record = NormalizedListingRecord(
            source="dekalb_tax_sale",
            source_type=SourceType.DISTRESSED,
            listing_url=listing_url,
            title=f"Tax sale {tax_sale_id} — {owner}"[:200],
            address_raw=address,
            city=city or "DeKalb County",
            county="DeKalb",
            state=state or "GA",
            zip=zip_code,
            price=price,
            property_type="land",
            parcel_id=parcel_id,
            status="tax_sale_scheduled",
            raw_data={
                "tax_sale_date": sale_date,
                "tax_sale_id": tax_sale_id,
                "owner": owner,
                "tax_due": tax_due_raw,
                "levy_type": cells[8],
                "source_page": source_url,
            },
        )
        records.append(record)
        DistressedDataCache.register_tax_sale(parcel_id, address)

    if records:
        DistressedDataCache.tax_sale_loaded = True
    return records


def _find_tax_sale_table(soup: BeautifulSoup):
    for table in soup.find_all("table"):
        header = table.find("th", string=re.compile(r"tax sale date", re.I))
        if header:
            return table
        data_rows = [
            row for row in table.find_all("tr") if len(row.find_all("td")) >= 15
        ]
        if len(data_rows) >= 5:
            return table
    return None


def _parse_tax_due(value: str) -> Optional[int]:
    match = TAX_DUE_PATTERN.search(value or "")
    if not match:
        return None
    clean = match.group(0).replace("$", "").replace(",", "")
    try:
        return int(float(clean))
    except ValueError:
        return None


def _split_address_parts(
    address: str,
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    match = CITY_STATE_ZIP_PATTERN.search(address.strip())
    if match:
        return match.group(1).strip(), match.group(2), match.group(3)
    upper = address.upper()
    if "BROOKHAVEN" in upper:
        return "Brookhaven", "GA", None
    if "DECATUR" in upper:
        return "Decatur", "GA", None
    return None, "GA", None


DEKALB_PUBLIC_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Referer": "https://dekalbtax.org/property-tax/tax-sales/",
}


def fetch_tax_sale_html_sync(listing_url: str) -> Optional[str]:
    """Fetch tax sale schedule HTML; urllib avoids httpx Tyler portal blocks."""
    request = urllib.request.Request(
        listing_url,
        headers=DEKALB_PUBLIC_HEADERS,
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.http_timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        if "page not registered" in html.lower():
            return None
        return html
    except Exception as exc:
        logger.warning("Tax sale HTML fetch error: %s", exc)
        return None


class BotProtectedSearchAdapter(SearchPageListingAdapter):
    """Search-page adapter with explicit bot-wall detection."""

    block_markers: tuple[str, ...] = ()
    blocked_status_codes: tuple[int, ...] = (403, 429, 503)

    async def _make_request(self, url: str) -> Optional[httpx.Response]:
        """Fetch with Camofox for consumer portals, then httpx fallback."""
        if not self.circuit_breaker.can_proceed():
            return None
        if not await self.check_robots_txt(url):
            logger.warning("Robots.txt disallows scraping: %s", url)
            return None

        await self.rate_limiter.wait()

        platform_key = getattr(self, "platform_key", None)
        if should_use_camofox_for_platform(platform_key):
            try:
                camofox_response = await self._fetch_via_camofox(url)
                if camofox_response is not None:
                    return camofox_response
            except Exception as exc:
                logger.warning(
                    "Camofox fetch failed for %s, falling back to httpx: %s",
                    url,
                    exc,
                )

        try:
            async with self.get_session() as session:
                response = await session.get(url)
                if response.status_code in self.blocked_status_codes:
                    return response
                response.raise_for_status()
                self.circuit_breaker.record_success()
                return response
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in self.blocked_status_codes:
                return exc.response
            logger.error("HTTP error %s for %s", exc.response.status_code, url)
            self.circuit_breaker.record_failure()
            return None
        except httpx.RequestError as exc:
            logger.error("Request error for %s: %s", url, exc)
            self.circuit_breaker.record_failure()
            return None
        except Exception as exc:
            logger.error("Unexpected error for %s: %s", url, exc)
            self.circuit_breaker.record_failure()
            return None

    def _response_blocked(self, response: httpx.Response) -> bool:
        if response.status_code in self.blocked_status_codes:
            return True
        lowered = response.text.lower()
        return any(marker in lowered for marker in self.block_markers)

    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        if not settings.enable_web_scraping:
            logger.info("Web scraping disabled for %s", self.platform_key)
            return

        max_pages = min(search_params.get("max_pages", 3), 10)
        try:
            for page in range(1, max_pages + 1):
                search_url = self._build_page_url(page)
                logger.info(
                    "Scraping %s page %s: %s", self.platform_key, page, search_url
                )
                try:
                    response = await self._make_request(search_url)
                    if not response:
                        logger.warning(
                            "%s unavailable for %s; graceful degradation",
                            self.platform_key,
                            search_url,
                        )
                        return
                    if self._response_blocked(response):
                        logger.warning(
                            "%s bot protection blocked %s (HTTP %s); "
                            "no API key configured — skipping",
                            self.platform_key,
                            search_url,
                            response.status_code,
                        )
                        return

                    records = self._parse_search_page(response.text, search_url)
                    if not records:
                        logger.info(
                            "%s returned no parseable listings on page %s",
                            self.platform_key,
                            page,
                        )
                        if page == 1:
                            return
                        break

                    for record in records:
                        yield record
                except Exception as exc:
                    logger.warning(
                        "%s scrape failed on page %s: %s; graceful degradation",
                        self.platform_key,
                        page,
                        exc,
                    )
                    return
        finally:
            await self.cleanup()


class LoopNetListingAdapter(BotProtectedSearchAdapter):
    """LoopNet commercial land search with Akamai bot-wall handling."""

    block_markers = ("access denied", "edgesuite.net", "please verify you are a human")

    def _find_listing_cards(self, soup: BeautifulSoup) -> List:
        selectors = [
            ("article", {"data-id": True}),
            ("div", {"class_": re.compile(r"placard|property-card|listing", re.I)}),
            ("a", {"href": re.compile(r"/property/|/Listing/", re.I)}),
        ]
        for tag, kwargs in selectors:
            found = soup.find_all(tag, **kwargs)
            if len(found) >= 1:
                return found
        return super()._find_listing_cards(soup)

    def _parse_card(self, card, fallback_url: str) -> Optional[NormalizedListingRecord]:
        record = super()._parse_card(card, fallback_url)
        if not record:
            return None
        record.property_type = "land"
        if record.listing_url and "loopnet.com" not in record.listing_url:
            record.listing_url = urljoin(self.config.base_url, record.listing_url)
        return record


class CrexiListingAdapter(BotProtectedSearchAdapter):
    """Crexi Georgia land search — public HTML only; login/API required for full data."""

    block_markers = (
        "just a moment",
        "cloudflare",
        "enable javascript and cookies",
        "cf-chl",
    )

    def _find_listing_cards(self, soup: BeautifulSoup) -> List:
        selectors = [
            (
                "div",
                {"class_": re.compile(r"property-card|listing-card|cui-card", re.I)},
            ),
            ("a", {"href": re.compile(r"/properties/\d+", re.I)}),
            ("article", {"data-cy": re.compile(r"property", re.I)}),
        ]
        for tag, kwargs in selectors:
            found = soup.find_all(tag, **kwargs)
            if len(found) >= 1:
                return found
        return super()._find_listing_cards(soup)


class DeKalbTaxSaleAdapter(BaseListingAdapter):
    """Ingest DeKalb County tax sale schedule from the tax commissioner portal."""

    def __init__(self, config: ListingPlatformConfig):
        super().__init__(config)
        self.source_type = SourceType.DISTRESSED

    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        if not settings.enable_web_scraping:
            return

        listing_url = settings.dekalb_tax_sale_listing_url
        logger.info("Fetching DeKalb tax sale list from %s", listing_url)
        try:
            response = await self._fetch_tax_sale_page(listing_url)
            if not response:
                logger.warning(
                    "DeKalb tax sale listing unavailable; trying PDF fallback"
                )
                records = await self._fetch_pdf_fallback()
            elif "page not registered" in response.text.lower():
                logger.warning(
                    "DeKalb tax sale portal rejected request; check Referer headers"
                )
                records = await self._fetch_pdf_fallback()
            elif "<table" not in response.text.lower():
                logger.warning(
                    "DeKalb tax sale page missing schedule table; trying PDF fallback"
                )
                records = await self._fetch_pdf_fallback()
            else:
                records = parse_tax_sale_html(response.text, listing_url)

            if not records:
                logger.warning("No DeKalb tax sale parcels parsed from public feeds")
                return

            max_records = search_params.get(
                "max_records", search_params.get("max_pages", 1) * 100
            )
            for record in records[:max_records]:
                yield record
        except Exception as exc:
            logger.warning(
                "DeKalb tax sale ingestion failed: %s; graceful degradation", exc
            )
        finally:
            await self.cleanup()

    async def _fetch_tax_sale_page(self, listing_url: str) -> Optional[httpx.Response]:
        html = await asyncio.to_thread(fetch_tax_sale_html_sync, listing_url)
        if html and "<table" in html.lower():
            request = httpx.Request("GET", listing_url)
            return httpx.Response(200, request=request, text=html)

        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=settings.http_timeout, follow_redirects=True
                ) as client:
                    response = await client.get(
                        listing_url, headers=DEKALB_PUBLIC_HEADERS
                    )
                    response.raise_for_status()
                    if "page not registered" in response.text.lower():
                        logger.warning(
                            "DeKalb tax sale portal returned unregistered page "
                            "(attempt %s, %s bytes)",
                            attempt + 1,
                            len(response.text),
                        )
                        if attempt < 2:
                            await asyncio.sleep(1 + attempt)
                            continue
                    return response
            except Exception as exc:
                logger.warning(
                    "DeKalb tax sale page fetch failed (attempt %s): %s",
                    attempt + 1,
                    exc,
                )
                if attempt < 2:
                    await asyncio.sleep(1 + attempt)
        return None

    async def _fetch_pdf_fallback(self) -> List[NormalizedListingRecord]:
        """PDF parsing is optional; log clearly when only HTML table is supported."""
        logger.info(
            "PDF tax sale list at %s requires pdf parser; HTML feed preferred",
            settings.dekalb_tax_sale_pdf_url,
        )
        return []


class DeKalbSurplusPropertyAdapter(BaseListingAdapter):
    """County-owned surplus parcels via public DeKalb GIS MapServer."""

    def __init__(self, config: ListingPlatformConfig):
        super().__init__(config)
        self.source_type = SourceType.DISTRESSED

    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        if not settings.enable_web_scraping:
            return

        max_records = min(
            search_params.get("max_records", search_params.get("max_pages", 1) * 50),
            500,
        )
        page_size = 100
        offset = 0
        emitted = 0
        headers = {
            **DEKALB_PUBLIC_HEADERS,
            "Accept": "application/json",
        }

        logger.info(
            "Querying DeKalb county-owned property layer: %s",
            settings.dekalb_county_owned_service,
        )

        try:
            async with httpx.AsyncClient(timeout=settings.http_timeout) as client:
                while emitted < max_records:
                    params = {
                        "where": "UPPER(OWNER) LIKE '%DEKALB COUNTY%'",
                        "outFields": (
                            "PARCELID,OWNER,SITEADDRESS,ACREAGE,LANDUSE,ZONING"
                        ),
                        "returnGeometry": "false",
                        "resultRecordCount": str(page_size),
                        "resultOffset": str(offset),
                        "f": "json",
                    }
                    response = await client.get(
                        f"{settings.dekalb_county_owned_service}/query",
                        params=params,
                        headers=headers,
                    )
                    response.raise_for_status()
                    data = response.json()
                    features = data.get("features") or []
                    if not features:
                        break

                    for feature in features:
                        if emitted >= max_records:
                            break
                        record = self._feature_to_record(feature.get("attributes", {}))
                        if record:
                            yield record
                            emitted += 1

                    if len(features) < page_size:
                        break
                    offset += page_size

            if emitted:
                DistressedDataCache.county_owned_loaded = True
                logger.info("Emitted %s DeKalb county-owned surplus parcels", emitted)
            else:
                logger.warning(
                    "DeKalb county-owned layer returned no parcels; "
                    "OpenGov ITB portal may require manual registration"
                )
        except Exception as exc:
            logger.warning(
                "DeKalb surplus property ingestion failed: %s; graceful degradation",
                exc,
            )
        finally:
            await self.cleanup()

    def _feature_to_record(self, attrs: Dict) -> Optional[NormalizedListingRecord]:
        parcel_id = (attrs.get("PARCELID") or "").strip()
        address = (attrs.get("SITEADDRESS") or "").strip()
        if not parcel_id or not address:
            return None

        acres = attrs.get("ACREAGE")
        lot_acres = float(acres) if acres is not None else None
        city, state, zip_code = _split_address_parts(address)
        listing_url = f"{settings.dekalb_surplus_property_url}#parcel-{parcel_id.replace(' ', '-')}"

        record = NormalizedListingRecord(
            source="dekalb_surplus_property",
            source_type=SourceType.DISTRESSED,
            listing_url=listing_url,
            title=f"County-owned surplus — {address}"[:200],
            address_raw=address,
            city=city or "DeKalb County",
            county="DeKalb",
            state=state or "GA",
            zip=zip_code,
            lot_acres=lot_acres,
            property_type="land",
            zoning_raw=attrs.get("ZONING"),
            parcel_id=parcel_id,
            status="county_owned_surplus",
            raw_data={
                "owner": attrs.get("OWNER"),
                "land_use": attrs.get("LANDUSE"),
                "data_source": settings.dekalb_county_owned_service,
                "procurement_portal": settings.dekalb_procurement_portal_url,
            },
        )
        DistressedDataCache.register_county_owned(parcel_id, address)
        return record
