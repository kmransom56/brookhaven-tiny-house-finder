"""
Platform registry for land/lot listing portals and government enrichment sources.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional


class PlatformKind(str, Enum):
    LISTING = "listing"
    ENRICHMENT = "enrichment"


class ScraperImplementation(str, Enum):
    REALTOR = "realtor"
    ZILLOW = "zillow"
    SEARCH_PAGE = "search_page"
    LOOPNET = "loopnet"
    CREXI = "crexi"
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
    "zillow_brookhaven",
    "zillow_dekalb",
    "realtor",
    "trulia",
    "homes_com",
    "landsearch",
    "landwatch",
    "land_com",
    "landandfarm",
    "loopnet",
    "loopnet_commercial",
    "crexi",
    "byowner",
    "dekalb_tax_sale",
    "dekalb_surplus_property",
]


LISTING_PLATFORMS: Dict[str, ListingPlatformConfig] = {
    "zillow_brookhaven": ListingPlatformConfig(
        key="zillow_brookhaven",
        name="Zillow Brookhaven Land",
        base_url="https://www.zillow.com",
        search_url="https://www.zillow.com/brookhaven-ga/land/",
        location_label="Brookhaven, GA",
        implementation=ScraperImplementation.ZILLOW,
        notes="Aggressive anti-bot; graceful degradation",
        rate_limited=True,
    ),
    "zillow_dekalb": ListingPlatformConfig(
        key="zillow_dekalb",
        name="Zillow DeKalb County Land",
        base_url="https://www.zillow.com",
        search_url="https://www.zillow.com/dekalb-county-ga/land/",
        location_label="DeKalb County, GA",
        implementation=ScraperImplementation.ZILLOW,
        notes="Aggressive anti-bot; graceful degradation",
        rate_limited=True,
    ),
    "realtor": ListingPlatformConfig(
        key="realtor",
        name="Realtor.com Brookhaven Land",
        base_url="https://www.realtor.com",
        search_url=(
            "https://www.realtor.com/realestateandhomes-search/"
            "Brookhaven_GA/type-land/pg-{page}"
        ),
        location_label="Brookhaven, GA",
        implementation=ScraperImplementation.REALTOR,
        notes="Known 429 rate limits under heavy use",
        rate_limited=True,
        page_param="pg-{page}",
    ),
    "trulia": ListingPlatformConfig(
        key="trulia",
        name="Trulia Brookhaven Lot/Land",
        base_url="https://www.trulia.com",
        search_url="https://www.trulia.com/for_sale/Brookhaven,GA/land_type/",
        location_label="Brookhaven, GA",
        implementation=ScraperImplementation.SEARCH_PAGE,
    ),
    "homes_com": ListingPlatformConfig(
        key="homes_com",
        name="Homes.com Brookhaven Land",
        base_url="https://www.homes.com",
        search_url="https://www.homes.com/brookhaven-ga/land-for-sale/",
        location_label="Brookhaven, GA",
        implementation=ScraperImplementation.SEARCH_PAGE,
    ),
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
    "loopnet": ListingPlatformConfig(
        key="loopnet",
        name="LoopNet Brookhaven Land",
        base_url="https://www.loopnet.com",
        search_url=(
            "https://www.loopnet.com/search/commercial-real-estate/"
            "brookhaven-ga/for-sale/land/"
        ),
        location_label="Brookhaven, GA",
        implementation=ScraperImplementation.LOOPNET,
        notes="Akamai bot wall; graceful degradation when blocked",
        rate_limited=True,
    ),
    "loopnet_commercial": ListingPlatformConfig(
        key="loopnet_commercial",
        name="LoopNet Commercial Land",
        base_url="https://www.loopnet.com",
        search_url=(
            "https://www.loopnet.com/search/commercial-real-estate/"
            "dekalb-county-ga/for-sale/land/"
        ),
        location_label="DeKalb County, GA",
        implementation=ScraperImplementation.LOOPNET,
        notes="Akamai bot wall; graceful degradation when blocked",
        rate_limited=True,
    ),
    "crexi": ListingPlatformConfig(
        key="crexi",
        name="Crexi Georgia Residential Land",
        base_url="https://www.crexi.com",
        search_url="https://www.crexi.com/properties/georgia/land",
        location_label="Georgia",
        implementation=ScraperImplementation.CREXI,
        notes="Cloudflare + login for full data; HTML parser with degradation",
        rate_limited=True,
        requires_api_key=True,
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
