"""
Listing adapter protocol and base helpers for normalized record emission.
"""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from typing import AsyncGenerator, Dict, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.core.config import settings
from app.scrapers.listings_scraper import BaseScraper, ListingData
from app.scrapers.normalized_record import NormalizedListingRecord, SourceType
from app.scrapers.platform_registry import ListingPlatformConfig

logger = logging.getLogger(__name__)

PRICE_PATTERN = re.compile(r"\$[\d,]+(?:\.\d{2})?|\$[\d.]+[kKmM]")
ACRES_PATTERN = re.compile(r"(\d+\.?\d*)\s*(?:acres?|ac\.?)", re.I)
SQFT_PATTERN = re.compile(r"(\d[\d,]*)\s*(?:sq\.?\s*ft|sqft)", re.I)
ADDRESS_PATTERN = re.compile(r"\d+\s+[A-Za-z0-9\s,.-]+(?:,\s*[A-Za-z\s]+)?")


class ListingAdapter(ABC):
    """Protocol for adapters that emit NormalizedListingRecord into the shared pipeline."""

    platform_key: str
    source_type: SourceType = SourceType.LISTING

    @abstractmethod
    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        """Yield normalized records for this source."""
        raise NotImplementedError
        yield  # pragma: no cover


class BaseListingAdapter(BaseScraper, ListingAdapter):
    """Shared HTTP + parsing helpers for portal adapters."""

    def __init__(self, config: ListingPlatformConfig):
        super().__init__(config.name, config.base_url, platform_key=config.key)
        self.config = config
        self.platform_key = config.key
        self.source_type = SourceType.LISTING

    def _build_page_url(self, page: int) -> str:
        template = self.config.search_url
        if page <= 1 and "{page}" not in template:
            return template
        if "{page}" in template:
            return template.format(page=page)
        separator = "&" if "?" in template else "?"
        return f"{template}{separator}page={page}"

    def _extract_price(self, text: str) -> Optional[int]:
        match = PRICE_PATTERN.search(text or "")
        if not match:
            return None
        raw = match.group(0)
        clean = re.sub(r"[$,\s]", "", raw.lower())
        try:
            if clean.endswith("k"):
                return int(float(clean[:-1]) * 1000)
            if clean.endswith("m"):
                return int(float(clean[:-1]) * 1_000_000)
            value = int(float(clean))
            if 1000 <= value <= 10_000_000:
                return value
        except ValueError:
            return None
        return None

    def _extract_acres(self, text: str) -> Optional[float]:
        match = ACRES_PATTERN.search(text or "")
        if not match:
            return None
        try:
            return float(match.group(1))
        except ValueError:
            return None

    def _extract_sqft(self, text: str) -> Optional[float]:
        match = SQFT_PATTERN.search(text or "")
        if not match:
            return None
        try:
            return float(match.group(1).replace(",", ""))
        except ValueError:
            return None

    def _extract_address(self, card, text: str) -> Optional[str]:
        for selector in (
            {"class_": re.compile(r"address|location|street", re.I)},
            {"data-testid": re.compile(r"address", re.I)},
            {"itemprop": "streetAddress"},
        ):
            elem = card.find(["div", "span", "p", "h2", "h3", "a"], selector)
            if elem:
                candidate = elem.get_text(strip=True)
                if len(candidate) >= 5:
                    return candidate[:200]
        match = ADDRESS_PATTERN.search(text or "")
        if match:
            return match.group(0)[:200]
        return None

    def _extract_link(self, card, fallback_url: str) -> str:
        link = card if card.name == "a" else card.find("a", href=True)
        if link and link.get("href"):
            href = link["href"]
            if href.startswith("http"):
                return href
            return urljoin(self.config.base_url, href)
        return fallback_url

    def _to_normalized(
        self,
        *,
        address: str,
        listing_url: str,
        price: Optional[int] = None,
        lot_acres: Optional[float] = None,
        lot_sqft: Optional[float] = None,
        title: Optional[str] = None,
        broker: Optional[str] = None,
        parcel_id: Optional[str] = None,
        raw_data: Optional[Dict] = None,
        source_type: Optional[SourceType] = None,
    ) -> Optional[NormalizedListingRecord]:
        if not address:
            return None
        if not price and not lot_acres and not lot_sqft:
            return None
        return NormalizedListingRecord(
            source=self.platform_key,
            source_type=source_type or self.source_type,
            listing_url=listing_url,
            title=title,
            address_raw=address,
            city="Brookhaven",
            county="DeKalb",
            state="GA",
            price=price,
            lot_acres=lot_acres,
            lot_sqft=lot_sqft,
            property_type="land",
            parcel_id=parcel_id,
            broker=broker,
            status="active",
            raw_data=raw_data,
        )

    def listing_data_to_normalized(
        self, listing: ListingData
    ) -> NormalizedListingRecord:
        """Convert legacy ListingData to normalized record."""
        return NormalizedListingRecord(
            source=self.platform_key,
            source_type=self.source_type,
            listing_url=listing.source_url,
            title=listing.description[:200] if listing.description else None,
            address_raw=listing.address,
            city="Brookhaven",
            county="DeKalb",
            state="GA",
            price=listing.price,
            lot_acres=listing.acres,
            parcel_id=listing.mls_id,
            broker=None,
            status="active",
            last_seen_at=listing.scraped_at,
            raw_data=listing.raw_data,
        )

    def normalized_to_listing_data(
        self, record: NormalizedListingRecord
    ) -> ListingData:
        """Backward-compatible conversion for legacy consumers."""
        return ListingData(
            address=record.display_address(),
            price=record.price,
            acres=record.lot_acres,
            source_url=record.listing_url,
            source_platform=self.config.name,
            description=record.title,
            mls_id=record.parcel_id,
            lat=record.raw_data.get("lat") if record.raw_data else None,
            lon=record.raw_data.get("lon") if record.raw_data else None,
            raw_data=record.raw_data,
            scraped_at=record.last_seen_at,
        )


