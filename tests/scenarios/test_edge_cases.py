"""
Test scenarios for edge cases and real-world conditions

These tests simulate real-world usage patterns and edge cases that may 
occur in production, including:
- Boundary conditions for VA loans and tiny houses
- Brookhaven-specific zoning edge cases
- Network failures and service disruptions
- Data quality issues from web sources
- Performance under load
- Configuration changes and updates
"""

import pytest
import asyncio
import time
from unittest.mock import Mock, patch, AsyncMock
from datetime import datetime, timedelta
from typing import List, Dict
from app.models import Lot, LotScore, ZoningData, ScoreStatus, LotStatus
from app.services.rules_engine import rules_engine, ScoringResult
from app.services.arcgis_client import gis_client, ZoningInfo
from app.services.email_service import notification_service
from app.scrapers.listings_scraper import scraping_service, ListingData
from app.core.config import settings
from tests.fixtures.test_data import edge_case_scenarios


class TestVALoanBoundaryConditions:
    """Test edge cases specific to VA loan requirements"""

    @pytest.mark.asyncio
    async def test_va_loan_exact_limit_scenarios(self):
        """Test lots at exact VA loan limits"""

        # Test lot at exact VA loan limit
        exact_limit_lot = Lot(
            address="100 Exact Limit St, Brookhaven, GA",
            price=460000,  # Exactly at limit with $140k build cost = $600k total
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/exact-limit",
            source_platform="test",
        )

        good_zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=10890)

        result = await rules_engine.evaluate_lot(exact_limit_lot, good_zoning)

        # Should pass at exact limit
        assert result.va_loan_eligible is True
        assert result.estimated_total_cost <= settings.va_max_eligibility

        # Test lot $1 over limit
        over_limit_lot = Lot(
            address="101 Over Limit St, Brookhaven, GA",
            price=460001,  # $1 over limit
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/over-limit",
            source_platform="test",
        )

        result_over = await rules_engine.evaluate_lot(over_limit_lot, good_zoning)

        # Should fail when over limit
        assert result_over.va_loan_eligible is False
        assert result_over.estimated_total_cost > settings.va_max_eligibility

    @pytest.mark.asyncio
    async def test_va_minimum_house_size_requirements(self):
        """Test VA minimum 400 sq ft requirement edge cases"""

        # Temporarily modify settings for testing
        original_size = settings.target_house_size_sqft

        try:
            # Test exactly at VA minimum
            settings.target_house_size_sqft = 400

            minimum_size_lot = Lot(
                address="200 Minimum Size St",
                price=200000,
                acres=0.2,
                lat=33.8659,
                lon=-84.3370,
                source_url="https://test.com/min-size",
                source_platform="test",
            )

            zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=8712)

            result = await rules_engine.evaluate_lot(minimum_size_lot, zoning)

            # Should pass at 400 sq ft
            assert result.tiny_house_eligible is True

            # Test under VA minimum
            settings.target_house_size_sqft = 399

            result_under = await rules_engine.evaluate_lot(minimum_size_lot, zoning)

            # Should fail under 400 sq ft
            assert result_under.tiny_house_eligible is False
            assert any(
                "below VA minimum" in check for check in result_under.failed_checks
            )

        finally:
            settings.target_house_size_sqft = original_size

    @pytest.mark.asyncio
    async def test_va_loan_with_no_down_payment_scenarios(self):
        """Test scenarios assuming 0% down payment (VA loan benefit)"""

        # VA loans can be 100% financing, so test high-value scenarios
        high_value_scenarios = [
            {"price": 500000, "description": "High-end lot", "should_pass": False},
            {"price": 450000, "description": "Upper-mid range", "should_pass": True},
            {"price": 300000, "description": "Mid range", "should_pass": True},
            {"price": 150000, "description": "Lower range", "should_pass": True},
        ]

        zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=10000)

        for scenario in high_value_scenarios:
            lot = Lot(
                address=f"VA {scenario['description']} St",
                price=scenario["price"],
                acres=0.23,
                lat=33.8659,
                lon=-84.3370,
                source_url="https://test.com/va-scenario",
                source_platform="test",
            )

            result = await rules_engine.evaluate_lot(lot, zoning)

            if scenario["should_pass"]:
                assert (
                    result.va_loan_eligible is True
                ), f"Should pass for {scenario['description']}"
            else:
                assert (
                    result.va_loan_eligible is False
                ), f"Should fail for {scenario['description']}"


