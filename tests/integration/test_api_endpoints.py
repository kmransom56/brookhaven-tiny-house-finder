"""
Comprehensive API Endpoint Tests for Brookhaven Bungalow Court Application

This test suite covers:
- All API endpoints with proper request/response validation
- Authentication and authorization
- Input validation and sanitization
- Error handling and edge cases
- Rate limiting and security features
"""

import pytest
import asyncio
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from unittest.mock import patch, Mock, AsyncMock
from datetime import datetime, timedelta
import json
from typing import Dict, Any

from main import app
from app.core.database import get_session_dependency
from app.models import Lot, LotScore, ZoningData, Lender, BungalowCourtAnalysis
from app.services.arcgis_client import ZoningInfo
from tests.conftest import assert_valid_lot_score, assert_valid_zoning_info


@pytest.fixture
def client(async_test_session):
    """Create test client with test database session"""

    def get_test_session():
        return async_test_session

    app.dependency_overrides[get_session_dependency] = get_test_session

    # The real job scheduler binds an AsyncIOScheduler to the event loop
    # active when it's first started. TestClient tears down its event loop
    # on exit, so starting it again in a later test fails with "Event loop
    # is closed". The background job scheduler isn't under test here, so
    # stub it out for the lifespan handler's start()/stop() calls.
    with patch("app.jobs.scheduler.job_scheduler.start"), patch(
        "app.jobs.scheduler.job_scheduler.stop"
    ):
        with TestClient(app) as test_client:
            # The rate limiter's in-memory storage is a process-wide
            # singleton shared across every test file that imports `app`.
            # Reset it so earlier tests' requests (including their hourly
            # bucket) can't exhaust this test's limit.
            app.state.limiter.reset()
            yield test_client

    # Clear overrides after test
    app.dependency_overrides.clear()


@pytest.fixture
def sample_lot_data():
    """Sample lot data for testing"""
    return {
        "address": "123 Test Avenue, Brookhaven, GA 30319",
        "price": 150000,
        "acres": 0.25,
        "source_url": "https://test.example.com/listing1",
    }


@pytest.fixture
def sample_coordinates():
    """Sample coordinates data for testing"""
    return {
        "address": "456 Test Street, Brookhaven, GA 30319",
        "price": 175000,
        "acres": 0.30,
        "lat": 33.8659,
        "lon": -84.3370,
        "source_url": "https://test.example.com/listing2",
    }


