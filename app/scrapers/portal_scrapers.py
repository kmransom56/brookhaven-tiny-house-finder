"""
Portal-specific listing adapters and legacy scraper factory.
"""

from __future__ import annotations

import logging
from typing import Any, AsyncGenerator, Dict, TYPE_CHECKING

from app.scrapers.listings_scraper import BaseScraper, ListingData, RealtorScraper
from app.scrapers.normalized_record import NormalizedListingRecord, SourceType
from app.scrapers.platform_registry import (
    LISTING_PLATFORMS,
    ListingPlatformConfig,
    ScraperImplementation,
)

if TYPE_CHECKING:
    from app.scrapers.listing_adapter import ListingAdapter

logger = logging.getLogger(__name__)


class RealtorListingAdapter(BaseScraper):
    """Realtor.com adapter emitting normalized records."""

    def __init__(self, config: ListingPlatformConfig):
        super().__init__(config.name, config.base_url, platform_key=config.key)
        self.config = config
        self.source_type = SourceType.LISTING
        self._realtor = RealtorScraper()

    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        async for listing in self._realtor.scrape_listings(search_params):
            yield self._to_normalized(listing)
        await self._realtor.cleanup()

    def _to_normalized(self, listing: ListingData) -> NormalizedListingRecord:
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
            status="active",
            last_seen_at=listing.scraped_at,
            raw_data=listing.raw_data,
        )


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
    if config.implementation == ScraperImplementation.REALTOR:
        return RealtorListingAdapter(config)
    if config.implementation == ScraperImplementation.ZILLOW:
        from app.scrapers.listing_adapter import ZillowListingAdapter

        return ZillowListingAdapter(config)
    if config.implementation == ScraperImplementation.SEARCH_PAGE:
        from app.scrapers.listing_adapter import SearchPageListingAdapter

        return SearchPageListingAdapter(config)
    if config.implementation == ScraperImplementation.LOOPNET:
        from app.scrapers.portal_adapters import LoopNetListingAdapter

        return LoopNetListingAdapter(config)
    if config.implementation == ScraperImplementation.CREXI:
        from app.scrapers.portal_adapters import CrexiListingAdapter

        return CrexiListingAdapter(config)
    if config.implementation == ScraperImplementation.DEKALB_TAX_SALE:
        from app.scrapers.portal_adapters import DeKalbTaxSaleAdapter

        return DeKalbTaxSaleAdapter(config)
    if config.implementation == ScraperImplementation.DEKALB_SURPLUS:
        from app.scrapers.portal_adapters import DeKalbSurplusPropertyAdapter

        return DeKalbSurplusPropertyAdapter(config)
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
        if config.enabled:
            adapters[key] = build_adapter_for_platform(config)
    return adapters


def build_all_scrapers() -> Dict[str, BaseScraper]:
    """Build scraper instances for all registered listing platforms."""
    scrapers: Dict[str, BaseScraper] = {}
    for key, config in LISTING_PLATFORMS.items():
        if config.enabled:
            scrapers[key] = build_scraper_for_platform(config)
    return scrapers