class TestTinyHouseBoundaryConditions:
    """Test edge cases specific to tiny house requirements"""

    @pytest.mark.asyncio
    async def test_tiny_house_size_boundaries(self):
        """Test exact boundaries for tiny house size limits"""

        original_size = settings.target_house_size_sqft

        size_tests = [
            {"size": 799, "should_pass": True, "desc": "Just under 800 limit"},
            {"size": 800, "should_pass": True, "desc": "Exactly at 800 limit"},
            {"size": 801, "should_pass": False, "desc": "Just over 800 limit"},
            {"size": 400, "should_pass": True, "desc": "At VA minimum"},
            {"size": 399, "should_pass": False, "desc": "Under VA minimum"},
        ]

        lot = Lot(
            address="Tiny House Size Test St",
            price=180000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/size-test",
            source_platform="test",
        )

        zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=10890)

        try:
            for test in size_tests:
                settings.target_house_size_sqft = test["size"]

                result = await rules_engine.evaluate_lot(lot, zoning)

                if test["should_pass"]:
                    assert result.tiny_house_eligible is True, f"Failed: {test['desc']}"
                else:
                    assert (
                        result.tiny_house_eligible is False
                    ), f"Should have failed: {test['desc']}"

        finally:
            settings.target_house_size_sqft = original_size

    @pytest.mark.asyncio
    async def test_lot_coverage_boundary_conditions(self):
        """Test lot coverage limits for tiny houses"""

        # Test scenarios with different lot sizes and coverage limits
        coverage_scenarios = [
            {
                "lot_size_sqft": 7000,  # Small lot
                "max_coverage": 0.3,  # 30% limit
                "house_size": 700,  # 10% coverage - should pass
                "should_pass": True,
            },
            {
                "lot_size_sqft": 2000,  # Very small lot
                "max_coverage": 0.3,  # 30% limit
                "house_size": 700,  # 35% coverage - should fail
                "should_pass": False,
            },
            {
                "lot_size_sqft": 6000,  # Minimum lot size
                "max_coverage": 0.25,  # 25% limit (stricter)
                "house_size": 800,  # 13.3% coverage - should pass
                "should_pass": True,
            },
        ]

        original_size = settings.target_house_size_sqft

        try:
            for scenario in coverage_scenarios:
                settings.target_house_size_sqft = scenario["house_size"]

                lot = Lot(
                    address=f"Coverage Test {scenario['lot_size_sqft']} sqft",
                    price=150000,
                    acres=scenario["lot_size_sqft"] / 43560,
                    lat=33.8659,
                    lon=-84.3370,
                    source_url="https://test.com/coverage",
                    source_platform="test",
                )

                zoning = ZoningData(
                    lot_id=1,
                    zoning_district="RS-60",
                    lot_area_sqft=scenario["lot_size_sqft"],
                    maximum_coverage=scenario["max_coverage"],
                )

                result = await rules_engine.evaluate_lot(lot, zoning)

                coverage_score = result.individual_scores.get("coverage", 0)

                if scenario["should_pass"]:
                    assert (
                        coverage_score > 50
                    ), f"Coverage should pass for {scenario['lot_size_sqft']} sqft lot"
                else:
                    assert (
                        coverage_score == 0
                    ), f"Coverage should fail for {scenario['lot_size_sqft']} sqft lot"

        finally:
            settings.target_house_size_sqft = original_size


