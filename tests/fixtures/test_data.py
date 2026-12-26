"""
Comprehensive test fixtures for the Brookhaven Tiny House Lot Automation System

This module provides test data fixtures for:
- Sample lots with various characteristics
- Zoning data samples
- ArcGIS response mocks
- Email template data
- Edge case scenarios
"""

import pytest
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from app.models import (
    Lot,
    LotStatus,
    ZoningData,
    LotScore,
    ScoreStatus,
    ZoningType,
    LotBase,
    ZoningDataBase,
)
from app.services.arcgis_client import ZoningInfo


# Sample lot data for testing
@pytest.fixture
def sample_lot_data():
    """Basic lot data for testing"""
    return {
        "address": "123 Main St, Brookhaven, GA 30319",
        "price": 150000,
        "acres": 0.25,
        "lat": 33.8659,
        "lon": -84.3370,
        "source_url": "https://example.com/listing/123",
        "source_platform": "realtor.com",
        "description": "Nice lot in established neighborhood",
        "mls_id": "FMLS12345",
        "status": LotStatus.ACTIVE,
    }


@pytest.fixture
def valid_tiny_house_lot(sample_lot_data):
    """A lot that should pass all tiny house requirements"""
    data = sample_lot_data.copy()
    data.update(
        {
            "price": 120000,  # Affordable for VA loan
            "acres": 0.15,  # 6,534 sq ft - good size
            "description": "Perfect for tiny house - RS-60 zoning",
        }
    )
    return Lot(**data)


@pytest.fixture
def overpriced_lot(sample_lot_data):
    """A lot that fails VA loan budget requirements"""
    data = sample_lot_data.copy()
    data.update(
        {
            "price": 500000,  # Too expensive when combined with build cost
            "description": "Premium lot in desirable area",
        }
    )
    return Lot(**data)


@pytest.fixture
def tiny_lot(sample_lot_data):
    """A lot that's too small for requirements"""
    data = sample_lot_data.copy()
    data.update(
        {
            "price": 80000,  # Cheap but...
            "acres": 0.05,  # Only 2,178 sq ft - too small
            "description": "Small urban lot",
        }
    )
    return Lot(**data)


@pytest.fixture
def problematic_zoning_lot(sample_lot_data):
    """A lot with problematic zoning"""
    data = sample_lot_data.copy()
    data.update({"price": 100000, "acres": 0.2, "description": "Commercial zoned lot"})
    return Lot(**data)


# Zoning data fixtures
@pytest.fixture
def rs60_zoning_data():
    """Valid RS-60 zoning data"""
    return ZoningData(
        lot_id=1,
        zoning_district="RS-60",
        overlay_district=None,
        lot_area_sqft=10890,  # 0.25 acres
        parcel_id="18-123-456-001",
        minimum_lot_size=6000,
        maximum_coverage=0.3,
        setback_front=25.0,
        setback_rear=15.0,
        setback_side=8.0,
        height_limit=35.0,
        raw_response='{"zoning": "RS-60", "area": 10890}',
    )


@pytest.fixture
def commercial_zoning_data():
    """Commercial zoning data (should fail)"""
    return ZoningData(
        lot_id=1,
        zoning_district="C-1",
        overlay_district=None,
        lot_area_sqft=8712,
        parcel_id="18-123-456-002",
        minimum_lot_size=0,
        maximum_coverage=0.8,
        setback_front=10.0,
        setback_rear=10.0,
        setback_side=5.0,
        height_limit=50.0,
        raw_response='{"zoning": "C-1", "area": 8712}',
    )


@pytest.fixture
def flood_zone_overlay_data():
    """Zoning with problematic flood overlay"""
    return ZoningData(
        lot_id=1,
        zoning_district="RS-75",
        overlay_district="FLOOD-100",
        lot_area_sqft=12000,
        parcel_id="18-123-456-003",
        minimum_lot_size=7500,
        maximum_coverage=0.25,
        setback_front=30.0,
        setback_rear=20.0,
        setback_side=10.0,
        height_limit=35.0,
        raw_response='{"zoning": "RS-75", "overlay": "FLOOD-100", "area": 12000}',
    )