class SearchPageListingAdapter(BaseListingAdapter):
    """Generic HTML search-page adapter."""

    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        if not settings.enable_web_scraping:
            logger.info("Web scraping disabled for %s", self.platform_key)
            return

        import asyncio

        max_pages = min(search_params.get("max_pages", 3), 10)
        consecutive_empty = 0

        try:
            for page in range(1, max_pages + 1):
                search_url = self._build_page_url(page)
                logger.info(
                    "Scraping %s page %s: %s", self.platform_key, page, search_url
                )
                try:
                    response = await self._make_request(search_url)
                    if not response:
                        consecutive_empty += 1
                        if consecutive_empty >= 2:
                            break
                        continue

                    records = self._parse_search_page(response.text, search_url)
                    if not records:
                        consecutive_empty += 1
                        if consecutive_empty >= 2:
                            break
                        continue

                    consecutive_empty = 0
                    for record in records:
                        yield record
                        await asyncio.sleep(0.1)
                except Exception as exc:
                    logger.error(
                        "Error scraping %s page %s: %s",
                        self.platform_key,
                        page,
                        exc,
                    )
                    consecutive_empty += 1
        finally:
            await self.cleanup()

    def _parse_search_page(
        self, html: str, source_url: str
    ) -> List[NormalizedListingRecord]:
        records: List[NormalizedListingRecord] = []
        soup = BeautifulSoup(html, "html.parser")
        cards = self._find_listing_cards(soup)
        for card in cards[:50]:
            record = self._parse_card(card, source_url)
            if record:
                records.append(record)
        records.extend(self._extract_json_ld(soup, source_url))
        return self._dedupe_by_url(records)

    def _find_listing_cards(self, soup: BeautifulSoup) -> List:
        selectors = [
            ("article", {}),
            ("div", {"class_": re.compile(r"property|listing|result|card", re.I)}),
            ("li", {"class_": re.compile(r"property|listing|result", re.I)}),
            ("a", {"href": re.compile(r"/property/|/listing/|/land/", re.I)}),
        ]
        for tag, kwargs in selectors:
            found = soup.find_all(tag, **kwargs)
            if len(found) >= 2:
                return found
        return []

    def _parse_card(self, card, fallback_url: str) -> Optional[NormalizedListingRecord]:
        text = card.get_text(" ", strip=True)
        address = self._extract_address(card, text)
        if not address:
            return None
        price = self._extract_price(text)
        acres = self._extract_acres(text)
        sqft = self._extract_sqft(text)
        listing_url = self._extract_link(card, fallback_url)
        return self._to_normalized(
            address=address,
            listing_url=listing_url,
            price=price,
            lot_acres=acres,
            lot_sqft=sqft,
            title=text[:200] if text else None,
            raw_data={"card_text": text[:500]} if text else None,
        )

    def _extract_json_ld(
        self, soup: BeautifulSoup, source_url: str
    ) -> List[NormalizedListingRecord]:
        import json

        records: List[NormalizedListingRecord] = []
        for script in soup.find_all("script", type="application/ld+json"):
            if not script.string:
                continue
            try:
                data = json.loads(script.string)
            except json.JSONDecodeError:
                continue
            items = data if isinstance(data, list) else [data]
            for item in items:
                if item.get("@type") not in (
                    "RealEstateListing",
                    "Product",
                    "Offer",
                    "House",
                ):
                    continue
                name = item.get("name") or item.get("address", {}).get("streetAddress")
                if not name:
                    continue
                offers = item.get("offers") or {}
                price_raw = offers.get("price") if isinstance(offers, dict) else None
                price = self._extract_price(str(price_raw)) if price_raw else None
                url = item.get("url") or source_url
                if url and not url.startswith("http"):
                    url = urljoin(self.config.base_url, url)
                record = self._to_normalized(
                    address=str(name)[:200],
                    listing_url=url,
                    price=price,
                    raw_data={"json_ld": item},
                )
                if record:
                    records.append(record)
        return records

    def _dedupe_by_url(
        self, records: List[NormalizedListingRecord]
    ) -> List[NormalizedListingRecord]:
        seen = set()
        unique: List[NormalizedListingRecord] = []
        for record in records:
            if record.listing_url in seen:
                continue
            seen.add(record.listing_url)
            unique.append(record)
        return unique