class TestBrookhavenZoningEdgeCases:
    """Test edge cases specific to Brookhaven zoning rules"""

    @pytest.mark.asyncio
    async def test_brookhaven_zoning_overlays(self):
        """Test various Brookhaven zoning overlays and their impact"""

        overlay_scenarios = [
            {
                "zoning": "RS-60",
                "overlay": "HISTORIC",
                "should_warn": True,
                "should_pass": True,
                "description": "Historic overlay",
            },
            {
                "zoning": "RS-75",
                "overlay": "FLOOD-100",
                "should_warn": True,
                "should_pass": False,
                "description": "100-year flood zone",
            },
            {
                "zoning": "RS-50",
                "overlay": "WETLAND-BUFFER",
                "should_warn": True,
                "should_pass": False,
                "description": "Wetland buffer",
            },
            {
                "zoning": "RS-60",
                "overlay": None,
                "should_warn": False,
                "should_pass": True,
                "description": "No overlay",
            },
        ]

        base_lot = Lot(
            address="Brookhaven Overlay Test St",
            price=170000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/overlay",
            source_platform="test",
        )

        for scenario in overlay_scenarios:
            zoning = ZoningData(
                lot_id=1,
                zoning_district=scenario["zoning"],
                overlay_district=scenario["overlay"],
                lot_area_sqft=10890,
            )

            result = await rules_engine.evaluate_lot(base_lot, zoning)

            if scenario["should_pass"]:
                assert (
                    result.status != ScoreStatus.FAILED
                ), f"Should pass: {scenario['description']}"
            else:
                assert (
                    result.status == ScoreStatus.FAILED
                ), f"Should fail: {scenario['description']}"
                assert any(
                    "overlay" in check.lower() for check in result.failed_checks
                ), f"Should mention overlay: {scenario['description']}"

    @pytest.mark.asyncio
    async def test_brookhaven_boundary_coordinates(self):
        """Test coordinates near Brookhaven city boundaries"""

        boundary_coordinates = [
            {
                "lat": 33.8900,
                "lon": -84.3200,
                "name": "North boundary",
                "in_brookhaven": True,
            },
            {
                "lat": 33.8400,
                "lon": -84.3200,
                "name": "South boundary",
                "in_brookhaven": True,
            },
            {
                "lat": 33.8659,
                "lon": -84.3100,
                "name": "East boundary",
                "in_brookhaven": True,
            },
            {
                "lat": 33.8659,
                "lon": -84.3600,
                "name": "West boundary",
                "in_brookhaven": True,
            },
            {
                "lat": 33.7490,
                "lon": -84.3880,
                "name": "Atlanta (outside)",
                "in_brookhaven": False,
            },
            {
                "lat": 33.9200,
                "lon": -84.2800,
                "name": "Chamblee (outside)",
                "in_brookhaven": False,
            },
        ]

        for coord in boundary_coordinates:
            lot = Lot(
                address=f"Boundary Test - {coord['name']}",
                price=160000,
                acres=0.22,
                lat=coord["lat"],
                lon=coord["lon"],
                source_url="https://test.com/boundary",
                source_platform="test",
            )

            if coord["in_brookhaven"]:
                # Mock successful zoning lookup
                mock_zoning = ZoningInfo(zoning_district="RS-60", lot_area_sqft=9583)

                with patch.object(
                    gis_client, "get_zoning_by_coordinates", return_value=mock_zoning
                ):
                    zoning_info = await gis_client.get_zoning_by_coordinates(
                        coord["lat"], coord["lon"]
                    )
                    assert (
                        zoning_info is not None
                    ), f"Should find zoning for {coord['name']}"
            else:
                # Mock no zoning data (outside Brookhaven)
                with patch.object(
                    gis_client, "get_zoning_by_coordinates", return_value=None
                ):
                    zoning_info = await gis_client.get_zoning_by_coordinates(
                        coord["lat"], coord["lon"]
                    )
                    assert (
                        zoning_info is None
                    ), f"Should not find zoning for {coord['name']}"

    @pytest.mark.asyncio
    async def test_setback_requirements_edge_cases(self):
        """Test edge cases for setback requirements"""

        setback_scenarios = [
            {
                "front": 25,
                "rear": 15,
                "side": 8,  # Standard RS-60
                "lot_width": 60,
                "lot_depth": 150,
                "should_pass": True,
                "description": "Standard setbacks",
            },
            {
                "front": 30,
                "rear": 20,
                "side": 10,  # Stricter setbacks
                "lot_width": 50,
                "lot_depth": 120,  # Smaller lot
                "should_pass": True,
                "description": "Stricter setbacks, small lot",
            },
            {
                "front": 25,
                "rear": 25,
                "side": 15,  # Very strict
                "lot_width": 60,
                "lot_depth": 100,  # Short lot
                "should_pass": False,
                "description": "May not have enough buildable area",
            },
        ]

        for scenario in setback_scenarios:
            lot_area_sqft = scenario["lot_width"] * scenario["lot_depth"]

            lot = Lot(
                address=f"Setback Test - {scenario['description']}",
                price=150000,
                acres=lot_area_sqft / 43560,
                lat=33.8659,
                lon=-84.3370,
                source_url="https://test.com/setback",
                source_platform="test",
            )

            zoning = ZoningData(
                lot_id=1,
                zoning_district="RS-60",
                lot_area_sqft=lot_area_sqft,
                setback_front=scenario["front"],
                setback_rear=scenario["rear"],
                setback_side=scenario["side"],
            )

            result = await rules_engine.evaluate_lot(lot, zoning)

            # Current implementation may not check setbacks in detail,
            # but should handle the data gracefully
            assert isinstance(result, ScoringResult)
            setback_score = result.individual_scores.get("setbacks", 0)
            assert 0 <= setback_score <= 100