@pytest.fixture
def small_lot_zoning_data():
    """Zoning for a lot that's too small"""
    return ZoningData(
        lot_id=1,
        zoning_district="RS-50",
        overlay_district=None,
        lot_area_sqft=4000,  # Below minimum
        parcel_id="18-123-456-004",
        minimum_lot_size=6000,
        maximum_coverage=0.35,
        setback_front=20.0,
        setback_rear=15.0,
        setback_side=6.0,
        height_limit=35.0,
        raw_response='{"zoning": "RS-50", "area": 4000}',
    )


# ArcGIS response fixtures
@pytest.fixture
def arcgis_success_response():
    """Mock successful ArcGIS response"""
    return {
        "features": [
            {
                "attributes": {
                    "ZONING": "RS-60",
                    "ZONE": "RS-60",
                    "LOT_AREA": 10890,
                    "LOTAREA": 10890,
                    "PARCEL_ID": "18-123-456-001",
                    "PARCELID": "18-123-456-001",
                    "OVERLAY": None,
                    "MIN_LOT_SIZE": 6000,
                    "MAX_COVERAGE": 0.30,
                    "SETBACK_FRONT": 25,
                    "SETBACK_REAR": 15,
                    "SETBACK_SIDE": 8,
                    "HEIGHT_LIMIT": 35,
                }
            }
        ]
    }


@pytest.fixture
def arcgis_no_data_response():
    """Mock ArcGIS response with no features"""
    return {"features": []}


@pytest.fixture
def arcgis_error_response():
    """Mock ArcGIS error response"""
    return {"error": {"code": 400, "message": "Invalid geometry", "details": []}}


@pytest.fixture
def arcgis_flood_zone_response():
    """Mock ArcGIS response for flood zone"""
    return {
        "features": [
            {
                "attributes": {
                    "ZONING": "RS-75",
                    "OVERLAY": "FLOOD-100-YEAR",
                    "LOT_AREA": 12000,
                    "PARCEL_ID": "18-123-456-005",
                }
            }
        ]
    }


# Scoring fixtures
@pytest.fixture
def perfect_score():
    """A perfect scoring result"""
    return LotScore(
        lot_id=1,
        total_score=95.0,
        status=ScoreStatus.PASSED,
        zoning_score=100.0,
        price_score=90.0,
        size_score=95.0,
        location_score=95.0,
        va_loan_eligible=True,
        tiny_house_eligible=True,
        passed_checks=[
            "Zoning RS-60 allows single-family detached homes",
            "Lot size 10,890 sq ft meets minimum 6,000 sq ft",
            "Total cost $290,000 within VA limit $600,000",
            "Target size 700 sq ft meets tiny house criteria",
            "Permanent foundation required and planned",
        ],
        failed_checks=[],
        warnings=[],
        estimated_total_cost=290000,
        estimated_build_cost=140000,
    )


@pytest.fixture
def failing_score():
    """A failing scoring result"""
    return LotScore(
        lot_id=1,
        total_score=25.0,
        status=ScoreStatus.FAILED,
        zoning_score=0.0,
        price_score=50.0,
        size_score=0.0,
        location_score=75.0,
        va_loan_eligible=False,
        tiny_house_eligible=False,
        passed_checks=["Assumed utilities available in established Brookhaven area"],
        failed_checks=[
            "Zoning C-1 not in allowed zones: ['RS-50', 'RS-60', 'RS-75', 'RSA']",
            "Lot size 4,000 sq ft below minimum 6,000 sq ft",
        ],
        warnings=[],
        estimated_total_cost=240000,
        estimated_build_cost=140000,
    )


# Email notification fixtures
@pytest.fixture
def email_notification_data():
    """Sample email notification data"""
    return {
        "recipient": "user@example.com",
        "subject": "New Tiny House Lot Alert - Score: 85",
        "lot_address": "123 Main St, Brookhaven, GA",
        "lot_price": 150000,
        "lot_score": 85,
        "va_eligible": True,
        "tiny_house_eligible": True,
        "listing_url": "https://example.com/listing/123",
    }


# Web scraping test data
@pytest.fixture
def realtor_com_listing_html():
    """Mock HTML response from Realtor.com"""
    return """
    <div class="listing-item" data-listing-id="12345">
        <div class="listing-price">$150,000</div>
        <div class="listing-address">123 Main St, Brookhaven, GA 30319</div>
        <div class="listing-details">
            <span class="lot-size">0.25 acres</span>
            <span class="mls-id">FMLS12345</span>
        </div>
        <div class="listing-description">
            Beautiful lot in established neighborhood. Perfect for custom home.
        </div>
        <a href="/property/ga/brookhaven/123-main-st/12345" class="listing-link"></a>
    </div>
    """


