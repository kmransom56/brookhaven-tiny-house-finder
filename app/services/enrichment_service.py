"""
Government and GIS enrichment services for parcel lookup and zoning validation.
"""

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings
from app.scrapers.distressed_data import DistressedDataCache
from app.scrapers.gsccca_client import (
    GSCCCACaptchaRequiredError,
    GSCCCAClientError,
    get_gsccca_client,
    latest_transfer_price,
    resolve_cookie_file,
)
from app.scrapers.normalized_record import NormalizedListingRecord
from app.scrapers.platform_registry import ENRICHMENT_SOURCES
from app.scrapers.portal_adapters import fetch_tax_sale_html_sync, parse_tax_sale_html
from app.services.arcgis_client import BrookhavenGISClient, ZoningInfo, gis_client

logger = logging.getLogger(__name__)


@dataclass
class EnrichmentResult:
    """Enrichment data attached to a scraped listing."""

    parcel_id: Optional[str] = None
    owner_name: Optional[str] = None
    site_address: Optional[str] = None
    use_description: Optional[str] = None
    tax_district: Optional[str] = None
    land_use_code: Optional[str] = None
    official_acreage: Optional[float] = None
    official_price: Optional[int] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    zoning: Optional[ZoningInfo] = None
    is_tax_sale: bool = False
    is_county_owned: bool = False
    tax_sale_reference: Optional[str] = None
    surplus_property_reference: Optional[str] = None
    pt61_transfer_count: int = 0
    latest_pt61_sale_price: Optional[int] = None
    sources_used: List[str] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)


PARCEL_OUT_FIELDS = (
    "PARCELID,OWNERNME1,SITEADDRESS,FULL_STREET_NAME,ADDRESS_NUMBER,"
    "USEDSCRP,CVTTXDSCRP,ACREAGE,ZONING,CITY,ZIP"
)

STREET_SUFFIX_MAP = {
    "pkwy": "parkway",
    "pkway": "parkway",
    "pky": "parkway",
    "dr": "drive",
    "rd": "road",
    "st": "street",
    "ave": "avenue",
    "blvd": "boulevard",
    "ln": "lane",
    "ct": "court",
    "cir": "circle",
    "pl": "place",
    "hwy": "highway",
}

DIRECTIONAL_TOKENS = {"n", "s", "e", "w", "ne", "nw", "se", "sw"}