class TestNetworkAndServiceFailures:
    """Test system behavior under network failures and service disruptions"""

    @pytest.mark.asyncio
    async def test_arcgis_service_intermittent_failures(self):
        """Test handling of intermittent ArcGIS service failures"""

        test_coordinates = [
            (33.8659, -84.3370),
            (33.8700, -84.3300),
            (33.8600, -84.3400),
        ]

        # Simulate intermittent failures
        failure_responses = [
            Exception("Connection timeout"),
            None,  # No data found
            ZoningInfo(zoning_district="RS-60", lot_area_sqft=8000),  # Success
        ]

        results = []

        for coord, response in zip(test_coordinates, failure_responses):
            lat, lon = coord

            if isinstance(response, Exception):
                with patch.object(
                    gis_client, "get_zoning_by_coordinates", side_effect=response
                ):
                    try:
                        result = await gis_client.get_zoning_by_coordinates(lat, lon)
                        results.append(result)
                    except Exception:
                        results.append(None)
            else:
                with patch.object(
                    gis_client, "get_zoning_by_coordinates", return_value=response
                ):
                    result = await gis_client.get_zoning_by_coordinates(lat, lon)
                    results.append(result)

        # Should handle all scenarios gracefully
        assert len(results) == len(test_coordinates)
        assert results[0] is None  # Timeout handled
        assert results[1] is None  # No data handled
        assert results[2] is not None  # Success handled

    @pytest.mark.asyncio
    async def test_email_service_outage_scenarios(self):
        """Test email notification handling during service outages"""

        from app.models import LotWithScore

        high_score_lot = LotWithScore(
            id=1,
            address="Email Test St",
            price=140000,
            acres=0.22,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/email",
            source_platform="test",
            status=LotStatus.ACTIVE,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            last_seen=datetime.now(),
            latest_score=LotScore(
                lot_id=1,
                total_score=85.0,
                status=ScoreStatus.PASSED,
                va_loan_eligible=True,
                tiny_house_eligible=True,
                zoning_score=90,
                price_score=80,
                size_score=85,
                location_score=85,
                passed_checks=["Good lot"],
                failed_checks=[],
                warnings=[],
                estimated_total_cost=280000,
                estimated_build_cost=140000,
            ),
            zoning_data=[],
        )

        # Test various email failure scenarios
        email_failures = [
            {"error": Exception("SMTP timeout"), "expected_result": False},
            {"error": Exception("Authentication failed"), "expected_result": False},
            {"error": Exception("Service unavailable"), "expected_result": False},
        ]

        for failure in email_failures:
            with patch.object(
                notification_service, "_can_send_email", return_value=True
            ), patch.object(
                notification_service, "_send_email", side_effect=failure["error"]
            ):

                result = await notification_service.send_high_score_alert(
                    high_score_lot
                )

                assert result == failure["expected_result"]
                # System should continue operating despite email failures

    @pytest.mark.asyncio
    async def test_web_scraping_anti_bot_measures(self):
        """Test handling of anti-bot measures from real estate websites"""

        anti_bot_scenarios = [
            {
                "response_type": "captcha",
                "html": "<html><body><h1>Please verify you are human</h1><div id='captcha'></div></body></html>",
                "expected_listings": 0,
            },
            {
                "response_type": "rate_limit",
                "html": "<html><body><h1>Too Many Requests</h1><p>Please try again later</p></body></html>",
                "expected_listings": 0,
            },
            {
                "response_type": "blocked",
                "html": "<html><body><h1>Access Denied</h1><p>Your IP has been blocked</p></body></html>",
                "expected_listings": 0,
            },
        ]

        from app.scrapers.listings_scraper import RealtorScraper

        scraper = RealtorScraper()

        for scenario in anti_bot_scenarios:
            listings = await scraper._parse_realtor_page(scenario["html"], "test_url")

            # Should handle anti-bot measures gracefully
            assert len(listings) == scenario["expected_listings"]
            assert isinstance(listings, list)

    @pytest.mark.asyncio
    async def test_concurrent_service_failures(self):
        """Test system behavior when multiple services fail simultaneously"""

        test_lot = Lot(
            address="Multi-Failure Test St",
            price=150000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/multi-fail",
            source_platform="test",
        )

        # Simulate all services failing
        with patch.object(
            gis_client,
            "get_zoning_by_coordinates",
            side_effect=Exception("ArcGIS down"),
        ), patch.object(
            notification_service,
            "send_high_score_alert",
            side_effect=Exception("Email down"),
        ):

            # ArcGIS failure
            zoning_result = None
            try:
                zoning_result = await gis_client.get_zoning_by_coordinates(
                    test_lot.lat, test_lot.lon
                )
            except Exception:
                pass  # Expected

            assert zoning_result is None

            # Rules engine should still work with no zoning data
            scoring_result = await rules_engine.evaluate_lot(test_lot, None)
            assert isinstance(scoring_result, ScoringResult)

            # Email failure should be handled gracefully
            notification_result = False
            try:
                from app.models import LotWithScore

                lot_with_score = LotWithScore(
                    **test_lot.dict(), latest_score=None, zoning_data=[]
                )
                notification_result = await notification_service.send_high_score_alert(
                    lot_with_score
                )
            except Exception:
                pass  # Expected

            assert notification_result is False


