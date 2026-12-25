"""
RentCast property listings API client (Developer plan: 50 free requests/month).
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlencode

import httpx

from app.core.config import settings
from app.scrapers.normalized_record import NormalizedListingRecord, SourceType

logger = logging.getLogger(__name__)

RENTCAST_SALE_LISTINGS_PATH = "/listings/sale"

PROPERTY_TYPE_SLUG = {
    "land": "land",
    "multi-family": "multi_family",
    "multi family": "multi_family",
    "single family": "single_family",
}


def listing_to_record(
    listing: Dict[str, Any], *, source_key: str = "rentcast"
) -> Optional[NormalizedListingRecord]:
    """Map one RentCast sale listing object to NormalizedListingRecord."""
    address = (
        listing.get("formattedAddress") or listing.get("addressLine1") or ""
    ).strip()
    if not address:
        return None

    price = listing.get("price")
    price_int = int(price) if isinstance(price, (int, float)) else None

    lot_sqft = listing.get("lotSize")
    lot_sqft_val = float(lot_sqft) if isinstance(lot_sqft, (int, float)) else None

    prop_type_raw = (listing.get("propertyType") or "Land").strip()
    property_type = PROPERTY_TYPE_SLUG.get(prop_type_raw.lower(), "land")

    listing_id = (listing.get("id") or address).strip()
    compass_url = f"{settings.dekalb_compass_url}?address={quote(address)}"

    agent = listing.get("listingAgent") or {}
    office = listing.get("listingOffice") or {}
    broker_parts = [
        str(agent.get("name") or "").strip(),
        str(office.get("name") or "").strip(),
    ]
    broker = " — ".join(part for part in broker_parts if part) or None

    last_seen = _parse_iso_datetime(listing.get("lastSeenDate"))

    status_raw = (listing.get("status") or "active").strip().lower()
    status = "active" if status_raw == "active" else status_raw

    mls_number = listing.get("mlsNumber")
    county = listing.get("county") or "DeKalb"

    return NormalizedListingRecord(
        source=source_key,
        source_type=SourceType.LISTING,
        listing_url=compass_url,
        title=f"{prop_type_raw} — {address}"[:200],
        address_raw=address,
        city=listing.get("city") or settings.rentcast_search_city,
        county=county,
        state=listing.get("state") or settings.rentcast_search_state,
        zip=listing.get("zipCode"),
        price=price_int,
        lot_sqft=lot_sqft_val,
        property_type=property_type,
        parcel_id=str(mls_number) if mls_number else None,
        broker=broker,
        status=status,
        last_seen_at=last_seen,
        raw_data={
            "rentcast_id": listing_id,
            "property_type": prop_type_raw,
            "days_on_market": listing.get("daysOnMarket"),
            "mls_name": listing.get("mlsName"),
            "latitude": listing.get("latitude"),
            "longitude": listing.get("longitude"),
            "listed_date": listing.get("listedDate"),
            "listing_type": listing.get("listingType"),
        },
    )


def _parse_iso_datetime(value: Any) -> datetime:
    if not value or not isinstance(value, str):
        return datetime.utcnow()
    normalized = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized).replace(tzinfo=None)
    except ValueError:
        return datetime.utcnow()


@dataclass(frozen=True)
class RentCastSearchQuery:
    """One RentCast sale-listing search (counts as one API request)."""

    label: str
    params: Dict[str, Any]


def default_brookhaven_queries(
    property_types: Optional[str] = None,
) -> List[RentCastSearchQuery]:
    """Default queries tuned for Brookhaven / DeKalb lot hunting on the free tier."""
    prop_types = property_types or settings.rentcast_property_types
    return [
        RentCastSearchQuery(
            label="brookhaven_land",
            params={
                "city": settings.rentcast_search_city,
                "state": settings.rentcast_search_state,
                "propertyType": prop_types,
                "status": "Active",
                "limit": settings.rentcast_page_limit,
            },
        ),
    ]


def parse_sale_listings_payload(payload: Any) -> List[Dict[str, Any]]:
    """Normalize RentCast sale listings response body to a list of dicts."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("listings", "results", "data"):
            nested = payload.get(key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
    return []


class RentCastQuotaExceededError(RuntimeError):
    """Raised when the configured monthly RentCast call cap would be exceeded.

    Raised BEFORE the HTTP request is sent, so a capped-out month never
    reaches the network and never risks the free tier's overage fee
    (~$0.20/request past 50/month on the Developer plan).
    """


class RentCastUsageTracker:
    """
    Persists a monthly RentCast call count to a local JSON file so the cap is
    enforced across process restarts and across every caller (the daily
    scheduler job, manual CLI runs, tests, etc.) that shares the same file —
    not just in-memory per process.
    """

    def __init__(self, path: Optional[Path] = None, cap: Optional[int] = None):
        self.path = Path(path) if path else Path(settings.rentcast_usage_file)
        self.cap = cap if cap is not None else settings.rentcast_monthly_cap
        self._lock = threading.Lock()

    @staticmethod
    def _current_month() -> str:
        return datetime.utcnow().strftime("%Y-%m")

    def _load(self) -> Dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text())
        except (FileNotFoundError, ValueError, OSError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _save(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data))

    def status(self) -> Dict[str, Any]:
        """Current month, call count, cap, and remaining headroom."""
        with self._lock:
            data = self._load()
            month = self._current_month()
            count = int(data.get("count", 0)) if data.get("month") == month else 0
            return {
                "month": month,
                "count": count,
                "cap": self.cap,
                "remaining": max(0, self.cap - count),
            }

    def record_call(self) -> int:
        """Increment and persist the counter for the current month. Returns the new count."""
        with self._lock:
            data = self._load()
            month = self._current_month()
            if data.get("month") != month:
                data = {"month": month, "count": 0}
            data["count"] = int(data.get("count", 0)) + 1
            self._save(data)
            return data["count"]


