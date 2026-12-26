"""
Pytest configuration for the Brookhaven Tiny House Lot Automation System test suite

This configuration provides:
- Test discovery and execution settings
- Custom fixtures and markers
- Test environment setup
- Coverage reporting configuration
- Integration test database setup
- Mock service configurations
"""

import pytest
import pytest_asyncio
import asyncio
import tempfile
import os
from unittest.mock import Mock, patch
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session
from app.core.config import settings


# Pytest configuration
def pytest_configure(config):
    """Configure pytest with custom markers and settings"""
    config.addinivalue_line("markers", "unit: Unit tests for individual components")
    config.addinivalue_line(
        "markers", "integration: Integration tests across components"
    )
    config.addinivalue_line(
        "markers", "scenarios: Edge case and real-world scenario tests"
    )
    config.addinivalue_line("markers", "slow: Tests that take longer to run")
    config.addinivalue_line(
        "markers", "network: Tests that require network connectivity"
    )
    config.addinivalue_line("markers", "email: Tests that involve email functionality")
    config.addinivalue_line(
        "markers", "arcgis: Tests that interact with ArcGIS services"
    )
    config.addinivalue_line("markers", "scraping: Tests that involve web scraping")


# Async test support
@pytest.fixture(scope="session")
def event_loop():
    """Create an event loop for async tests"""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# Database fixtures
@pytest.fixture(scope="session")
def test_database_url():
    """Create a temporary test database URL"""
    # Use in-memory SQLite for fast tests
    return "sqlite:///:memory:"