class DeKalbParcelClient:
    """Client for DeKalb County parcel ArcGIS MapServer."""

    def __init__(self):
        self.parcels_url = settings.dekalb_parcels_service
        self.timeout = settings.http_timeout
        self.headers = {
            "User-Agent": settings.user_agent,
            "Accept": "application/json",
        }

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=8),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    )
    async def lookup_by_address(self, address: str) -> Optional[Dict[str, Any]]:
        for where_clause in self._address_query_variants(address):
            features = await self._query_parcels(where_clause, limit=5)
            if features:
                return self._pick_best_parcel_match(address, features)
        return None

    async def _query_parcels(
        self, where_clause: str, limit: int = 5
    ) -> List[Dict[str, Any]]:
        params = {
            "where": where_clause,
            "outFields": PARCEL_OUT_FIELDS,
            "returnGeometry": "false",
            "resultRecordCount": str(limit),
            "f": "json",
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(
                f"{self.parcels_url}/query", params=params, headers=self.headers
            )
            response.raise_for_status()
            data = response.json()
            return [
                feature.get("attributes", {})
                for feature in (data.get("features") or [])
                if feature.get("attributes")
            ]

    def _pick_best_parcel_match(
        self, address: str, features: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        target_number, target_street = self._parse_address_parts(address)
        if target_number and target_street:
            for attrs in features:
                if attrs.get(
                    "ADDRESS_NUMBER"
                ) == target_number and self._street_matches(
                    target_street, attrs.get("FULL_STREET_NAME") or ""
                ):
                    return attrs
        return features[0]

    def _address_query_variants(self, address: str) -> List[str]:
        number, street = self._parse_address_parts(address)
        variants: List[str] = []
        if number and street:
            escaped_street = street.replace("'", "''")
            variants.append(
                f"ADDRESS_NUMBER = {number} AND "
                f"UPPER(FULL_STREET_NAME) LIKE '%{escaped_street.upper()}%'"
            )
        sanitized = self._sanitize_address(address)
        if sanitized:
            tokens = [
                STREET_SUFFIX_MAP.get(token.lower(), token)
                for token in re.split(r"[\s,]+", sanitized.upper())
                if token
                and token not in {"GA", "USA", "BROOKHAVEN", "ATLANTA", "DEKALB"}
                and token not in DIRECTIONAL_TOKENS
                and not re.fullmatch(r"\d{5}", token)
            ]
            if len(tokens) >= 2:
                condensed = "%".join(tokens[:4])
                variants.append(f"UPPER(SITEADDRESS) LIKE '%{condensed}%'")
        return variants

    def _parse_address_parts(self, address: str) -> tuple[Optional[int], Optional[str]]:
        cleaned = re.sub(r"\s+", " ", (address or "").strip())
        cleaned = re.split(r",", cleaned)[0]
        match = re.match(
            r"^(\d+(?:-[A-Z0-9]+)?)\s+(.+)$",
            cleaned,
            flags=re.IGNORECASE,
        )
        if not match:
            return None, None
        number_raw, street_raw = match.group(1), match.group(2)
        number_match = re.match(r"^(\d+)", number_raw)
        if not number_match:
            return None, None
        number = int(number_match.group(1))
        street_tokens = [
            token.upper()
            for token in re.split(r"\s+", street_raw)
            if token and token.upper() not in DIRECTIONAL_TOKENS
        ]
        if not street_tokens:
            return number, None
        normalized: List[str] = []
        for token in street_tokens:
            bare = re.sub(r"[^A-Z0-9]", "", token)
            normalized.append(STREET_SUFFIX_MAP.get(bare.lower(), bare.title()))
        street_core = " ".join(normalized)
        # DeKalb FULL_STREET_NAME omits directionals; match on number + core name.
        core_tokens = normalized[:-1] if len(normalized) > 1 else normalized
        return number, " ".join(core_tokens) if core_tokens else street_core

    def _street_matches(self, target_street: str, full_street_name: str) -> bool:
        target = target_street.upper()
        candidate = (full_street_name or "").upper()
        target_tokens = target.split()
        return all(token in candidate for token in target_tokens[:2])

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=8),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    )
    async def lookup_by_parcel_id(self, parcel_id: str) -> Optional[Dict[str, Any]]:
        sanitized = parcel_id.strip().replace("'", "''")
        if not sanitized:
            return None

        features = await self._query_parcels(f"PARCELID = '{sanitized}'", limit=1)
        return features[0] if features else None

    async def test_connection(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    f"{self.parcels_url}?f=json", headers=self.headers
                )
                response.raise_for_status()
                data = response.json()
                return isinstance(data, dict) and "fields" in data
        except Exception as exc:
            logger.error("DeKalb parcels service unavailable: %s", exc)
            return False

    def _sanitize_address(self, address: str) -> Optional[str]:
        if not address:
            return None
        cleaned = re.sub(r"\s+", " ", address.strip())
        if len(cleaned) < 5:
            return None
        return cleaned[:120]