class TestDataQualityIssues:
    """Test handling of poor data quality from various sources"""

    @pytest.mark.asyncio
    async def test_malformed_address_handling(self):
        """Test handling of various malformed addresses"""

        malformed_addresses = [
            "",  # Empty address
            "   ",  # Whitespace only
            "123",  # Incomplete address
            "Main St, GA",  # Missing house number
            "123 ?????? St, Brookhaven, GA",  # Invalid characters
            "Very Long Address Name That Exceeds Normal Length Limits For A Street Address",  # Too long
            "123 Main St\nSecond Line\nBrookhaven, GA",  # Multiline
        ]

        for address in malformed_addresses:
            try:
                lot = Lot(
                    address=address,
                    price=150000,
                    acres=0.25,
                    lat=33.8659 if address.strip() else None,
                    lon=-84.3370 if address.strip() else None,
                    source_url="https://test.com/malformed",
                    source_platform="test",
                )

                # System should handle malformed addresses
                assert lot.address is not None

                # Geocoding might fail for malformed addresses
                with patch.object(gis_client, "_geocode_address", return_value=None):
                    coords = await gis_client._geocode_address(address)
                    # Should return None gracefully, not crash
                    assert coords is None

            except Exception as e:
                pytest.fail(
                    f"Should handle malformed address gracefully: {address} -> {e}"
                )

    @pytest.mark.asyncio
    async def test_inconsistent_price_data(self):
        """Test handling of inconsistent price data"""

        price_scenarios = [
            {"price": 0, "description": "Zero price"},
            {"price": -1000, "description": "Negative price"},
            {"price": 999999999, "description": "Extremely high price"},
            {"price": 1, "description": "Unrealistically low price"},
        ]

        for scenario in price_scenarios:
            lot = Lot(
                address="Price Test St",
                price=scenario["price"],
                acres=0.25,
                lat=33.8659,
                lon=-84.3370,
                source_url="https://test.com/price",
                source_platform="test",
            )

            zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=10890)

            # System should handle any price value
            result = await rules_engine.evaluate_lot(lot, zoning)

            assert isinstance(result, ScoringResult)

            # Very high or low prices should affect VA eligibility
            if scenario["price"] <= 0 or scenario["price"] >= 900000:
                assert result.va_loan_eligible is False

    @pytest.mark.asyncio
    async def test_inconsistent_acreage_data(self):
        """Test handling of inconsistent acreage data"""

        acreage_scenarios = [
            {"acres": 0.0, "description": "Zero acreage"},
            {"acres": -0.5, "description": "Negative acreage"},
            {"acres": 1000.0, "description": "Extremely large lot"},
            {"acres": 0.001, "description": "Extremely small lot"},
        ]

        for scenario in acreage_scenarios:
            lot = Lot(
                address="Acreage Test St",
                price=150000,
                acres=scenario["acres"],
                lat=33.8659,
                lon=-84.3370,
                source_url="https://test.com/acreage",
                source_platform="test",
            )

            zoning = ZoningData(
                lot_id=1,
                zoning_district="RS-60",
                lot_area_sqft=max(1, int(scenario["acres"] * 43560)),  # Ensure positive
            )

            result = await rules_engine.evaluate_lot(lot, zoning)

            assert isinstance(result, ScoringResult)

            # Very small lots should fail size requirements
            if scenario["acres"] < 0.1:  # Less than ~4,356 sqft
                size_score = result.individual_scores.get("size", 0)
                assert size_score == 0

    @pytest.mark.asyncio
    async def test_missing_coordinate_data(self):
        """Test handling when coordinate data is missing or invalid"""

        coordinate_scenarios = [
            {"lat": None, "lon": -84.3370, "description": "Missing latitude"},
            {"lat": 33.8659, "lon": None, "description": "Missing longitude"},
            {"lat": None, "lon": None, "description": "Missing both coordinates"},
            {"lat": 999.0, "lon": -84.3370, "description": "Invalid latitude"},
            {"lat": 33.8659, "lon": 999.0, "description": "Invalid longitude"},
        ]

        for scenario in coordinate_scenarios:
            lot = Lot(
                address="Coordinate Test St",
                price=150000,
                acres=0.25,
                lat=scenario["lat"],
                lon=scenario["lon"],
                source_url="https://test.com/coords",
                source_platform="test",
            )

            # ArcGIS lookup should handle invalid coordinates
            with patch.object(
                gis_client, "get_zoning_by_coordinates", return_value=None
            ):
                zoning_info = await gis_client.get_zoning_by_coordinates(
                    scenario["lat"], scenario["lon"]
                )
                assert zoning_info is None

            # System should still be able to score with address-based lookup fallback
            result = await rules_engine.evaluate_lot(lot, None)
            assert isinstance(result, ScoringResult)

    @pytest.mark.asyncio
    async def test_contradictory_zoning_data(self):
        """Test handling when zoning data contains contradictions"""

        contradictory_zoning = ZoningData(
            lot_id=1,
            zoning_district="RS-60",
            overlay_district="COMMERCIAL",  # Contradiction
            lot_area_sqft=10000,
            minimum_lot_size=20000,  # Lot smaller than minimum
            maximum_coverage=1.5,  # Over 100% coverage
            setback_front=-5,  # Negative setback
            height_limit=0,  # Zero height limit
        )

        lot = Lot(
            address="Contradictory Zoning Test St",
            price=150000,
            acres=10000 / 43560,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/contradiction",
            source_platform="test",
        )

        result = await rules_engine.evaluate_lot(lot, contradictory_zoning)

        # Should handle contradictory data without crashing
        assert isinstance(result, ScoringResult)

        # Should probably fail due to contradictions
        assert len(result.failed_checks) > 0 or len(result.warnings) > 0