@pytest.fixture
def zillow_listing_html():
    """Mock HTML response from Zillow"""
    return """
    <div class="list-card-info">
        <div class="list-card-price">$145,000</div>
        <div class="list-card-addr">456 Oak Ave, Brookhaven, GA 30319</div>
        <div class="list-card-details">
            <div class="list-card-variable">0.20 ac lot</div>
        </div>
        <div class="list-card-footer">
            <p class="list-card-extra-info">Great building lot in quiet neighborhood</p>
        </div>
        <a href="/homedetails/456-Oak-Ave-Brookhaven-GA-30319/12345_zpid/" class="list-card-link"></a>
    </div>
    """


@pytest.fixture
def empty_listing_response():
    """Mock empty listing response"""
    return """
    <div class="search-results">
        <div class="no-results">
            <h2>No listings found</h2>
            <p>Try adjusting your search criteria</p>
        </div>
    </div>
    """


# Edge case fixtures
@pytest.fixture
def edge_case_scenarios():
    """Collection of edge case scenarios for testing"""
    return {
        "boundary_conditions": {
            "exactly_minimum_lot_size": {
                "acres": 6000 / 43560,  # Exactly 6000 sq ft
                "price": 299999,  # Just under budget
                "expected_pass": True,
            },
            "exactly_maximum_budget": {
                "acres": 0.25,
                "price": 460000,  # Exactly at VA limit with build cost
                "expected_pass": True,
            },
            "one_sqft_too_small": {
                "acres": 5999 / 43560,  # 5999 sq ft
                "price": 150000,
                "expected_pass": False,
            },
        },
        "coordinate_edge_cases": {
            "brookhaven_boundary": {
                "lat": 33.8659,
                "lon": -84.3370,
                "expected_in_brookhaven": True,
            },
            "outside_brookhaven": {
                "lat": 33.7490,  # Atlanta
                "lon": -84.3880,
                "expected_in_brookhaven": False,
            },
            "invalid_coordinates": {
                "lat": 999.0,
                "lon": -999.0,
                "expected_valid": False,
            },
        },
        "data_quality_issues": {
            "missing_zoning_data": {
                "has_coordinates": True,
                "has_zoning": False,
                "expected_score": "pending",
            },
            "incomplete_lot_data": {
                "has_price": False,
                "has_size": True,
                "expected_scorable": False,
            },
            "malformed_address": {
                "address": "123 ??? Street, ???, GA",
                "geocodable": False,
            },
        },
    }


# Performance test fixtures
@pytest.fixture
def large_dataset_fixtures():
    """Fixtures for performance and load testing"""

    def generate_lots(count: int) -> List[Dict]:
        lots = []
        for i in range(count):
            lots.append(
                {
                    "address": f"{100 + i} Test St, Brookhaven, GA 30319",
                    "price": 100000 + (i * 1000),
                    "acres": 0.1 + (i * 0.01),
                    "lat": 33.8659 + (i * 0.001),
                    "lon": -84.3370 - (i * 0.001),
                    "source_url": f"https://example.com/listing/{i}",
                    "source_platform": "test_platform",
                    "description": f"Test lot {i}",
                    "mls_id": f"TEST{i:05d}",
                    "status": LotStatus.ACTIVE,
                }
            )
        return lots

    return {
        "small_batch": generate_lots(10),
        "medium_batch": generate_lots(100),
        "large_batch": generate_lots(1000),
    }


# Configuration test fixtures
@pytest.fixture
def test_configuration():
    """Test configuration overrides"""
    return {
        "va_loan_limits": [
            {"limit": 400000, "description": "Low limit test"},
            {"limit": 600000, "description": "Standard limit"},
            {"limit": 800000, "description": "High limit test"},
        ],
        "tiny_house_sizes": [
            {"sqft": 300, "description": "Very small", "valid": False},
            {"sqft": 400, "description": "Minimum VA size", "valid": True},
            {"sqft": 700, "description": "Target size", "valid": True},
            {"sqft": 800, "description": "Maximum tiny house", "valid": True},
            {"sqft": 900, "description": "Too large", "valid": False},
        ],
        "zoning_districts": [
            {"code": "RS-50", "allowed": True, "description": "Single-family 50ft"},
            {"code": "RS-60", "allowed": True, "description": "Single-family 60ft"},
            {"code": "RS-75", "allowed": True, "description": "Single-family 75ft"},
            {
                "code": "RSA",
                "allowed": True,
                "description": "Single-family agricultural",
            },
            {"code": "C-1", "allowed": False, "description": "Commercial"},
            {"code": "RM", "allowed": False, "description": "Multi-family"},
            {"code": "I-1", "allowed": False, "description": "Industrial"},
        ],
    }