# Shared tracker so every RentCastClient instance (and any process pointed at
# the same usage file) draws from one counter.
rentcast_usage_tracker = RentCastUsageTracker()


class RentCastClient:
    """Thin async wrapper around the RentCast REST API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Optional[float] = None,
        usage_tracker: Optional[RentCastUsageTracker] = None,
    ):
        self.api_key = (api_key or settings.rentcast_api_key or "").strip()
        self.base_url = (base_url or settings.rentcast_api_base).rstrip("/")
        self.timeout = timeout or float(settings.http_timeout)
        self.usage_tracker = usage_tracker or rentcast_usage_tracker

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def get_usage_status(self) -> Dict[str, Any]:
        """Current month's call count vs. the configured cap."""
        return self.usage_tracker.status()

    async def fetch_sale_listings(
        self,
        params: Dict[str, Any],
        *,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        if not self.is_configured():
            raise RuntimeError(
                "RentCast API key is not configured. Set RENTCAST_API_KEY in .env "
                "(free Developer plan: 50 requests/month at app.rentcast.io)."
            )

        status = self.usage_tracker.status()
        if status["remaining"] <= 0:
            raise RentCastQuotaExceededError(
                f"RentCast monthly cap reached ({status['count']}/{status['cap']} "
                f"calls used for {status['month']}). Refusing to call the API to "
                "avoid overage billing (~$0.20/request past the free 50/month "
                "Developer plan limit). Raise RENTCAST_MONTHLY_CAP in .env only "
                "after confirming your RentCast plan/billing can absorb more calls."
            )

        query = dict(params)
        if offset:
            query["offset"] = offset

        url = f"{self.base_url}{RENTCAST_SALE_LISTINGS_PATH}?{urlencode(query)}"
        headers = {
            "Accept": "application/json",
            "X-Api-Key": self.api_key,
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(url, headers=headers)
            if response.status_code == 401:
                raise RuntimeError(
                    "RentCast rejected the API key (401). Check RENTCAST_API_KEY."
                )
            if response.status_code == 429:
                raise RuntimeError(
                    "RentCast rate limit exceeded (429). Free tier allows "
                    "50 requests/month and 20 requests/second."
                )
            response.raise_for_status()
            listings = parse_sale_listings_payload(response.json())

        # Only count calls that actually reached and were billed by RentCast —
        # not the key-missing/401/429 short-circuits above.
        self.usage_tracker.record_call()
        return listings