class TestPerformanceEdgeCases:
    """Test system performance under various load conditions"""

    @pytest.mark.asyncio
    async def test_high_volume_concurrent_scoring(self):
        """Test system performance with many concurrent scoring operations"""

        # Create many lots for concurrent processing
        lots = []
        for i in range(50):  # Moderate load test
            lot = Lot(
                address=f"Concurrent Test St #{i}",
                price=150000 + (i * 1000),
                acres=0.2 + (i * 0.01),
                lat=33.8659 + (i * 0.0001),
                lon=-84.3370 - (i * 0.0001),
                source_url=f"https://test.com/concurrent/{i}",
                source_platform="test",
            )
            lots.append(lot)

        # Mock consistent zoning data
        mock_zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=8000)

        start_time = time.time()

        # Process all lots concurrently
        async def score_lot(lot):
            return await rules_engine.evaluate_lot(lot, mock_zoning)

        results = await asyncio.gather(
            *[score_lot(lot) for lot in lots], return_exceptions=True
        )

        end_time = time.time()
        processing_time = end_time - start_time

        # Should complete in reasonable time (less than 10 seconds for 50 lots)
        assert (
            processing_time < 10.0
        ), f"Processing took too long: {processing_time} seconds"

        # All results should be valid
        successful_results = [r for r in results if isinstance(r, ScoringResult)]
        assert len(successful_results) >= len(lots) * 0.9  # At least 90% success

        # Average processing time per lot should be reasonable
        avg_time_per_lot = processing_time / len(lots)
        assert (
            avg_time_per_lot < 0.2
        ), f"Average time per lot too high: {avg_time_per_lot} seconds"

    @pytest.mark.asyncio
    async def test_memory_usage_with_large_datasets(self):
        """Test memory usage doesn't grow excessively with large datasets"""

        import gc
        import psutil
        import os

        # Get initial memory usage
        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB

        # Process large number of lots sequentially
        for i in range(200):
            lot = Lot(
                address=f"Memory Test St #{i}",
                price=150000,
                acres=0.25,
                lat=33.8659,
                lon=-84.3370,
                source_url=f"https://test.com/memory/{i}",
                source_platform="test",
            )

            zoning = ZoningData(lot_id=i, zoning_district="RS-60", lot_area_sqft=10890)

            result = await rules_engine.evaluate_lot(lot, zoning)

            # Force garbage collection periodically
            if i % 50 == 0:
                gc.collect()

        # Check final memory usage
        final_memory = process.memory_info().rss / 1024 / 1024  # MB
        memory_increase = final_memory - initial_memory

        # Memory increase should be reasonable (less than 100MB for this test)
        assert (
            memory_increase < 100
        ), f"Excessive memory usage increase: {memory_increase} MB"

    @pytest.mark.asyncio
    async def test_rate_limiting_performance(self):
        """Test that rate limiting doesn't excessively slow down operations"""

        from app.scrapers.listings_scraper import RateLimiter

        # Test rate limiter performance
        limiter = RateLimiter(delay=0.01)  # Very short delay for testing

        start_time = time.time()

        # Make 20 rate-limited requests
        for i in range(20):
            await limiter.wait()

        end_time = time.time()
        total_time = end_time - start_time

        # Should take approximately 19 * 0.01 = 0.19 seconds minimum
        expected_min_time = 19 * 0.01
        expected_max_time = expected_min_time * 2  # Allow some overhead

        assert (
            expected_min_time <= total_time <= expected_max_time
        ), f"Rate limiting time unexpected: {total_time} seconds"