# Database test fixtures
@pytest.fixture
def test_database_data():
    """Pre-populated database data for testing"""
    return {
        "lots": [
            # Valid lots
            {
                "id": 1,
                "address": "123 Main St",
                "price": 150000,
                "acres": 0.25,
                "status": "active",
            },
            {
                "id": 2,
                "address": "456 Oak Ave",
                "price": 120000,
                "acres": 0.20,
                "status": "active",
            },
            {
                "id": 3,
                "address": "789 Pine Dr",
                "price": 180000,
                "acres": 0.30,
                "status": "active",
            },
            # Edge case lots
            {
                "id": 4,
                "address": "999 Test St",
                "price": 500000,
                "acres": 0.15,
                "status": "active",
            },  # Too expensive
            {
                "id": 5,
                "address": "111 Small Ln",
                "price": 80000,
                "acres": 0.05,
                "status": "active",
            },  # Too small
            # Sold/inactive lots
            {
                "id": 6,
                "address": "222 Sold St",
                "price": 160000,
                "acres": 0.22,
                "status": "sold",
            },
            {
                "id": 7,
                "address": "333 Gone Ave",
                "price": 140000,
                "acres": 0.18,
                "status": "withdrawn",
            },
        ],
        "zoning": [
            {"id": 1, "lot_id": 1, "zoning_district": "RS-60", "lot_area_sqft": 10890},
            {"id": 2, "lot_id": 2, "zoning_district": "RS-50", "lot_area_sqft": 8712},
            {"id": 3, "lot_id": 3, "zoning_district": "RS-75", "lot_area_sqft": 13068},
            {"id": 4, "lot_id": 4, "zoning_district": "RS-60", "lot_area_sqft": 6534},
            {
                "id": 5,
                "lot_id": 5,
                "zoning_district": "RS-50",
                "lot_area_sqft": 2178,
            },  # Too small
        ],
        "scores": [
            {
                "id": 1,
                "lot_id": 1,
                "total_score": 85.0,
                "status": "passed",
                "va_loan_eligible": True,
            },
            {
                "id": 2,
                "lot_id": 2,
                "total_score": 92.0,
                "status": "passed",
                "va_loan_eligible": True,
            },
            {
                "id": 3,
                "lot_id": 3,
                "total_score": 78.0,
                "status": "passed",
                "va_loan_eligible": True,
            },
            {
                "id": 4,
                "lot_id": 4,
                "total_score": 25.0,
                "status": "failed",
                "va_loan_eligible": False,
            },
            {
                "id": 5,
                "lot_id": 5,
                "total_score": 15.0,
                "status": "failed",
                "va_loan_eligible": False,
            },
        ],
    }


# API response fixtures
@pytest.fixture
def api_test_responses():
    """Expected API response formats for testing"""
    return {
        "successful_score": {
            "total_score": 85.0,
            "status": "passed",
            "va_loan_eligible": True,
            "tiny_house_eligible": True,
            "estimated_total_cost": 290000,
            "passed_checks": ["Zoning compliant", "Size adequate", "Budget compliant"],
            "failed_checks": [],
            "warnings": [],
        },
        "failed_score": {
            "total_score": 25.0,
            "status": "failed",
            "va_loan_eligible": False,
            "tiny_house_eligible": False,
            "estimated_total_cost": 640000,
            "passed_checks": ["Location acceptable"],
            "failed_checks": ["Budget exceeded", "Zoning not compliant"],
            "warnings": ["Utilities may need verification"],
        },
        "health_check": {
            "status": "healthy",
            "timestamp": "2024-01-15T10:30:00Z",
            "database": "connected",
            "arcgis": "accessible",
            "email": "configured",
        },
        "error_response": {
            "detail": "Internal server error",
            "status_code": 500,
            "timestamp": "2024-01-15T10:30:00Z",
        },
    }