@pytest.fixture(scope="session")
def test_engine(test_database_url):
    """Create test database engine"""
    engine = create_engine(
        test_database_url,
        echo=False,
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture
def test_session(test_engine):
    """Create test database session with automatic rollback"""
    connection = test_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture(scope="session")
def async_test_engine():
    """Create an async test database engine for services that use AsyncSession"""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    return engine


@pytest_asyncio.fixture
async def async_test_session(async_test_engine):
    """Create an async test database session with automatic rollback"""
    async with async_test_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    connection = await async_test_engine.connect()
    transaction = await connection.begin()
    session = AsyncSession(bind=connection, expire_on_commit=False)

    yield session

    await session.close()
    await transaction.rollback()
    await connection.close()


# Configuration fixtures
@pytest.fixture(autouse=True)
def test_settings():
    """Override settings for testing"""
    original_values = {}

    # Store original values
    test_overrides = {
        "debug": True,
        "database_url": "sqlite:///:memory:",
        "va_max_eligibility": 600000,
        "target_house_size_sqft": 700,
        "estimated_build_cost_per_sqft": 200,
        "request_delay": 0.1,  # Faster for tests
        "smtp_user": "test@example.com",
        "smtp_password": "test_password",
        "notify_email": "notify@example.com",
    }

    for key, test_value in test_overrides.items():
        if hasattr(settings, key):
            original_values[key] = getattr(settings, key)
            setattr(settings, key, test_value)

    yield settings

    # Restore original values
    for key, original_value in original_values.items():
        setattr(settings, key, original_value)


# Service mock fixtures
@pytest.fixture
def mock_arcgis_client():
    """Mock ArcGIS client for testing"""
    with patch("app.services.arcgis_client.gis_client") as mock_client:
        # Configure default successful responses
        from app.services.arcgis_client import ZoningInfo

        mock_client.get_zoning_by_coordinates.return_value = ZoningInfo(
            zoning_district="RS-60",
            overlay_district=None,
            lot_area_sqft=10000,
            parcel_id="TEST-001",
        )

        mock_client.get_zoning_by_address.return_value = ZoningInfo(
            zoning_district="RS-60",
            overlay_district=None,
            lot_area_sqft=10000,
            parcel_id="TEST-001",
        )

        mock_client.test_connection.return_value = True

        yield mock_client


@pytest.fixture
def mock_email_service():
    """Mock email service for testing"""
    with patch("app.services.email_service.notification_service") as mock_service:
        mock_service._can_send_email.return_value = True
        mock_service._send_email.return_value = True
        mock_service.send_high_score_alert.return_value = True
        mock_service.send_daily_digest.return_value = True
        mock_service.send_weekly_summary.return_value = True

        yield mock_service


@pytest.fixture
def mock_scraping_service():
    """Mock scraping service for testing"""
    with patch("app.scrapers.listings_scraper.scraping_service") as mock_service:
        from app.scrapers.listings_scraper import ListingData

        # Default mock listings
        mock_listings = [
            ListingData(
                address="123 Mock St, Brookhaven, GA",
                price=150000,
                acres=0.25,
                source_url="https://mock.com/listing1",
                source_platform="mock.com",
                description="Mock listing 1",
                mls_id="MOCK001",
            ),
            ListingData(
                address="456 Test Ave, Brookhaven, GA",
                price=175000,
                acres=0.30,
                source_url="https://mock.com/listing2",
                source_platform="mock.com",
                description="Mock listing 2",
                mls_id="MOCK002",
            ),
        ]

        mock_service.scrape_all_platforms.return_value = mock_listings

        yield mock_service


# Test data fixtures
@pytest.fixture
def sample_lots():
    """Generate sample lot data for testing"""
    from app.models import Lot, LotStatus
    from datetime import datetime

    lots = []
    for i in range(5):
        lot = Lot(
            id=i + 1,
            address=f"{100 + i*10} Sample St, Brookhaven, GA 30319",
            price=140000 + (i * 15000),
            acres=0.20 + (i * 0.03),
            lat=33.8659 + (i * 0.001),
            lon=-84.3370 - (i * 0.001),
            source_url=f"https://test.com/sample{i}",
            source_platform="test",
            status=LotStatus.ACTIVE,
            created_at=datetime.now(),
            updated_at=datetime.now(),
            last_seen=datetime.now(),
        )
        lots.append(lot)

    return lots


@pytest.fixture
def sample_zoning_data():
    """Generate sample zoning data for testing"""
    from app.models import ZoningData

    zoning_list = []
    zoning_types = ["RS-50", "RS-60", "RS-75", "RSA", "C-1"]

    for i in range(5):
        zoning = ZoningData(
            id=i + 1,
            lot_id=i + 1,
            zoning_district=zoning_types[i],
            overlay_district=None if i < 3 else "OVERLAY",
            lot_area_sqft=8000 + (i * 2000),
            parcel_id=f"18-100-{i:03d}-001",
            minimum_lot_size=6000,
            maximum_coverage=0.3,
            setback_front=25.0,
            setback_rear=15.0,
            setback_side=8.0,
            height_limit=35.0,
        )
        zoning_list.append(zoning)

    return zoning_list


@pytest.fixture
def sample_scores():
    """Generate sample score data for testing"""
    from app.models import LotScore, ScoreStatus
    from datetime import datetime

    scores = []
    for i in range(5):
        score = LotScore(
            id=i + 1,
            lot_id=i + 1,
            total_score=85.0 - (i * 10),  # Decreasing scores
            status=ScoreStatus.PASSED if i < 3 else ScoreStatus.FAILED,
            zoning_score=90.0 - (i * 5),
            price_score=85.0 - (i * 8),
            size_score=80.0 - (i * 5),
            location_score=90.0,
            va_loan_eligible=i < 4,  # First 4 eligible
            tiny_house_eligible=i < 3,  # First 3 eligible
            passed_checks=[f"Check {j}" for j in range(3 - i)],
            failed_checks=[f"Failed {j}" for j in range(i)],
            warnings=[f"Warning {j}" for j in range(i // 2)],
            estimated_total_cost=280000 + (i * 20000),
            estimated_build_cost=140000,
            created_at=datetime.now(),
        )
        scores.append(score)

    return scores


# Utility fixtures
@pytest.fixture
def temp_directory():
    """Create temporary directory for test files"""
    with tempfile.TemporaryDirectory() as temp_dir:
        yield temp_dir


@pytest.fixture
def capture_logs():
    """Capture log output during tests"""
    import logging
    import io

    log_capture = io.StringIO()
    handler = logging.StreamHandler(log_capture)
    logger = logging.getLogger("app")
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)

    yield log_capture

    logger.removeHandler(handler)


# Performance testing fixtures
@pytest.fixture
def performance_monitor():
    """Monitor performance during tests"""
    import time
    import psutil
    import os

    process = psutil.Process(os.getpid())

    start_time = time.time()
    start_memory = process.memory_info().rss

    yield

    end_time = time.time()
    end_memory = process.memory_info().rss

    execution_time = end_time - start_time
    memory_diff = end_memory - start_memory

    # Store metrics for analysis
    if hasattr(pytest, "_performance_data"):
        pytest._performance_data.append(
            {"execution_time": execution_time, "memory_delta": memory_diff}
        )


# Custom pytest markers for test categorization
pytestmark = [
    pytest.mark.asyncio,  # All tests are async by default
]


# Test collection hooks
def pytest_collection_modifyitems(config, items):
    """Modify test collection to add markers based on file location"""
    for item in items:
        # Add markers based on test file location
        if "unit" in item.fspath.basename:
            item.add_marker(pytest.mark.unit)
        elif "integration" in item.fspath.basename:
            item.add_marker(pytest.mark.integration)
        elif (
            "scenarios" in item.fspath.basename or "edge_cases" in item.fspath.basename
        ):
            item.add_marker(pytest.mark.scenarios)

        # Add markers based on test name patterns
        if "arcgis" in item.name.lower():
            item.add_marker(pytest.mark.arcgis)
        if "email" in item.name.lower() or "notification" in item.name.lower():
            item.add_marker(pytest.mark.email)
        if "scrap" in item.name.lower():
            item.add_marker(pytest.mark.scraping)
        if "slow" in item.name.lower() or "performance" in item.name.lower():
            item.add_marker(pytest.mark.slow)
        if "network" in item.name.lower() or "timeout" in item.name.lower():
            item.add_marker(pytest.mark.network)


# Reporting hooks
def pytest_sessionstart(session):
    """Initialize test session"""
    print("Starting Brookhaven Tiny House Lot Automation System Test Suite")
    print("=" * 70)

    # Initialize performance tracking
    pytest._performance_data = []


def pytest_sessionfinish(session, exitstatus):
    """Finalize test session with summary"""
    print("\n" + "=" * 70)
    print("Test Session Summary")
    print("=" * 70)

    # Performance summary
    if hasattr(pytest, "_performance_data") and pytest._performance_data:
        avg_time = sum(d["execution_time"] for d in pytest._performance_data) / len(
            pytest._performance_data
        )
        max_memory = max(d["memory_delta"] for d in pytest._performance_data)

        print(f"Average test execution time: {avg_time:.3f} seconds")
        print(f"Maximum memory delta: {max_memory / 1024 / 1024:.1f} MB")

    # Exit status summary
    status_messages = {
        0: "All tests passed successfully",
        1: "Some tests failed",
        2: "Test execution was interrupted",
        3: "Internal error occurred",
        4: "pytest usage error",
        5: "No tests were collected",
    }

    print(f"Exit status: {status_messages.get(exitstatus, 'Unknown status')}")


# Custom test result collection
class TestResultCollector:
    """Collect test results for analysis"""

    def __init__(self):
        self.results = {"passed": [], "failed": [], "skipped": [], "errors": []}

    def add_result(self, test_name, status, details=None):
        """Add test result"""
        self.results[status].append(
            {"name": test_name, "details": details, "timestamp": time.time()}
        )

    def get_summary(self):
        """Get test results summary"""
        total = sum(len(results) for results in self.results.values())
        return {
            "total": total,
            "passed": len(self.results["passed"]),
            "failed": len(self.results["failed"]),
            "skipped": len(self.results["skipped"]),
            "errors": len(self.results["errors"]),
            "pass_rate": len(self.results["passed"]) / total if total > 0 else 0,
        }


@pytest.fixture(scope="session")
def test_result_collector():
    """Global test result collector"""
    return TestResultCollector()


# Custom assertion helpers
def assert_valid_lot_score(score_result):
    """Assert that a scoring result is valid"""
    from app.services.rules_engine import ScoringResult

    assert isinstance(score_result, ScoringResult)
    assert 0 <= score_result.total_score <= 100
    assert score_result.status in ["passed", "failed", "pending"]
    assert isinstance(score_result.va_loan_eligible, bool)
    assert isinstance(score_result.tiny_house_eligible, bool)
    assert isinstance(score_result.passed_checks, list)
    assert isinstance(score_result.failed_checks, list)
    assert isinstance(score_result.warnings, list)

    if score_result.estimated_total_cost:
        assert score_result.estimated_total_cost > 0
    if score_result.estimated_build_cost:
        assert score_result.estimated_build_cost > 0


def assert_valid_zoning_info(zoning_info):
    """Assert that zoning info is valid"""
    from app.services.arcgis_client import ZoningInfo

    assert isinstance(zoning_info, ZoningInfo)
    assert zoning_info.zoning_district is not None
    assert len(zoning_info.zoning_district) > 0

    if zoning_info.lot_area_sqft:
        assert zoning_info.lot_area_sqft > 0


def assert_valid_listing_data(listing_data):
    """Assert that listing data is valid"""
    from app.scrapers.listings_scraper import ListingData

    assert isinstance(listing_data, ListingData)
    assert listing_data.address is not None
    assert len(listing_data.address.strip()) > 0
    assert listing_data.source_url is not None
    assert listing_data.source_platform is not None

    if listing_data.price:
        assert listing_data.price > 0
    if listing_data.acres:
        assert listing_data.acres > 0


# Export helper functions for use in tests
__all__ = [
    "assert_valid_lot_score",
    "assert_valid_zoning_info",
    "assert_valid_listing_data",
    "TestResultCollector",
]
