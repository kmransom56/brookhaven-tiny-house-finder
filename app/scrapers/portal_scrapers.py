"""
Portal-specific listing adapters and legacy scraper factory.
"""

from __future__ import annotations

import logging
from typing import Any, AsyncGenerator, Dict, TYPE_CHECKING

from app.core.config import settings
from app.scrapers.listings_scraper import BaseScraper, ListingData
from app.scrapers.platform_registry import (
    LISTING_PLATFORMS,
    ListingPlatformConfig,
    ScraperImplementation,
)

if TYPE_CHECKING:
    from app.scrapers.listing_adapter import ListingAdapter

logger = logging.getLogger(__name__)


class LegacyScraperWrapper(BaseScraper):
    """Backward-compatible wrapper over a ListingAdapter."""

    def __init__(self, adapter: Any, config: ListingPlatformConfig):
        super().__init__(config.name, config.base_url, platform_key=config.key)
        self.adapter = adapter
        self.config = config

    async def scrape_listings(
        self, search_params: Dict
    ) -> AsyncGenerator[ListingData, None]:
        if not hasattr(self.adapter, "normalized_to_listing_data"):
            async for record in self.adapter.scrape_normalized(search_params):
                yield ListingData(
                    address=record.display_address(),
                    price=record.price,
                    acres=record.lot_acres,
                    source_url=record.listing_url,
                    source_platform=self.config.name,
                    description=record.title,
                    mls_id=record.parcel_id,
                    raw_data=record.raw_data,
                    scraped_at=record.last_seen_at,
                )
            return

        async for record in self.adapter.scrape_normalized(search_params):
            yield self.adapter.normalized_to_listing_data(record)  # type: ignore[attr-defined]


def build_adapter_for_platform(config: ListingPlatformConfig):
    """Factory to create the appropriate adapter for a platform config."""
    if config.implementation == ScraperImplementation.SEARCH_PAGE:
        from app.scrapers.listing_adapter import SearchPageListingAdapter

        return SearchPageListingAdapter(config)
    if config.implementation == ScraperImplementation.DEKALB_TAX_SALE:
        from app.scrapers.portal_adapters import DeKalbTaxSaleAdapter

        return DeKalbTaxSaleAdapter(config)
    if config.implementation == ScraperImplementation.DEKALB_SURPLUS:
        from app.scrapers.portal_adapters import DeKalbSurplusPropertyAdapter

        return DeKalbSurplusPropertyAdapter(config)
    if config.implementation == ScraperImplementation.RENTCAST:
        from app.scrapers.rentcast_adapter import RentCastListingAdapter

        return RentCastListingAdapter(config)
    from app.scrapers.listing_adapter import StubListingAdapter

    return StubListingAdapter(config)


def build_scraper_for_platform(config: ListingPlatformConfig) -> BaseScraper:
    """Legacy factory returning BaseScraper wrappers."""
    adapter = build_adapter_for_platform(config)
    return LegacyScraperWrapper(adapter, config)


def build_all_adapters() -> Dict[str, ListingAdapter]:
    """Build adapter instances for all registered listing platforms."""
    adapters: Dict[str, ListingAdapter] = {}
    for key, config in LISTING_PLATFORMS.items():
        if not config.enabled:
            continue
        if (
            config.implementation == ScraperImplementation.RENTCAST
            and not settings.rentcast_api_key
        ):
            continue
        adapters[key] = build_adapter_for_platform(config)
    return adapters


def build_all_scrapers() -> Dict[str, BaseScraper]:
    """Build scraper instances for all registered listing platforms."""
    scrapers: Dict[str, BaseScraper] = {}
    for key, config in LISTING_PLATFORMS.items():
        if not config.enabled:
            continue
        if (
            config.implementation == ScraperImplementation.RENTCAST
            and not settings.rentcast_api_key
        ):
            continue
        scrapers[key] = build_scraper_for_platform(config)
    return scrapers