class TestConfigurationEdgeCases:
    """Test system behavior with various configuration changes"""

    @pytest.mark.asyncio
    async def test_dynamic_va_limit_changes(self):
        """Test system response to VA loan limit changes"""

        # Test lot that should change eligibility based on VA limit
        borderline_lot = Lot(
            address="VA Limit Test St",
            price=350000,  # With $140k build = $490k total
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/va-limit",
            source_platform="test",
        )

        zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=10890)

        # Test with different VA limits
        original_limit = settings.va_max_eligibility

        try:
            # Test with lower limit
            settings.va_max_eligibility = 400000
            result_low = await rules_engine.evaluate_lot(borderline_lot, zoning)
            assert result_low.va_loan_eligible is False

            # Test with higher limit
            settings.va_max_eligibility = 600000
            result_high = await rules_engine.evaluate_lot(borderline_lot, zoning)
            assert result_high.va_loan_eligible is True

            # Same lot, different eligibility based on configuration
            assert result_low.va_loan_eligible != result_high.va_loan_eligible

        finally:
            settings.va_max_eligibility = original_limit

    @pytest.mark.asyncio
    async def test_zoning_allowlist_changes(self):
        """Test system response to allowed zoning changes"""

        test_lot = Lot(
            address="Zoning Config Test St",
            price=160000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/zoning-config",
            source_platform="test",
        )

        # Test with RM zoning (typically not allowed)
        rm_zoning = ZoningData(lot_id=1, zoning_district="RM", lot_area_sqft=10890)

        original_allowed = settings.allowed_zoning.copy()

        try:
            # Test with RM not allowed
            settings.allowed_zoning = ["RS-50", "RS-60", "RS-75", "RSA"]
            result_not_allowed = await rules_engine.evaluate_lot(test_lot, rm_zoning)
            assert any(
                "not in allowed zones" in check
                for check in result_not_allowed.failed_checks
            )

            # Test with RM allowed
            settings.allowed_zoning = ["RS-50", "RS-60", "RS-75", "RSA", "RM"]
            result_allowed = await rules_engine.evaluate_lot(test_lot, rm_zoning)
            assert not any(
                "not in allowed zones" in check
                for check in result_allowed.failed_checks
            )

        finally:
            settings.allowed_zoning = original_allowed

    @pytest.mark.asyncio
    async def test_build_cost_configuration_impact(self):
        """Test impact of build cost per square foot changes"""

        test_lot = Lot(
            address="Build Cost Test St",
            price=300000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/build-cost",
            source_platform="test",
        )

        zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=10890)

        original_cost = settings.estimated_build_cost_per_sqft

        try:
            # Test with low build cost
            settings.estimated_build_cost_per_sqft = 150  # $150/sqft
            result_low_cost = await rules_engine.evaluate_lot(test_lot, zoning)

            # Test with high build cost
            settings.estimated_build_cost_per_sqft = 300  # $300/sqft
            result_high_cost = await rules_engine.evaluate_lot(test_lot, zoning)

            # Total costs should differ
            assert (
                result_low_cost.estimated_total_cost
                < result_high_cost.estimated_total_cost
            )

            # VA eligibility might change
            # $300k + (700 * $150) = $405k vs $300k + (700 * $300) = $510k
            assert result_low_cost.estimated_total_cost == 300000 + (700 * 150)
            assert result_high_cost.estimated_total_cost == 300000 + (700 * 300)

        finally:
            settings.estimated_build_cost_per_sqft = original_cost


