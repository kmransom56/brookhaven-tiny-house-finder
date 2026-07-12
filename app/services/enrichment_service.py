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
    sources_used: List[str] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)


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
        sanitized = self._sanitize_address(address)
        if not sanitized:
            return None

        escaped = sanitized.replace("'", "''").upper()
        params = {
            "where": f"UPPER(SITEADDRESS) LIKE '%{escaped}%'",
            "outFields": "PARCELID,OWNERNME1,SITEADDRESS,USEDSCRP,PRTYDSCLP,ACRES,GISACRES",
            "returnGeometry": "false",
            "resultRecordCount": "5",
            "f": "json",
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(
                f"{self.parcels_url}/query", params=params, headers=self.headers
            )
            response.raise_for_status()
            data = response.json()
            features = data.get("features") or []
            if features:
                return features[0].get("attributes", {})
        return None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=8),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    )
    async def lookup_by_parcel_id(self, parcel_id: str) -> Optional[Dict[str, Any]]:
        sanitized = re.sub(r"[^a-zA-Z0-9\-_]", "", parcel_id.strip())
        if not sanitized:
            return None

        params = {
            "where": f"PARCELID = '{sanitized}'",
            "outFields": "PARCELID,OWNERNME1,SITEADDRESS,USEDSCRP,PRTYDSCLP,ACRES,GISACRES",
            "returnGeometry": "false",
            "f": "json",
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(
                f"{self.parcels_url}/query", params=params, headers=self.headers
            )
            response.raise_for_status()
            data = response.json()
            features = data.get("features") or []
            if features:
                return features[0].get("attributes", {})
        return None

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
                result.tax_district = parcel_attrs.get("PRTYDSCLP")
                acres_raw = parcel_attrs.get("ACRES") or parcel_attrs.get("GISACRES")
                if acres_raw is not None:
                    try:
                        result.official_acreage = float(acres_raw)
                    except (TypeError, ValueError):
                        pass
                result.raw["dekalb_parcel"] = parcel_attrs
                result.is_county_owned = self._is_county_owned(result.owner_name)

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
        lat = record.raw_data.get("lat") if record.raw_data else None
        lon = record.raw_data.get("lon") if record.raw_data else None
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
        return {
            "brookhaven_gis_zoning": brookhaven_ok,
            "dekalb_parcels_arcgis": dekalb_ok,
            "sources": {
                key: {"enabled": src.enabled, "url": src.service_url}
                for key, src in ENRICHMENT_SOURCES.items()
            },
        }


enrichment_service = PropertyEnrichmentService()