class StubListingAdapter(BaseListingAdapter):
    """Placeholder adapter for sources not yet fully implemented."""

    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        if not settings.enable_web_scraping:
            return
        logger.info(
            "Adapter for %s not yet implemented; search URL: %s (%s)",
            self.platform_key,
            self.config.search_url,
            self.config.notes or "stub",
        )
        return
        yield  # pragma: no cover


class ZillowListingAdapter(BaseListingAdapter):
    """Zillow land adapter with anti-bot graceful degradation."""

    def __init__(self, config: ListingPlatformConfig):
        super().__init__(config)
        self._search_adapter = SearchPageListingAdapter(config)

    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        if not settings.enable_web_scraping:
            return

        logger.info(
            "Attempting Zillow scrape for %s (anti-bot may block)",
            self.platform_key,
        )
        try:
            response = await self._make_request(self.config.search_url)
            if not response:
                logger.warning(
                    "Zillow blocked or unavailable for %s; skipping",
                    self.platform_key,
                )
                return
            if "captcha" in response.text.lower():
                logger.warning(
                    "Zillow anti-bot detected for %s; skipping",
                    self.platform_key,
                )
                return
            records = self._search_adapter._parse_search_page(
                response.text, self.config.search_url
            )
            for record in records:
                yield record
        except Exception as exc:
            logger.warning(
                "Zillow scrape failed for %s: %s; graceful degradation",
                self.platform_key,
                exc,
            )
        finally:
            await self.cleanup()