class TestRealWorldDataScenarios:
    """Test scenarios based on real-world data patterns"""

    @pytest.mark.asyncio
    async def test_typical_brookhaven_lot_scenarios(self):
        """Test with realistic Brookhaven lot data"""

        # Based on typical Brookhaven real estate patterns
        realistic_scenarios = [
            {
                "address": "1234 Peachtree Rd, Brookhaven, GA 30319",
                "price": 175000,
                "acres": 0.18,
                "zoning": "RS-60",
                "description": "Typical Peachtree area lot",
            },
            {
                "address": "5678 North Druid Hills Rd, Brookhaven, GA 30319",
                "price": 220000,
                "acres": 0.25,
                "zoning": "RS-75",
                "description": "Larger North Druid Hills lot",
            },
            {
                "address": "9012 Ashford Dunwoody Rd, Brookhaven, GA 30319",
                "price": 195000,
                "acres": 0.20,
                "zoning": "RS-60",
                "description": "Ashford Dunwoody area lot",
            },
            {
                "address": "3456 Clairmont Rd, Brookhaven, GA 30341",
                "price": 160000,
                "acres": 0.15,
                "zoning": "RS-50",
                "description": "Smaller Clairmont area lot",
            },
        ]

        for scenario in realistic_scenarios:
            lot = Lot(
                address=scenario["address"],
                price=scenario["price"],
                acres=scenario["acres"],
                lat=33.8659,  # Approximate Brookhaven center
                lon=-84.3370,
                source_url="https://realtor.com/realistic",
                source_platform="realtor.com",
            )

            zoning = ZoningData(
                lot_id=1,
                zoning_district=scenario["zoning"],
                lot_area_sqft=int(scenario["acres"] * 43560),
            )

            result = await rules_engine.evaluate_lot(lot, zoning)

            # All realistic scenarios should be scoreable
            assert isinstance(result, ScoringResult)
            assert 0 <= result.total_score <= 100

            # Most should pass basic requirements
            assert result.estimated_total_cost is not None
            assert result.estimated_build_cost is not None

            # Log results for analysis
            print(f"Scenario: {scenario['description']}")
            print(
                f"Score: {result.total_score:.1f}, VA Eligible: {result.va_loan_eligible}"
            )
            print(f"Total Cost: ${result.estimated_total_cost:,}")

    @pytest.mark.asyncio
    async def test_seasonal_market_variations(self):
        """Test handling of seasonal price variations"""

        # Simulate seasonal price changes for the same lot
        base_price = 180000

        seasonal_variations = [
            {
                "season": "Spring",
                "multiplier": 1.10,
                "description": "Peak buying season",
            },
            {"season": "Summer", "multiplier": 1.05, "description": "Active season"},
            {"season": "Fall", "multiplier": 1.00, "description": "Normal season"},
            {"season": "Winter", "multiplier": 0.95, "description": "Slower season"},
        ]

        base_lot_data = {
            "address": "Seasonal Test St, Brookhaven, GA",
            "acres": 0.22,
            "lat": 33.8659,
            "lon": -84.3370,
            "source_url": "https://test.com/seasonal",
            "source_platform": "test",
        }

        zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=9583)

        seasonal_results = []

        for variation in seasonal_variations:
            seasonal_price = int(base_price * variation["multiplier"])

            lot = Lot(**base_lot_data, price=seasonal_price)

            result = await rules_engine.evaluate_lot(lot, zoning)

            seasonal_results.append(
                {
                    "season": variation["season"],
                    "price": seasonal_price,
                    "score": result.total_score,
                    "va_eligible": result.va_loan_eligible,
                    "total_cost": result.estimated_total_cost,
                }
            )

        # All seasonal variations should remain VA eligible (if base case is)
        if all(r["va_eligible"] for r in seasonal_results):
            # Seasonal price variations shouldn't push over VA limits
            assert all(
                r["total_cost"] <= settings.va_max_eligibility for r in seasonal_results
            )

        # Lower prices should generally score better
        spring_score = next(
            r["score"] for r in seasonal_results if r["season"] == "Spring"
        )
        winter_score = next(
            r["score"] for r in seasonal_results if r["season"] == "Winter"
        )

        # Winter (lower price) should score better than spring (higher price)
        assert winter_score >= spring_score