@pytest.mark.unit
class TestHealthEndpoints:
    """Test health check endpoints"""

    def test_basic_health_check(self, client):
        """Test basic health endpoint"""
        response = client.get("/api/v1/health")

        assert response.status_code == 200
        data = response.json()

        assert "status" in data
        assert data["status"] in ["healthy", "degraded", "unhealthy"]
        assert "timestamp" in data
        assert "services" in data
        assert isinstance(data["services"], dict)

    def test_detailed_health_check(self, client):
        """Test detailed health endpoint"""
        response = client.get("/api/v1/health/detailed")

        assert response.status_code in [200, 503]  # 503 if services degraded
        data = response.json()

        assert "services" in data
        assert "database" in data["services"]
        assert "timestamp" in data

        if "metrics" in data:
            assert isinstance(data["metrics"], dict)

    def test_health_check_correlation_id(self, client):
        """Test that health checks include correlation ID"""
        headers = {"X-Correlation-ID": "test-correlation-123"}
        response = client.get("/api/v1/health", headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data.get("correlation_id") == "test-correlation-123"

    @patch("app.api.endpoints.gis_client.test_connection")
    def test_health_check_with_arcgis_timeout(self, mock_arcgis, client):
        """Test health check when ArcGIS times out"""
        mock_arcgis.side_effect = asyncio.TimeoutError()

        response = client.get("/api/v1/health")
        data = response.json()

        # Should handle timeout gracefully
        assert response.status_code in [200, 503]
        assert data["services"]["arcgis"] in ["degraded", "timeout"]


@pytest.mark.unit
class TestLotScoringEndpoints:
    """Test lot scoring API endpoints"""

    @patch("app.api.endpoints.gis_client.get_zoning_by_address")
    @patch("app.services.rules_engine.rules_engine.evaluate_lot")
    def test_score_lot_by_address_success(
        self, mock_evaluate, mock_zoning, client, sample_lot_data, mock_arcgis_client
    ):
        """Test successful lot scoring by address"""
        # Setup mocks
        mock_zoning_info = ZoningInfo(
            zoning_district="RS-60",
            overlay_district=None,
            lot_area_sqft=10000,
            parcel_id="TEST-001",
        )
        mock_zoning.return_value = mock_zoning_info

        mock_scoring_result = Mock()
        mock_scoring_result.total_score = 85.5
        mock_scoring_result.status = "passed"
        mock_scoring_result.individual_scores = {
            "zoning": 90,
            "budget": 85,
            "size": 80,
            "location": 90,
        }
        mock_scoring_result.va_loan_eligible = True
        mock_scoring_result.tiny_house_eligible = True
        mock_scoring_result.passed_checks = ["Zoning compatible", "Price within budget"]
        mock_scoring_result.failed_checks = []
        mock_scoring_result.warnings = ["Check permits"]
        mock_scoring_result.estimated_total_cost = 280000
        mock_scoring_result.estimated_build_cost = 140000
        mock_evaluate.return_value = mock_scoring_result

        # Make request
        response = client.post("/api/v1/lots/score-address", json=sample_lot_data)

        assert response.status_code == 200
        data = response.json()

        # Validate response structure
        assert data["address"] == sample_lot_data["address"]
        assert data["price"] == sample_lot_data["price"]
        assert data["acres"] == sample_lot_data["acres"]

        # Validate score data
        assert "latest_score" in data
        score = data["latest_score"]
        assert score["total_score"] == 85.5
        assert score["status"] == "passed"
        assert score["va_loan_eligible"] == True
        assert score["tiny_house_eligible"] == True

        # Validate zoning data
        assert "zoning_data" in data
        assert len(data["zoning_data"]) == 1
        assert data["zoning_data"][0]["zoning_district"] == "RS-60"

    def test_score_lot_by_address_validation_errors(self, client):
        """Test input validation for address scoring"""
        invalid_data_sets = [
            # Missing required fields
            {"address": "123 Test St"},
            {"price": 150000, "acres": 0.25},
            # Invalid data types
            {
                "address": 123,
                "price": 150000,
                "acres": 0.25,
                "source_url": "http://test.com",
            },
            {
                "address": "123 Test St",
                "price": "invalid",
                "acres": 0.25,
                "source_url": "http://test.com",
            },
            {
                "address": "123 Test St",
                "price": 150000,
                "acres": "invalid",
                "source_url": "http://test.com",
            },
            # Invalid values
            {
                "address": "",
                "price": 150000,
                "acres": 0.25,
                "source_url": "http://test.com",
            },
            {
                "address": "123 Test St",
                "price": -1000,
                "acres": 0.25,
                "source_url": "http://test.com",
            },
            {
                "address": "123 Test St",
                "price": 150000,
                "acres": -0.1,
                "source_url": "http://test.com",
            },
            # XSS attempt
            {
                "address": "<script>alert('xss')</script>",
                "price": 150000,
                "acres": 0.25,
                "source_url": "javascript:alert('xss')",
            },
        ]

        for invalid_data in invalid_data_sets:
            response = client.post("/api/v1/lots/score-address", json=invalid_data)
            assert response.status_code == 422, f"Should reject: {invalid_data}"

    @patch("app.api.endpoints.gis_client.get_zoning_by_coordinates")
    @patch("app.services.rules_engine.rules_engine.evaluate_lot")
    def test_score_lot_by_coordinates_success(
        self, mock_evaluate, mock_zoning, client, sample_coordinates, mock_arcgis_client
    ):
        """Test successful lot scoring by coordinates"""
        # Setup mocks similar to address test
        mock_zoning_info = ZoningInfo(
            zoning_district="RS-50",
            overlay_district="Historic",
            lot_area_sqft=8000,
            parcel_id="TEST-002",
        )
        mock_zoning.return_value = mock_zoning_info

        mock_scoring_result = Mock()
        mock_scoring_result.total_score = 78.0
        mock_scoring_result.status = "passed"
        mock_scoring_result.individual_scores = {
            "zoning": 85,
            "budget": 75,
            "size": 80,
            "location": 85,
        }
        mock_scoring_result.va_loan_eligible = True
        mock_scoring_result.tiny_house_eligible = False
        mock_scoring_result.passed_checks = ["Price acceptable"]
        mock_scoring_result.failed_checks = ["Size too small for tiny house"]
        mock_scoring_result.warnings = []
        mock_scoring_result.estimated_total_cost = 300000
        mock_scoring_result.estimated_build_cost = 150000
        mock_evaluate.return_value = mock_scoring_result

        response = client.post(
            "/api/v1/lots/score-coordinates", json=sample_coordinates
        )

        assert response.status_code == 200
        data = response.json()

        # Validate coordinate-specific fields
        assert data["lat"] == sample_coordinates["lat"]
        assert data["lon"] == sample_coordinates["lon"]

        # Validate score
        score = data["latest_score"]
        assert score["total_score"] == 78.0
        assert score["va_loan_eligible"] == True
        assert score["tiny_house_eligible"] == False

        # Validate zoning with overlay district
        zoning = data["zoning_data"][0]
        assert zoning["zoning_district"] == "RS-50"
        assert zoning["overlay_district"] == "Historic"

    def test_score_lot_coordinates_validation(self, client):
        """Test coordinate validation"""
        invalid_coordinates = [
            # Invalid latitude/longitude
            {
                "address": "Test Address",
                "price": 150000,
                "acres": 0.25,
                "lat": 200,  # Invalid latitude
                "lon": -84.3370,
                "source_url": "http://test.com",
            },
            {
                "address": "Test Address",
                "price": 150000,
                "acres": 0.25,
                "lat": 33.8659,
                "lon": 200,  # Invalid longitude
                "source_url": "http://test.com",
            },
        ]

        for invalid_data in invalid_coordinates:
            response = client.post("/api/v1/lots/score-coordinates", json=invalid_data)
            assert response.status_code == 422


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
