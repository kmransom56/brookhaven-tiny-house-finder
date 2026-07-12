"""
In-process cache of distressed parcel identifiers from government feeds.

Populated by DeKalb tax sale and county-owned surplus adapters so enrichment
can flag listings without re-fetching on every record.
"""

from __future__ import annotations

import logging
import re
from typing import Optional, Set

from app.scrapers.normalized_record import NormalizedListingRecord

logger = logging.getLogger(__name__)


def _normalize_parcel_id(parcel_id: Optional[str]) -> str:
    if not parcel_id:
        return ""
    return re.sub(r"\s+", " ", parcel_id.strip().upper())


def _normalize_address_key(address: Optional[str]) -> str:
    if not address:
        return ""
    cleaned = re.sub(r"[^\w\s]", " ", address.upper())
    return " ".join(cleaned.split())


class DistressedDataCache:
    """Thread-unsafe in-process registry for distressed parcel lookups."""

    tax_sale_parcels: Set[str] = set()
    tax_sale_addresses: Set[str] = set()
    county_owned_parcels: Set[str] = set()
    county_owned_addresses: Set[str] = set()
    tax_sale_loaded: bool = False
    county_owned_loaded: bool = False

    @classmethod
    def clear(cls) -> None:
        cls.tax_sale_parcels.clear()
        cls.tax_sale_addresses.clear()
        cls.county_owned_parcels.clear()
        cls.county_owned_addresses.clear()
        cls.tax_sale_loaded = False
        cls.county_owned_loaded = False

    @classmethod
    def register_tax_sale(
        cls, parcel_id: Optional[str], address: Optional[str]
    ) -> None:
        parcel_key = _normalize_parcel_id(parcel_id)
        address_key = _normalize_address_key(address)
        if parcel_key:
            cls.tax_sale_parcels.add(parcel_key)
        if address_key:
            cls.tax_sale_addresses.add(address_key)

    @classmethod
    def register_county_owned(
        cls, parcel_id: Optional[str], address: Optional[str]
    ) -> None:
        parcel_key = _normalize_parcel_id(parcel_id)
        address_key = _normalize_address_key(address)
        if parcel_key:
            cls.county_owned_parcels.add(parcel_key)
        if address_key:
            cls.county_owned_addresses.add(address_key)

    @classmethod
    def ingest_record(cls, record: NormalizedListingRecord) -> None:
        if "tax_sale" in record.source:
            cls.register_tax_sale(record.parcel_id, record.address_raw)
            cls.tax_sale_loaded = True
        elif "surplus" in record.source or "county_owned" in record.source:
            cls.register_county_owned(record.parcel_id, record.address_raw)
            cls.county_owned_loaded = True

    @classmethod
    def is_tax_sale(
        cls, parcel_id: Optional[str] = None, address: Optional[str] = None
    ) -> bool:
        parcel_key = _normalize_parcel_id(parcel_id)
        address_key = _normalize_address_key(address)
        if parcel_key and parcel_key in cls.tax_sale_parcels:
            return True
        if address_key and address_key in cls.tax_sale_addresses:
            return True
        return False

    @classmethod
    def is_county_owned(
        cls, parcel_id: Optional[str] = None, address: Optional[str] = None
    ) -> bool:
        parcel_key = _normalize_parcel_id(parcel_id)
        address_key = _normalize_address_key(address)
        if parcel_key and parcel_key in cls.county_owned_parcels:
            return True
        if address_key and address_key in cls.county_owned_addresses:
            return True
        return False

    @classmethod
    def stats(cls) -> dict:
        return {
            "tax_sale_parcels": len(cls.tax_sale_parcels),
            "tax_sale_addresses": len(cls.tax_sale_addresses),
            "county_owned_parcels": len(cls.county_owned_parcels),
            "county_owned_addresses": len(cls.county_owned_addresses),
            "tax_sale_loaded": cls.tax_sale_loaded,
            "county_owned_loaded": cls.county_owned_loaded,
        }
