"""Unit tests for RentCast listing integration."""

from __future__ import annotations

import pytest

from app.scrapers.rentcast_client import (
    listing_to_record,
    parse_sale_listings_payload,
)


SAMPLE_LISTING = {
    "id": "123-Main-St,-Brookhaven,-GA-30319",
    "formattedAddress": "123 Main St, Brookhaven, GA 30319",
    "city": "Brookhaven",
    "state": "GA",
    "zipCode": "30319",
    "county": "DeKalb",
    "propertyType": "Land",
    "lotSize": 12000,
    "status": "Active",
    "price": 185000,
    "mlsNumber": "7123456",
    "lastSeenDate": "2024-09-30T13:11:47.157Z",
    "listingAgent": {"name": "Alex Agent"},
    "listingOffice": {"name": "Metro Realty"},
}


def test_parse_sale_listings_payload_list():
    payload = [SAMPLE_LISTING]
    assert len(parse_sale_listings_payload(payload)) == 1


def test_listing_to_record_maps_land_fields():
    record = listing_to_record(SAMPLE_LISTING)
    assert record is not None
    assert record.source == "rentcast"
    assert record.address_raw == "123 Main St, Brookhaven, GA 30319"
    assert record.price == 185000
    assert record.lot_sqft == 12000
    assert record.lot_acres == pytest.approx(12000 / 43560.0, rel=1e-3)
    assert record.property_type == "land"
    assert record.parcel_id == "7123456"
    assert "compass" in record.listing_url


def test_listing_to_record_rejects_empty_address():
    assert listing_to_record({"price": 100}) is None
