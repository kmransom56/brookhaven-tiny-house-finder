"""
RentCast sale-listings adapter for Brookhaven / DeKalb active for-sale inventory.
"""

from __future__ import annotations

import logging
from typing import AsyncGenerator, Dict, List

from app.core.config import settings
from app.scrapers.listing_adapter import BaseListingAdapter
from app.scrapers.normalized_record import NormalizedListingRecord
from app.scrapers.platform_registry import ListingPlatformConfig
from app.scrapers.rentcast_client import (
    RentCastClient,
    RentCastQuotaExceededError,
    RentCastSearchQuery,
    default_brookhaven_queries,
    listing_to_record,
)

logger = logging.getLogger(__name__)


class RentCastListingAdapter(BaseListingAdapter):
    """
    Pull active sale listings from RentCast for Brookhaven / DeKalb.

    Uses one API request per search query by default (50 free/month on Developer plan).
    """

    def __init__(self, config: ListingPlatformConfig):
        super().__init__(config)
        self._client = RentCastClient()

    async def scrape_normalized(
        self, search_params: Dict
    ) -> AsyncGenerator[NormalizedListingRecord, None]:
        if not settings.enable_web_scraping:
            return
        if not self._client.is_configured():
            logger.warning(
                "RentCast skipped: set RENTCAST_API_KEY for free active listings "
                "(50 API calls/month at https://app.rentcast.io/app/api)."
            )
            return

        queries = self._resolve_queries(search_params)
        max_pages = min(int(search_params.get("max_pages", 1)), 2)
        seen_ids: set[str] = set()
        api_calls = 0
        quota_exceeded = False

        try:
            for query in queries:
                if quota_exceeded:
                    break
                for page in range(max_pages):
                    offset = page * settings.rentcast_page_limit
                    try:
                        listings = await self._client.fetch_sale_listings(
                            query.params,
                            offset=offset,
                        )
                        api_calls += 1
                    except RentCastQuotaExceededError as exc:
                        # Stop the whole run — every further call would also be
                        # refused, and retrying page-by-page just spams the log.
                        logger.warning(
                            "RentCast monthly cap reached, stopping: %s", exc
                        )
                        quota_exceeded = True
                        break
                    except Exception as exc:
                        logger.warning(
                            "RentCast query %s failed (page %s): %s",
                            query.label,
                            page + 1,
                            exc,
                        )
                        break

                    if not listings:
                        break

                    for listing in listings:
                        record = listing_to_record(
                            listing, source_key=self.platform_key
                        )
                        if not record:
                            continue
                        rentcast_id = (record.raw_data or {}).get("rentcast_id", "")
                        dedupe_key = rentcast_id or record.listing_url
                        if dedupe_key in seen_ids:
                            continue
                        seen_ids.add(dedupe_key)
                        yield record

                    if len(listings) < settings.rentcast_page_limit:
                        break

            logger.info(
                "RentCast completed: %s unique listings from %s API call(s)%s",
                len(seen_ids),
                api_calls,
                " (stopped early: monthly cap reached)" if quota_exceeded else "",
            )
        finally:
            await self.cleanup()

    def _resolve_queries(self, search_params: Dict) -> List[RentCastSearchQuery]:
        property_types = search_params.get(
            "rentcast_property_types", settings.rentcast_property_types
        )
        if search_params.get("land_only"):
            property_types = "Land"

        if search_params.get("rentcast_wide_search"):
            radius = float(search_params.get("rentcast_radius_miles", 8))
            return [
                RentCastSearchQuery(
                    label="brookhaven_radius",
                    params={
                        "latitude": settings.rentcast_search_latitude,
                        "longitude": settings.rentcast_search_longitude,
                        "radius": radius,
                        "state": settings.rentcast_search_state,
                        "propertyType": property_types,
                        "status": "Active",
                        "limit": settings.rentcast_page_limit,
                    },
                ),
            ]
        return default_brookhaven_queries(property_types)