class PropertyEnrichmentService:
    """
    Coordinates government/GIS enrichment sources for listing validation.
    Not a listing scraper — enriches scraped lots with parcel and zoning data.
    """

    def __init__(
        self,
        brookhaven_gis: Optional[BrookhavenGISClient] = None,
        dekalb_parcels: Optional[DeKalbParcelClient] = None,
    ):
        self.brookhaven_gis = brookhaven_gis or gis_client
        self.dekalb_parcels = dekalb_parcels or DeKalbParcelClient()

    async def enrich_listing(
        self,
        address: str,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        parcel_id: Optional[str] = None,
    ) -> EnrichmentResult:
        result = EnrichmentResult()
        result.sources_used = []

        if settings.enable_arcgis_queries:
            parcel_attrs = None
            if parcel_id:
                parcel_attrs = await self.dekalb_parcels.lookup_by_parcel_id(parcel_id)
                if parcel_attrs:
                    result.sources_used.append("dekalb_parcels_arcgis")

            if not parcel_attrs and address:
                parcel_attrs = await self.dekalb_parcels.lookup_by_address(address)
                if parcel_attrs:
                    result.sources_used.extend(
                        ["dekalb_parcels_arcgis", "dekalb_compass"]
                    )

            if parcel_attrs:
                result.parcel_id = parcel_attrs.get("PARCELID")
                result.owner_name = parcel_attrs.get("OWNERNME1")
                result.site_address = parcel_attrs.get("SITEADDRESS")
                result.use_description = parcel_attrs.get("USEDSCRP")
                result.land_use_code = parcel_attrs.get("USEDSCRP")
                result.tax_district = parcel_attrs.get("CVTTXDSCRP")
                acres_raw = parcel_attrs.get("ACREAGE")
                if acres_raw is not None:
                    try:
                        result.official_acreage = float(acres_raw)
                    except (TypeError, ValueError):
                        pass
                result.raw["dekalb_parcel"] = parcel_attrs
                result.is_county_owned = self._is_county_owned(result.owner_name)
                if not result.zoning and parcel_attrs.get("ZONING"):
                    result.zoning = ZoningInfo(
                        zoning_district=str(parcel_attrs.get("ZONING")),
                        parcel_id=result.parcel_id,
                        raw_data={"source": "dekalb_parcels_arcgis", "fallback": True},
                    )
                    result.sources_used.append("dekalb_parcel_zoning")

            try:
                if lat is not None and lon is not None:
                    zoning = await self.brookhaven_gis.get_zoning_by_coordinates(
                        lat, lon
                    )
                else:
                    lookup_address = result.site_address or address
                    zoning = await self.brookhaven_gis.get_zoning_by_address(
                        lookup_address
                    )

                if zoning:
                    result.zoning = zoning
                    result.sources_used.extend(
                        ["brookhaven_gis_zoning", "brookhaven_zoning_map"]
                    )
                    if not result.parcel_id and zoning.parcel_id:
                        result.parcel_id = zoning.parcel_id
            except Exception as exc:
                logger.warning("Zoning enrichment failed for %s: %s", address, exc)

        await self._enrich_gsccca_pt61(result, address)

        result.tax_sale_reference = ENRICHMENT_SOURCES["dekalb_tax_sale"].service_url
        result.surplus_property_reference = ENRICHMENT_SOURCES[
            "dekalb_surplus_property"
        ].service_url
        result.raw["dekalb_property_maps"] = ENRICHMENT_SOURCES[
            "dekalb_property_maps"
        ].service_url
        await self._ensure_distressed_cache()
        result.is_tax_sale = result.is_tax_sale or self._check_tax_sale_flag(
            result.parcel_id, address
        )
        if not result.is_county_owned:
            result.is_county_owned = DistressedDataCache.is_county_owned(
                result.parcel_id, result.site_address or address
            )

        return result

    async def _enrich_gsccca_pt61(self, result: EnrichmentResult, address: str) -> None:
        """PT-61 transfer history via GSCCCA Premium (optional; requires subscription)."""
        if not settings.enable_gsccca_enrichment:
            return
        client = get_gsccca_client()
        if not client.configured:
            return
        lookup_address = result.site_address or address
        if not lookup_address:
            return
        try:
            search = await client.search_pt61_by_address(lookup_address)
        except GSCCCACaptchaRequiredError as exc:
            logger.warning("GSCCCA PT-61 search skipped for %s: %s", address, exc)
            return
        except GSCCCAClientError as exc:
            logger.warning("GSCCCA PT-61 search skipped for %s: %s", address, exc)
            return
        except Exception as exc:
            logger.warning("GSCCCA PT-61 search failed for %s: %s", address, exc)
            return

        if search.error and not search.transfers:
            logger.info("GSCCCA PT-61: %s — %s", lookup_address, search.error)
            return

        result.pt61_transfer_count = search.result_count
        result.sources_used.append("gsccca_real_estate_index")
        result.raw["gsccca_pt61"] = {
            "search_address": search.search_address,
            "transfers": [
                {
                    "sale_date": t.sale_date,
                    "consideration": t.consideration,
                    "property_address": t.property_address,
                    "buyer": t.buyer,
                    "seller": t.seller,
                    "document_number": t.document_number,
                }
                for t in search.transfers
            ],
        }
        latest_price = latest_transfer_price(search.transfers)
        if latest_price is not None:
            result.latest_pt61_sale_price = latest_price
            if result.official_price is None:
                result.official_price = latest_price

    async def _ensure_distressed_cache(self) -> None:
        """Lazy-load tax sale schedule when enrichment runs before scrapers."""
        if DistressedDataCache.tax_sale_loaded:
            return
        listing_url = settings.dekalb_tax_sale_listing_url
        try:
            html = await asyncio.to_thread(fetch_tax_sale_html_sync, listing_url)
            if html:
                parse_tax_sale_html(html, listing_url)
        except Exception as exc:
            logger.warning("Could not preload DeKalb tax sale cache: %s", exc)

    async def enrich_record(self, record: NormalizedListingRecord) -> EnrichmentResult:
        """Enrich a normalized listing record after scrape/dedupe."""
        lat = None
        lon = None
        if record.raw_data:
            lat = record.raw_data.get("lat") or record.raw_data.get("latitude")
            lon = record.raw_data.get("lon") or record.raw_data.get("longitude")
        result = await self.enrich_listing(
            address=record.address_raw,
            lat=lat,
            lon=lon,
            parcel_id=record.parcel_id,
        )
        if record.source_type.value == "distressed":
            if "tax_sale" in record.source:
                result.is_tax_sale = True
            if "county" in record.source or "surplus" in record.source:
                result.is_county_owned = True
        return result

    def _is_county_owned(self, owner_name: Optional[str]) -> bool:
        if not owner_name:
            return False
        owner_upper = owner_name.upper()
        county_markers = (
            "DEKALB COUNTY",
            "COUNTY OF DEKALB",
            "CITY OF BROOKHAVEN",
            "BROOKHAVEN CITY",
        )
        return any(marker in owner_upper for marker in county_markers)

    def _check_tax_sale_flag(self, parcel_id: Optional[str], address: str) -> bool:
        """Check distressed tax sale registry populated from official feed."""
        return DistressedDataCache.is_tax_sale(parcel_id, address)

    async def health_check(self) -> Dict[str, Any]:
        brookhaven_ok = await self.brookhaven_gis.test_connection()
        dekalb_ok = await self.dekalb_parcels.test_connection()
        gsccca_status: Dict[str, Any] = {
            "configured": get_gsccca_client().configured,
            "cookie_file": str(resolve_cookie_file()),
        }
        if get_gsccca_client().configured and settings.enable_gsccca_enrichment:
            gsccca_status.update(await get_gsccca_client().test_connection())
        return {
            "brookhaven_gis_zoning": brookhaven_ok,
            "dekalb_parcels_arcgis": dekalb_ok,
            "gsccca_pt61": gsccca_status,
            "sources": {
                key: {"enabled": src.enabled, "url": src.service_url}
                for key, src in ENRICHMENT_SOURCES.items()
            },
        }


enrichment_service = PropertyEnrichmentService()
