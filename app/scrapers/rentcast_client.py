"""
RentCast property listings API client (Developer plan: 50 free requests/month).
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, TextIO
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
    """Raised when the configured monthly RentCast call cap would be reached.

    Raised BEFORE the HTTP request is sent, so a capped-out month never
    reaches the network and never risks the free tier's overage fee
    (~$0.20/request past 50/month on the Developer plan).
    """


class RentCastUsageStateError(RentCastQuotaExceededError):
    """The usage ledger exists but can't be read (corrupt/truncated).

    Subclasses RentCastQuotaExceededError so existing callers that only
    catch that type still fail closed (refuse the call) instead of treating
    unreadable state as "no usage yet" and silently resetting the cap.
    """


class RentCastUsageTracker:
    """
    Persists a monthly RentCast call count to a local JSON file so the cap is
    enforced across process restarts and across every caller (the daily
    scheduler job, manual CLI runs, tests, etc.) that shares the same file —
    not just in-memory per process.

    Reservation is a single atomic operation (file-locked check-and-increment)
    so two processes racing on the same file can't both observe headroom and
    both proceed — the slot is reserved before the HTTP request is ever sent,
    not recorded afterward. A reservation that turns out not to have been
    billed (RentCast rejected the key or rate-limited the call) is explicitly
    released; everything else — including a malformed response body — stays
    counted, erring toward never exceeding the real cap rather than exactness.

    Resets on calendar-month boundaries (UTC), not on the RentCast account's
    actual subscription billing date. For an account not activated on the
    1st this can allow more than `cap` calls across a reset boundary within
    one real billing period — accepted as a known simplification given the
    small dollar amounts involved (~$0.20/request).
    """

    def __init__(self, path: Optional[Path] = None, cap: Optional[int] = None):
        self.path = Path(path) if path else Path(settings.rentcast_usage_file)
        self.cap = cap if cap is not None else settings.rentcast_monthly_cap
        self._lock = threading.Lock()

    @staticmethod
    def _current_month() -> str:
        return datetime.utcnow().strftime("%Y-%m")

    @contextlib.contextmanager
    def _locked_file(self) -> Iterator[TextIO]:
        """Open the ledger with an exclusive cross-process lock held for the
        whole read-modify-write, so two OS processes (scheduler + CLI, say)
        sharing this file can't both read stale state before either writes."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # "a+" creates the file if missing without truncating an existing one.
        f = open(self.path, "a+")
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            f.seek(0)
            yield f
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            f.close()

    def _read(self, f: TextIO) -> Dict[str, Any]:
        f.seek(0)
        raw = f.read()
        if not raw.strip():
            return {}
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise RentCastUsageStateError(
                f"RentCast usage ledger at {self.path} is corrupt or unreadable "
                f"({exc}). Refusing to guess the current call count — that could "
                "silently reset the spend cap and risk overage billing. Inspect "
                "the file (and your actual RentCast usage this billing period) "
                "before deleting or fixing it by hand."
            ) from exc
        return data if isinstance(data, dict) else {}

    def _write(self, f: TextIO, data: Dict[str, Any]) -> None:
        f.seek(0)
        f.truncate()
        f.write(json.dumps(data))
        f.flush()
        os.fsync(f.fileno())

    def _count_for_current_month(self, data: Dict[str, Any], month: str) -> int:
        return int(data.get("count", 0)) if data.get("month") == month else 0

    def status(self) -> Dict[str, Any]:
        """Current month, call count, cap, and remaining headroom. Read-only."""
        with self._lock, self._locked_file() as f:
            data = self._read(f)
            month = self._current_month()
            count = self._count_for_current_month(data, month)
            return {
                "month": month,
                "count": count,
                "cap": self.cap,
                "remaining": max(0, self.cap - count),
            }

    def reserve_call(self) -> str:
        """Atomically check-and-increment before the request is sent.

        Raises RentCastQuotaExceededError if the cap is already reached.
        Returns the month (YYYY-MM) the reservation was recorded against —
        callers must pass this back to release_call() rather than relying on
        "the current month" at release time, since a long-running request can
        straddle a month rollover (see release_call's docstring).
        """
        with self._lock, self._locked_file() as f:
            data = self._read(f)
            month = self._current_month()
            count = self._count_for_current_month(data, month)
            if count >= self.cap:
                raise RentCastQuotaExceededError(
                    f"RentCast monthly cap reached ({count}/{self.cap} calls "
                    f"used for {month}). Refusing to call the API to avoid "
                    "overage billing (~$0.20/request past the free 50/month "
                    "Developer plan limit). Raise RENTCAST_MONTHLY_CAP in .env "
                    "only after confirming your RentCast plan/billing can "
                    "absorb more calls."
                )
            count += 1
            self._write(f, {"month": month, "count": count})
            return month

    def release_call(self, reserved_month: str) -> None:
        """Give back a reservation that's confirmed not to have been billed
        (e.g. RentCast rejected the key or rate-limited the request).

        Takes the month reserve_call() returned, NOT "the current month" —
        if a request straddles a month rollover (reserved in December,
        rejected after the ledger has already moved on to January), naively
        decrementing "whatever month is current now" would erase a different,
        legitimate January reservation. If the ledger has moved past
        reserved_month, the old reservation can't be un-counted from a ledger
        that no longer tracks that month; this is a no-op rather than
        corrupting the new month's count.
        """
        with self._lock, self._locked_file() as f:
            data = self._read(f)
            if data.get("month") != reserved_month:
                return
            count = int(data.get("count", 0))
            if count > 0:
                count -= 1
            self._write(f, {"month": reserved_month, "count": count})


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

        # Reserve the slot atomically BEFORE sending — not a check followed by
        # a later increment — so two processes (e.g. the scheduler and a
        # manual CLI run) racing on the same ledger can't both see headroom
        # and both proceed. Raises RentCastQuotaExceededError if no headroom.
        reserved_month = self.usage_tracker.reserve_call()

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
                # Rejected before processing — not billed. Give the slot back.
                self.usage_tracker.release_call(reserved_month)
                raise RuntimeError(
                    "RentCast rejected the API key (401). Check RENTCAST_API_KEY."
                )
            if response.status_code == 429:
                # Rate-limited before processing — not billed. Give the slot back.
                self.usage_tracker.release_call(reserved_month)
                raise RuntimeError(
                    "RentCast rate limit exceeded (429). Free tier allows "
                    "50 requests/month and 20 requests/second."
                )
            response.raise_for_status()
            # The reservation above already counts this call. Everything past
            # this point (a 2xx we can't parse, a 5xx, etc.) stays counted —
            # we can't be sure RentCast didn't process/bill it, and erring
            # toward undercounting remaining quota is safer than overage.
            listings = parse_sale_listings_payload(response.json())

        return listings
