"""
Normalized listing record schema shared across all listing adapters.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class SourceType(str, Enum):
    LISTING = "listing"
    DISTRESSED = "distressed"
    ENRICHMENT = "enrichment"


class NormalizedListingRecord(BaseModel):
    """Canonical fields emitted by every listing adapter."""

    source: str
    source_type: SourceType = SourceType.LISTING
    listing_url: str
    title: Optional[str] = None
    address_raw: str
    city: Optional[str] = "Brookhaven"
    county: Optional[str] = "DeKalb"
    state: Optional[str] = "GA"
    zip: Optional[str] = None
    price: Optional[int] = None
    lot_sqft: Optional[float] = None
    lot_acres: Optional[float] = None
    property_type: Optional[str] = "land"
    zoning_raw: Optional[str] = None
    parcel_id: Optional[str] = None
    broker: Optional[str] = None
    status: Optional[str] = "active"
    last_seen_at: datetime = Field(default_factory=datetime.utcnow)
    source_record_hash: Optional[str] = None
    raw_data: Optional[Dict[str, Any]] = None

    @field_validator("address_raw")
    @classmethod
    def clean_address(cls, value: str) -> str:
        cleaned = " ".join((value or "").split())
        if not cleaned:
            raise ValueError("address_raw is required")
        return cleaned[:200]

    @field_validator("listing_url")
    @classmethod
    def require_url(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("listing_url is required")
        return value.strip()

    @model_validator(mode="after")
    def compute_hash(self) -> "NormalizedListingRecord":
        if not self.source_record_hash:
            payload = "|".join(
                [
                    self.source,
                    self.listing_url,
                    self.normalize_address(self.address_raw),
                    str(self.parcel_id or ""),
                    str(self.price or ""),
                    str(self.lot_acres or ""),
                    str(self.lot_sqft or ""),
                ]
            )
            self.source_record_hash = hashlib.sha256(
                payload.encode("utf-8")
            ).hexdigest()[:16]
        if self.lot_acres is None and self.lot_sqft is not None:
            self.lot_acres = round(self.lot_sqft / 43560.0, 4)
        elif self.lot_sqft is None and self.lot_acres is not None:
            self.lot_sqft = round(self.lot_acres * 43560.0, 2)
        return self

    @staticmethod
    def normalize_address(address: str) -> str:
        """Normalize address for deduplication comparisons."""
        lowered = address.lower().strip()
        lowered = re.sub(
            r"\b(street|st|avenue|ave|road|rd|drive|dr|lane|ln)\b\.?", "", lowered
        )
        lowered = re.sub(r"[^\w\s]", " ", lowered)
        return " ".join(lowered.split())

    def display_address(self) -> str:
        """Best human-readable address for Lot.address."""
        if self.title and len(self.title) > 5:
            return self.title[:200]
        return self.address_raw

    def to_source_url_entry(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "url": self.listing_url,
            "last_seen_at": self.last_seen_at.isoformat(),
            "source_record_hash": self.source_record_hash,
        }
