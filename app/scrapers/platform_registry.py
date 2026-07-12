"""
Platform registry for land/lot listing portals and government enrichment sources.

Only sources that work reliably without Kasada/Akamai bot walls or paid proxies
are registered as active listing platforms.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional


class PlatformKind(str, Enum):
    LISTING = "listing"
    ENRICHMENT = "enrichment"


class ScraperImplementation(str, Enum):
    SEARCH_PAGE = "search_page"
    RENTCAST = "rentcast"
    DEKALB_TAX_SALE = "dekalb_tax_sale"
    DEKALB_SURPLUS = "dekalb_surplus"
    STUB = "stub"


@dataclass(frozen=True)
class ListingPlatformConfig:
    key: str
    name: str
    base_url: str
    search_url: str
    location_label: str
    implementation: ScraperImplementation
    notes: str = ""
    rate_limited: bool = False
    requires_api_key: bool = False
    enabled: bool = True
    page_param: str = "pg-{page}"
    max_pages_default: int = 3


@dataclass(frozen=True)
class EnrichmentSourceConfig:
    key: str
    name: str
    kind: PlatformKind = PlatformKind.ENRICHMENT
    service_url: str = ""
    description: str = ""
    requires_api_key: bool = False
    enabled: bool = True


LISTING_PLATFORM_PRIORITY: List[str] = [
    "dekalb_tax_sale",
    "dekalb_surplus_property",
    "rentcast",
    "landsearch",
    "landwatch",
    "land_com",
    "landandfarm",
    "byowner",
]


LISTING_PLATFORMS: Dict[str, ListingPlatformConfig] = {
    "landsearch": ListingPlatformConfig(
        key="landsearch",
        name="LandSearch Brookhaven",
        base_url="https://www.landsearch.com",
        search_url="https://www.landsearch.com/properties/brookhaven-ga",
        location_label="Brookhaven, GA",
        implementation=ScraperImplementation.SEARCH_PAGE,
    ),
    "landwatch": ListingPlatformConfig(
        key="landwatch",
        name="LandWatch DeKalb County",
        base_url="https://www.landwatch.com",
        search_url=(
            "https://www.landwatch.com/dekalb-county-georgia-land-for-sale/page-{page}"
        ),
        location_label="DeKalb County, GA",
        implementation=ScraperImplementation.SEARCH_PAGE,
        page_param="page-{page}",
    ),
    "land_com": ListingPlatformConfig(
        key="land_com",
        name="Land.com DeKalb County",
        base_url="https://www.land.com",
        search_url="https://www.land.com/Georgia/DeKalb-County/",
        location_label="DeKalb County, GA",
        implementation=ScraperImplementation.SEARCH_PAGE,
    ),
    "landandfarm": ListingPlatformConfig(
        key="landandfarm",
        name="Land And Farm DeKalb County",
        base_url="https://www.landandfarm.com",
        search_url=(
            "https://www.landandfarm.com/search/Georgia/DeKalb-County/page-{page}/"
        ),
        location_label="DeKalb County, GA",
        implementation=ScraperImplementation.SEARCH_PAGE,
        page_param="page-{page}/",
    ),
    "byowner": ListingPlatformConfig(
        key="byowner",
        name="ByOwner DeKalb County Land",
        base_url="https://www.byowner.com",
        search_url="https://www.byowner.com/georgia/dekalb-county/land",
        location_label="DeKalb County, GA",
        implementation=ScraperImplementation.SEARCH_PAGE,
    ),
    "dekalb_tax_sale": ListingPlatformConfig(
        key="dekalb_tax_sale",
        name="DeKalb County Tax Sale List",
        base_url="https://dekalbtax.org",
        search_url=(
            "https://publicaccess.dekalbtax.org/forms/htmlframe.aspx"
            "?mode=content/search/tax_sale_listing.html"
        ),
        location_label="DeKalb County, GA",
        implementation=ScraperImplementation.DEKALB_TAX_SALE,
        notes="Public HTML schedule via DeKalb Tax Commissioner portal",
    ),
    "dekalb_surplus_property": ListingPlatformConfig(
        key="dekalb_surplus_property",
        name="DeKalb County-Owned Surplus Property",
        base_url="https://dekalbcountyga.gov",
        search_url=(
            "https://dekalbcountyga.gov/departments/gis/surplus-county-property"
        ),
        location_label="DeKalb County, GA",
        implementation=ScraperImplementation.DEKALB_SURPLUS,
        notes="County_Owned_Property ArcGIS layer; OpenGov ITB portal login-walled",
    ),
    "rentcast": ListingPlatformConfig(
        key="rentcast",
        name="RentCast Active Sale Listings",
        base_url="https://api.rentcast.io",
        search_url="https://api.rentcast.io/v1/listings/sale",
        location_label="Brookhaven, GA (Land)",
        implementation=ScraperImplementation.RENTCAST,
        notes=(
            "Licensed API; free Developer plan (50 requests/month). "
            "Land listings only for tiny-house lot search. Set RENTCAST_API_KEY in .env."
        ),
        requires_api_key=True,
    ),
}


ENRICHMENT_SOURCES: Dict[str, EnrichmentSourceConfig] = {
    "dekalb_compass": EnrichmentSourceConfig(
        key="dekalb_compass",
        name="DeKalb COMPASS Property Search",
        service_url="https://gis.dekalbcountyga.gov/compass/",
        description="Parcel lookup and owner verification via COMPASS",
    ),
    "dekalb_parcels_arcgis": EnrichmentSourceConfig(
        key="dekalb_parcels_arcgis",
        name="DeKalb Parcels ArcGIS MapServer",
        service_url=(
            "https://dcgis.dekalbcountyga.gov/hosted/rest/services/"
            "Parcels/MapServer/0"
        ),
        description="Tax parcel geometry and attributes",
    ),
    "dekalb_property_maps": EnrichmentSourceConfig(
        key="dekalb_property_maps",
        name="DeKalb Property Data and Maps",
        service_url="https://www.dekalbcountyga.gov/property-data-maps",
        description="County property data portal reference",
    ),
    "brookhaven_zoning_map": EnrichmentSourceConfig(
        key="brookhaven_zoning_map",
        name="Brookhaven Official Zoning Map",
        service_url="https://maps.brookhavenga.gov/arcgis/rest/services",
        description="Official Brookhaven zoning map services",
    ),
    "brookhaven_gis_zoning": EnrichmentSourceConfig(
        key="brookhaven_gis_zoning",
        name="Brookhaven GIS Zoning Services",
        service_url=(
            "https://maps.brookhavenga.gov/arcgis/rest/services/"
            "LandUsePlanning/LandUsePlanning/MapServer"
        ),
        description="Zoning district validation via ArcGIS",
    ),
    "dekalb_landmark_deeds": EnrichmentSourceConfig(
        key="dekalb_landmark_deeds",
        name="DeKalb Landmark Official Records",
        service_url="https://deeds.dekalbcountyga.gov/LandmarkWeb",
        description="County recorded deeds, plats, and legal search by parcel id",
    ),
    "gsccca_real_estate_index": EnrichmentSourceConfig(
        key="gsccca_real_estate_index",
        name="GSCCCA Georgia Real Estate Index",
        service_url="https://search.gsccca.org/PT61Premium/AddressSearch.aspx",
        description=(
            "Statewide deed/lien/plat/PT-61 index since 1999. Enrichment only — "
            "not active listings. Premium PT-61 address search ($29.95/mo) via "
            "GSCCCA_USERNAME/GSCCCA_PASSWORD; eFiling SOAP is submission-only."
        ),
        requires_api_key=True,
    ),
    "dekalb_tax_commissioner": EnrichmentSourceConfig(
        key="dekalb_tax_commissioner",
        name="DeKalb Tax Commissioner Property Search",
        service_url="https://publicaccess.dekalbtax.org/Search/Properties.aspx",
        description="Assessor parcel profile: zoning code, land use, acreage, owner",
    ),
    "dekalb_tax_sale": EnrichmentSourceConfig(
        key="dekalb_tax_sale",
        name="DeKalb County Tax Sale List",
        service_url=(
            "https://publicaccess.dekalbtax.org/forms/htmlframe.aspx"
            "?mode=content/search/tax_sale_listing.html"
        ),
        description="Tax sale property schedule for enrichment flags",
    ),
    "dekalb_surplus_property": EnrichmentSourceConfig(
        key="dekalb_surplus_property",
        name="DeKalb County-Owned Surplus Property",
        service_url=(
            "https://dekalbcountyga.gov/departments/gis/surplus-county-property"
        ),
        description="County-owned surplus parcels via GIS + OpenGov ITB process",
    ),
}


def get_listing_platform_keys() -> List[str]:
    return [key for key in LISTING_PLATFORM_PRIORITY if key in LISTING_PLATFORMS] + [
        key for key in LISTING_PLATFORMS if key not in LISTING_PLATFORM_PRIORITY
    ]


def get_all_platform_keys() -> List[str]:
    return get_listing_platform_keys() + list(ENRICHMENT_SOURCES.keys())


def get_listing_platform(key: str) -> Optional[ListingPlatformConfig]:
    return LISTING_PLATFORMS.get(key)


def resolve_platform_filter(platforms: Optional[List[str]]) -> List[str]:
    """Resolve platform filter for listing scrapers."""
    if not platforms:
        return get_listing_platform_keys()
    if "all" in platforms:
        return get_listing_platform_keys()
    return [p for p in platforms if p in LISTING_PLATFORMS]


def platforms_for_api() -> Dict[str, List[dict]]:
    """Serialize platform registry for API responses."""
    listings = [
        {
            "key": p.key,
            "name": p.name,
            "search_url": p.search_url,
            "location": p.location_label,
            "implementation": p.implementation.value,
            "rate_limited": p.rate_limited,
            "requires_api_key": p.requires_api_key,
            "enabled": p.enabled,
            "notes": p.notes,
        }
        for p in LISTING_PLATFORMS.values()
    ]
    enrichment = [
        {
            "key": s.key,
            "name": s.name,
            "service_url": s.service_url,
            "description": s.description,
            "requires_api_key": s.requires_api_key,
            "enabled": s.enabled,
        }
        for s in ENRICHMENT_SOURCES.values()
    ]
    return {"listing": listings, "enrichment": enrichment}
