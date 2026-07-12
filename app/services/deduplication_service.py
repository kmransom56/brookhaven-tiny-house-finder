"""
Canonical merge and deduplication for normalized listing records.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from app.scrapers.normalized_record import NormalizedListingRecord
from app.services.enrichment_service import DeKalbParcelClient

logger = logging.getLogger(__name__)

ACRE_TOLERANCE = 0.15
SQFT_TOLERANCE = 0.15


@dataclass
class MergedListing:
    """Canonical merged entity preserving all source URLs."""

    canonical: NormalizedListingRecord
    source_urls: List[Dict[str, Any]] = field(default_factory=list)
    merged_hashes: Set[str] = field(default_factory=set)
    merge_reason: str = "single_source"

    def add_record(self, record: NormalizedListingRecord, reason: str) -> None:
        entry = record.to_source_url_entry()
        existing_urls = {item["url"] for item in self.source_urls}
        if entry["url"] not in existing_urls:
            self.source_urls.append(entry)
        if record.source_record_hash:
            self.merged_hashes.add(record.source_record_hash)
        self._merge_fields(record)
        if reason:
            self.merge_reason = reason

    def _merge_fields(self, record: NormalizedListingRecord) -> None:
        if not self.canonical.parcel_id and record.parcel_id:
            self.canonical.parcel_id = record.parcel_id
        if not self.canonical.price and record.price:
            self.canonical.price = record.price
        if not self.canonical.lot_acres and record.lot_acres:
            self.canonical.lot_acres = record.lot_acres
        if not self.canonical.lot_sqft and record.lot_sqft:
            self.canonical.lot_sqft = record.lot_sqft
        if not self.canonical.broker and record.broker:
            self.canonical.broker = record.broker
        if record.last_seen_at > self.canonical.last_seen_at:
            self.canonical.last_seen_at = record.last_seen_at


class DeduplicationService:
    """
    Merge normalized records into canonical lots.

    Strategy:
    1. parcel_id exact match = same lot
    2. normalized address + lot size band tolerance
    3. county parcel lookup to reconcile geometry/identity
    4. preserve all source URLs on merged entity
    """

    def __init__(self, parcel_client: Optional[DeKalbParcelClient] = None):
        self.parcel_client = parcel_client or DeKalbParcelClient()

    def merge_records(
        self, records: List[NormalizedListingRecord]
    ) -> List[MergedListing]:
        if not records:
            return []

        merged: List[MergedListing] = []
        parcel_index: Dict[str, MergedListing] = {}

        for record in records:
            if record.parcel_id:
                parcel_key = self._normalize_parcel_id(record.parcel_id)
                if parcel_key in parcel_index:
                    parcel_index[parcel_key].add_record(record, "parcel_id_match")
                    continue

            address_match = self._find_address_match(merged, record)
            if address_match:
                address_match.add_record(record, "address_and_lot_size_band")
                if record.parcel_id:
                    parcel_index[self._normalize_parcel_id(record.parcel_id)] = (
                        address_match
                    )
                continue

            candidate = MergedListing(
                canonical=record.model_copy(deep=True),
                source_urls=[record.to_source_url_entry()],
                merged_hashes={record.source_record_hash or ""},
                merge_reason="single_source",
            )
            merged.append(candidate)
            if record.parcel_id:
                parcel_index[self._normalize_parcel_id(record.parcel_id)] = candidate

        return merged

    def _find_address_match(
        self, merged: List[MergedListing], record: NormalizedListingRecord
    ) -> Optional[MergedListing]:
        address_norm = NormalizedListingRecord.normalize_address(record.address_raw)
        for item in merged:
            existing_norm = NormalizedListingRecord.normalize_address(
                item.canonical.address_raw
            )
            if existing_norm != address_norm:
                continue
            if self.size_within_tolerance(
                item.canonical.lot_acres,
                record.lot_acres,
                item.canonical.lot_sqft,
                record.lot_sqft,
            ):
                return item
        return None

    async def reconcile_with_parcels(
        self, merged_listings: List[MergedListing]
    ) -> List[MergedListing]:
        """Step 3: use county parcel lookup to reconcile uncertain merges."""
        parcel_groups: Dict[str, List[MergedListing]] = {}
        unresolved: List[MergedListing] = []

        for item in merged_listings:
            parcel_id = item.canonical.parcel_id
            if parcel_id:
                key = self._normalize_parcel_id(parcel_id)
                parcel_groups.setdefault(key, []).append(item)
            else:
                unresolved.append(item)

        reconciled: List[MergedListing] = []
        for group in parcel_groups.values():
            if len(group) == 1:
                reconciled.append(group[0])
                continue
            primary = group[0]
            for duplicate in group[1:]:
                primary.add_record(duplicate.canonical, "parcel_lookup_reconcile")
                for url_entry in duplicate.source_urls:
                    if url_entry["url"] not in {u["url"] for u in primary.source_urls}:
                        primary.source_urls.append(url_entry)
                primary.merged_hashes.update(duplicate.merged_hashes)
            reconciled.append(primary)

        for item in unresolved:
            parcel_id = await self._lookup_parcel_id(item.canonical)
            if not parcel_id:
                reconciled.append(item)
                continue

            item.canonical.parcel_id = parcel_id
            key = self._normalize_parcel_id(parcel_id)
            existing = next(
                (
                    m
                    for m in reconciled
                    if m.canonical.parcel_id
                    and self._normalize_parcel_id(m.canonical.parcel_id) == key
                ),
                None,
            )
            if existing:
                existing.add_record(item.canonical, "parcel_lookup_reconcile")
                for url_entry in item.source_urls:
                    if url_entry["url"] not in {u["url"] for u in existing.source_urls}:
                        existing.source_urls.append(url_entry)
                existing.merged_hashes.update(item.merged_hashes)
            else:
                item.merge_reason = "parcel_lookup_reconcile"
                reconciled.append(item)

        return reconciled

    async def dedupe(
        self, records: List[NormalizedListingRecord]
    ) -> List[MergedListing]:
        merged = self.merge_records(records)
        return await self.reconcile_with_parcels(merged)

    async def _lookup_parcel_id(self, record: NormalizedListingRecord) -> Optional[str]:
        try:
            attrs = await self.parcel_client.lookup_by_address(record.address_raw)
            if attrs:
                return attrs.get("PARCELID")
        except Exception as exc:
            logger.debug("Parcel lookup failed for %s: %s", record.address_raw, exc)
        return None

    def _normalize_parcel_id(self, parcel_id: str) -> str:
        return parcel_id.strip().upper().replace(" ", "")

    def _address_size_key(self, record: NormalizedListingRecord) -> str:
        address = NormalizedListingRecord.normalize_address(record.address_raw)
        size_band = self._size_band(record.lot_acres, record.lot_sqft)
        return f"{address}|{size_band}"

    def _size_band(self, acres: Optional[float], sqft: Optional[float]) -> str:
        if acres is not None:
            if acres < 0.25:
                return "micro"
            if acres < 0.5:
                return "small"
            if acres < 1.0:
                return "medium"
            if acres < 2.0:
                return "large"
            return "xlarge"
        if sqft is not None:
            acres_equiv = sqft / 43560.0
            return self._size_band(acres_equiv, None)
        return "unknown"

    def size_within_tolerance(
        self,
        acres_a: Optional[float],
        acres_b: Optional[float],
        sqft_a: Optional[float] = None,
        sqft_b: Optional[float] = None,
    ) -> bool:
        if acres_a is not None and acres_b is not None:
            if acres_a == 0 and acres_b == 0:
                return True
            baseline = max(acres_a, acres_b, 0.01)
            return abs(acres_a - acres_b) / baseline <= ACRE_TOLERANCE
        if sqft_a is not None and sqft_b is not None:
            baseline = max(sqft_a, sqft_b, 1.0)
            return abs(sqft_a - sqft_b) / baseline <= SQFT_TOLERANCE
        return True


deduplication_service = DeduplicationService()
