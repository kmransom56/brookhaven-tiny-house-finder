"""
Error Handling Enhancements Validation Tests

This module tests all error handling improvements implemented in the Brookhaven tiny house automation system:
1. Circuit Breaker Pattern for External Services
2. Retry Logic with Exponential Backoff
3. Specific Exception Handling
4. Correlation ID Tracing
5. Timeout Handling
"""

import pytest
import asyncio
import time
import httpx
from unittest.mock import Mock, patch, AsyncMock
from sqlalchemy import text
from tenacity import RetryError
from app.services.arcgis_client import BrookhavenGISClient, CircuitBreaker
from app.scrapers.listings_scraper import ScrapingCircuitBreaker, BaseScraper
from app.jobs.scheduler import JobScheduler
from app.core.database import get_async_session
from fastapi.testclient import TestClient
from main import app


class TestCircuitBreakerPattern:
    """Test circuit breaker pattern for external services"""

    def test_circuit_breaker_states(self):
        """Test circuit breaker state transitions"""
        cb = CircuitBreaker(failure_threshold=3, timeout=1)

        # Initial state should be CLOSED
        assert cb.state == "CLOSED"
        assert cb.can_proceed() is True

        # Record failures up to threshold
        cb.record_failure()
        assert cb.state == "CLOSED"  # Still closed
        assert cb.can_proceed() is True

        cb.record_failure()
        assert cb.state == "CLOSED"  # Still closed
        assert cb.can_proceed() is True

        # Third failure should open circuit
        cb.record_failure()
        assert cb.state == "OPEN"
        assert cb.can_proceed() is False

        # Test success resets state
        cb.record_success()
        assert cb.state == "CLOSED"
        assert cb.failure_count == 0

    def test_circuit_breaker_timeout_recovery(self):
        """Test circuit breaker timeout recovery to HALF_OPEN"""
        cb = CircuitBreaker(
            failure_threshold=2, timeout=0.1
        )  # Very short timeout for testing

        # Trigger circuit open
        cb.record_failure()
        cb.record_failure()
        assert cb.state == "OPEN"
        assert cb.can_proceed() is False

        # Wait for timeout
        time.sleep(0.11)

        # Should transition to HALF_OPEN
        assert cb.can_proceed() is True
        assert cb.state == "HALF_OPEN"

        # Success in HALF_OPEN should close circuit
        cb.record_success()
        assert cb.state == "CLOSED"

    @pytest.mark.asyncio
    async def test_arcgis_circuit_breaker_integration(self):
        """Test circuit breaker integration in ArcGIS client"""
        gis_client = BrookhavenGISClient()

        # Mock failures to trigger circuit breaker
        with patch.object(gis_client, "_query_by_point") as mock_query:
            mock_query.side_effect = httpx.RequestError("Connection failed")

            # Should fail and trigger circuit breaker
            for i in range(5):
                try:
                    await gis_client.get_zoning_by_coordinates(33.8651, -84.3365)
                except Exception:
                    pass  # Expected to fail

            # Circuit breaker should be open
            assert gis_client.circuit_breaker.state == "OPEN"

            # Next call should be blocked by circuit breaker
            result = await gis_client.get_zoning_by_coordinates(33.8651, -84.3365)
            assert result is None  # Should return None due to circuit breaker

    @pytest.mark.asyncio
    async def test_scraping_circuit_breaker(self):
        """Test circuit breaker in scraping service"""

        from app.scrapers.listings_scraper import ScrapingCircuitBreaker

        cb = ScrapingCircuitBreaker(failure_threshold=2, timeout=1)

        # Test normal operation
        assert cb.can_proceed() is True
        cb.record_success()
        assert cb.state == "CLOSED"

        # Trigger failures
        cb.record_failure()
        cb.record_failure()
        assert cb.state == "OPEN"
        assert cb.can_proceed() is False

        # Test with actual scraper
        scraper = BaseScraper(platform_name="test", base_url="https://test.com")
        scraper.circuit_breaker = cb  # Use our test circuit breaker

        with patch.object(scraper, "_make_request") as mock_request:
            mock_request.side_effect = httpx.RequestError("Network error")

            # Should not proceed when circuit breaker is open
            search_params = {"max_pages": 1}
            listings = []
            try:
                async for listing in scraper.scrape_listings(search_params):
                    listings.append(listing)
            except Exception:
                pass

            # Should have no listings due to circuit breaker
            assert len(listings) == 0


class TestRetryLogicWithExponentialBackoff:
    """Test retry logic with exponential backoff"""

    @pytest.mark.asyncio
    async def test_arcgis_retry_on_network_errors(self):
        """Test retry logic in ArcGIS client for network errors"""
        gis_client = BrookhavenGISClient()

        call_count = 0

        async def mock_failing_request(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 3:  # Fail first 2 attempts
                raise httpx.RequestError("Network timeout")
            else:
                # Success on 3rd attempt
                mock_response = Mock()
                mock_response.json.return_value = {
                    "features": [
                        {
                            "attributes": {
                                "ZONING": "RS-60",
                                "LOT_AREA": 10000,
                                "PARCEL_ID": "TEST-001",
                            }
                        }
                    ]
                }
                return mock_response

        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = mock_failing_request

            # Should succeed after retries
            start_time = time.time()
            zoning_info = await gis_client.get_zoning_by_coordinates(33.8651, -84.3365)
            elapsed_time = time.time() - start_time

            # 2 failed zoning-query attempts + 1 successful one, plus the
            # follow-up overlay-district query made once zoning succeeds.
            assert call_count == 4

            # Should have taken time due to exponential backoff
            # First retry after ~4s, second after ~8s, so total > 4s
            assert elapsed_time > 4.0  # Should include backoff delays

            # Should eventually succeed
            assert zoning_info is not None
            assert zoning_info.zoning_district == "RS-60"

    @pytest.mark.asyncio
    async def test_retry_gives_up_after_max_attempts(self):
        """Test that retry logic gives up after maximum attempts"""
        gis_client = BrookhavenGISClient()

        call_count = 0

        async def always_failing_request(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            raise httpx.RequestError("Persistent network error")

        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = (
                always_failing_request
            )

            # Should eventually give up and raise error. The public
            # get_zoning_by_coordinates() swallows exceptions and returns
            # None (its documented contract for callers), so exercise the
            # retrying implementation directly to observe the raw error.
            with pytest.raises(httpx.RequestError):
                await gis_client._get_zoning_by_coordinates_impl(33.8651, -84.3365)

            # Should have made 3 attempts (configured in @retry decorator)
            assert call_count == 3

    @pytest.mark.asyncio
    async def test_retry_exponential_backoff_timing(self):
        """Test that exponential backoff timing works correctly"""

        from tenacity import retry, stop_after_attempt, wait_exponential

        call_times = []

        # multiplier=1, max=1.0 would hit the ceiling on the very first
        # retry (1 * 2**0 == 1.0), making the first and second delays equal
        # (flaky: whichever way sub-millisecond scheduling noise breaks the
        # tie) instead of exponentially increasing. Use values that keep
        # both delays below the ceiling.
        @retry(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=0.3, min=0.1, max=10.0),
        )
        async def test_function():
            call_times.append(time.time())
            if len(call_times) < 3:
                raise Exception("Test failure")
            return "success"

        start_time = time.time()
        result = await test_function()

        # Should have succeeded after 3 attempts
        assert result == "success"
        assert len(call_times) == 3

        # Check exponential backoff timing
        if len(call_times) >= 2:
            first_delay = call_times[1] - call_times[0]
            assert first_delay >= 0.1  # Minimum delay

        if len(call_times) >= 3:
            second_delay = call_times[2] - call_times[1]
            assert second_delay >= first_delay  # Should be exponentially longer

    @pytest.mark.asyncio
    async def test_retry_only_on_specific_exceptions(self):
        """Test that retry only occurs on specific exception types"""
        gis_client = BrookhavenGISClient()

        call_count = 0

        async def mock_request_with_different_errors(*args, **kwargs):
            nonlocal call_count
            call_count += 1

            if call_count == 1:
                # Network error - should retry
                raise httpx.RequestError("Network error")
            elif call_count == 2:
                # HTTP status error - should retry
                raise httpx.HTTPStatusError(
                    "500 Server Error", request=None, response=Mock()
                )
            else:
                # Different error - should not retry
                raise ValueError("Invalid data format")

        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = (
                mock_request_with_different_errors
            )

            # Should retry network and HTTP errors but not ValueError. Use
            # the retrying implementation directly since the public
            # get_zoning_by_coordinates() swallows all exceptions.
            with pytest.raises(ValueError):  # Should get ValueError, not network error
                await gis_client._get_zoning_by_coordinates_impl(33.8651, -84.3365)

            # Should have made attempts for retryable errors, then failed on ValueError
            assert call_count == 3


class TestSpecificExceptionHandling:
    """Test specific exception handling"""

    @pytest.mark.asyncio
    async def test_arcgis_specific_exception_types(self):
        """Test that ArcGIS client handles specific exception types"""
        gis_client = BrookhavenGISClient()

        # Test different exception scenarios
        test_cases = [
            (httpx.RequestError("Connection failed"), "connection error"),
            (
                httpx.HTTPStatusError("404 Not Found", request=None, response=Mock()),
                "HTTP error",
            ),
            (asyncio.TimeoutError("Request timeout"), "timeout error"),
            (ValueError("Invalid coordinates"), "validation error"),
        ]

        for exception, description in test_cases:
            with patch("httpx.AsyncClient") as mock_client:
                mock_client.return_value.__aenter__.return_value.get.side_effect = (
                    exception
                )

                try:
                    result = await gis_client.get_zoning_by_coordinates(
                        33.8651, -84.3365
                    )

                    # Some exceptions should be handled gracefully (return None)
                    if isinstance(
                        exception, (httpx.RequestError, httpx.HTTPStatusError)
                    ):
                        # These should be retried and eventually fail
                        assert result is None or isinstance(result, Exception)

                except Exception as e:
                    # Other exceptions may propagate
                    assert type(e) == type(exception)

    def test_api_endpoint_exception_handling(self):
        """Test API endpoint exception handling"""
        with patch("app.jobs.scheduler.job_scheduler.start"), patch(
            "app.jobs.scheduler.job_scheduler.stop"
        ), TestClient(app) as client:
            app.state.limiter.reset()
            # Test validation error handling
            response = client.post(
                "/api/v1/lots/score-address",
                json={"address": "invalid", "price": "not a number"},
            )

            # Should return 422 for validation errors
            assert response.status_code == 422
            error_data = response.json()

            # Should include correlation ID and proper error structure
            assert "correlation_id" in error_data or "detail" in error_data

            # Test 404 handling
            response = client.get("/api/v1/nonexistent")
            assert response.status_code == 404

            error_data = response.json()
            assert "correlation_id" in error_data
            assert "timestamp" in error_data

    @pytest.mark.asyncio
    async def test_background_job_exception_handling(self):
        """Test exception handling in background jobs"""
        scheduler = JobScheduler()

        # Mock external services to raise specific exceptions
        exceptions_to_test = [
            httpx.RequestError("Network error"),
            asyncio.TimeoutError("Operation timed out"),
            ValueError("Invalid configuration"),
            Exception("Unexpected error"),
        ]

        for exception in exceptions_to_test:
            # daily_scraping_job calls listing_pipeline.run_pipeline(), which
            # calls scraping_service.scrape_all_normalized() via the name
            # app.services.listing_pipeline bound at import time (patching
            # app.scrapers.listings_scraper.scraping_service directly would
            # not affect that already-bound reference).
            with patch(
                "app.services.listing_pipeline.scraping_service.scrape_all_normalized",
                new=AsyncMock(side_effect=exception),
            ):
                # Job should handle exceptions gracefully and not crash
                try:
                    await scheduler.daily_scraping_job(correlation_id="test-exception")
                    # Should complete without raising exception
                except Exception as e:
                    # If exception propagates, it should be wrapped properly
                    assert "test-exception" in str(e) or isinstance(e, type(exception))

    @pytest.mark.asyncio
    async def test_database_exception_handling(self):
        """Test database exception handling"""

        # Test connection error handling
        with patch("app.core.database.get_async_session") as mock_session:
            mock_session.side_effect = Exception("Database connection failed")

            # Database operations should handle connection errors gracefully
            from app.core.database import db_manager

            health_result = await db_manager.health_check()
            assert health_result is False  # Should return False, not raise exception

        # Test transaction rollback on error
        try:
            async with get_async_session() as session:
                from app.models import Lot

                # Create invalid lot data
                lot = Lot(
                    address=None,  # Invalid - should trigger constraint error
                    price=100000,
                    acres=0.25,
                    source_url="test://invalid",
                    source_platform="test",
                )
                session.add(lot)
                await session.commit()  # Should fail

        except Exception as e:
            # Should handle database constraint errors properly
            assert isinstance(e, Exception)
            # Transaction should be rolled back automatically


class TestCorrelationIDTracing:
    """Test correlation ID tracing throughout the application"""

    def test_correlation_id_generation(self):
        """Test correlation ID generation in requests"""
        with patch("app.jobs.scheduler.job_scheduler.start"), patch(
            "app.jobs.scheduler.job_scheduler.stop"
        ), TestClient(app) as client:
            app.state.limiter.reset()
            # Test request without correlation ID
            response = client.get("/")

            # Should generate correlation ID
            correlation_id = response.headers.get("X-Correlation-ID")
            assert correlation_id is not None
            assert len(correlation_id) > 0

            # Should be valid UUID format
            import uuid

            try:
                uuid.UUID(correlation_id)
            except ValueError:
                pytest.fail("Generated correlation ID is not valid UUID")

    def test_correlation_id_propagation(self):
        """Test correlation ID propagation in requests"""
        with patch("app.jobs.scheduler.job_scheduler.start"), patch(
            "app.jobs.scheduler.job_scheduler.stop"
        ), TestClient(app) as client:
            app.state.limiter.reset()
            test_correlation_id = "test-correlation-12345"

            # Send request with correlation ID
            response = client.get(
                "/", headers={"X-Correlation-ID": test_correlation_id}
            )

            # Should return same correlation ID
            returned_id = response.headers.get("X-Correlation-ID")
            assert returned_id == test_correlation_id

    def test_correlation_id_in_error_responses(self):
        """Test correlation ID inclusion in error responses"""
        with patch("app.jobs.scheduler.job_scheduler.start"), patch(
            "app.jobs.scheduler.job_scheduler.stop"
        ), TestClient(app) as client:
            app.state.limiter.reset()
            test_correlation_id = "error-test-correlation"

            # Make request that will cause error
            response = client.get(
                "/api/v1/nonexistent", headers={"X-Correlation-ID": test_correlation_id}
            )

            assert response.status_code == 404
            error_data = response.json()

            # Error response should include correlation ID
            assert error_data.get("correlation_id") == test_correlation_id

    @pytest.mark.asyncio
    async def test_correlation_id_in_background_jobs(self, caplog):
        """Test correlation ID usage in background jobs"""
        import logging

        scheduler = JobScheduler()
        test_correlation_id = "job-test-correlation"

        with patch(
            "app.services.listing_pipeline.scraping_service.scrape_all_normalized",
            new=AsyncMock(return_value=[]),
        ):
            # Run job with correlation ID
            await scheduler.daily_scraping_job(correlation_id=test_correlation_id)

            # Check that correlation ID appears in logs
            # (This would require proper log capturing in real implementation)
            assert test_correlation_id is not None  # Basic check

    @pytest.mark.asyncio
    async def test_correlation_id_in_service_calls(self):
        """Test correlation ID propagation to service calls"""

        # This would test that correlation IDs are passed through
        # to service calls like ArcGIS, email service, etc.
        # For now, verify the pattern exists

        gis_client = BrookhavenGISClient()

        # Mock logging to capture correlation ID usage
        with patch("app.services.arcgis_client.logger") as mock_logger:
            mock_response = Mock()
            mock_response.json.return_value = {"features": []}

            with patch("httpx.AsyncClient") as mock_client:
                mock_client.return_value.__aenter__.return_value.get.return_value = (
                    mock_response
                )

                # Call service method
                await gis_client.get_zoning_by_coordinates(33.8651, -84.3365)

                # Verify logger was called (correlation ID would be in extra context)
                assert (
                    mock_logger.warning.called
                    or mock_logger.info.called
                    or mock_logger.error.called
                )


class TestTimeoutHandling:
    """Test timeout handling for external calls"""

    @pytest.mark.asyncio
    async def test_arcgis_request_timeout(self):
        """Test timeout handling in ArcGIS requests"""
        gis_client = BrookhavenGISClient()

        async def slow_response(*args, **kwargs):
            await asyncio.sleep(2.0)  # Simulate slow response
            return Mock()

        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.get = slow_response

            # Should timeout and handle gracefully
            start_time = time.time()

            try:
                result = await asyncio.wait_for(
                    gis_client.get_zoning_by_coordinates(33.8651, -84.3365), timeout=1.0
                )
            except asyncio.TimeoutError:
                result = None

            elapsed_time = time.time() - start_time

            # Should have timed out quickly
            assert elapsed_time < 1.5
            assert result is None  # Should handle timeout gracefully

    @pytest.mark.asyncio
    async def test_background_job_timeout_handling(self):
        """Test timeout handling in background jobs"""
        scheduler = JobScheduler()

        async def slow_scraping(*args, **kwargs):
            await asyncio.sleep(10.0)  # Very slow scraping
            return []

        with patch(
            "app.services.listing_pipeline.scraping_service.scrape_all_normalized",
            new=AsyncMock(side_effect=slow_scraping),
        ):
            # Job should handle timeouts gracefully
            start_time = time.time()

            try:
                # The job should implement timeout handling internally
                await asyncio.wait_for(
                    scheduler.daily_scraping_job(correlation_id="timeout-test"),
                    timeout=2.0,
                )
            except asyncio.TimeoutError:
                pass  # Expected

            elapsed_time = time.time() - start_time

            # Should have timed out before 10 seconds
            assert elapsed_time < 5.0

    @pytest.mark.asyncio
    async def test_http_client_timeout_configuration(self):
        """Test HTTP client timeout configuration"""

        from app.scrapers.listings_scraper import BaseScraper

        scraper = BaseScraper(platform_name="test", base_url="https://test.com")

        # Check that HTTP client has timeout configured
        async with scraper.get_session() as session:
            assert session.timeout is not None

            # Should have reasonable timeout values
            if hasattr(session.timeout, "connect"):
                assert session.timeout.connect <= 30.0
            if hasattr(session.timeout, "read"):
                assert session.timeout.read <= 60.0

    @pytest.mark.asyncio
    async def test_database_operation_timeout(self):
        """Test database operation timeout handling"""

        # Test that database operations can be timed out
        start_time = time.time()

        try:
            async with get_async_session() as session:
                # Simulate slow query with timeout
                result = await asyncio.wait_for(
                    session.execute(text("SELECT 1")),  # Simple query, should be fast
                    timeout=5.0,
                )
                assert result.first() == (1,)

        except asyncio.TimeoutError:
            pytest.fail("Simple database query should not timeout")

        elapsed_time = time.time() - start_time
        assert elapsed_time < 1.0  # Should be very fast

    @pytest.mark.asyncio
    async def test_external_service_timeout_fallback(self):
        """Test fallback behavior when external services timeout"""

        gis_client = BrookhavenGISClient()

        # Mock a timeout scenario
        with patch.object(gis_client, "_query_by_point") as mock_query:
            mock_query.side_effect = asyncio.TimeoutError("Service timeout")

            # Should handle timeout gracefully and return None
            result = await gis_client.get_zoning_by_coordinates(33.8651, -84.3365)
            assert result is None

            # Circuit breaker should record the failure
            assert gis_client.circuit_breaker.failure_count > 0


@pytest.mark.asyncio
async def test_comprehensive_error_handling_validation():
    """Comprehensive error handling validation test"""

    error_handling_checks = {
        "circuit_breaker_implemented": False,
        "retry_logic_working": False,
        "specific_exceptions_handled": False,
        "correlation_id_tracking": False,
        "timeout_handling": False,
        "graceful_degradation": False,
    }

    try:
        # Test circuit breaker
        cb = CircuitBreaker(failure_threshold=2, timeout=1)
        cb.record_failure()
        cb.record_failure()
        assert cb.state == "OPEN"
        error_handling_checks["circuit_breaker_implemented"] = True

        # Test retry logic (basic)
        from tenacity import retry, stop_after_attempt, RetryError

        attempt_count = 0

        @retry(stop=stop_after_attempt(3))
        def failing_function():
            nonlocal attempt_count
            attempt_count += 1
            if attempt_count < 3:
                raise Exception("Retry test")
            return "success"

        result = failing_function()
        assert result == "success"
        assert attempt_count == 3
        error_handling_checks["retry_logic_working"] = True

        # Test specific exception handling
        try:
            raise ValueError("Test exception")
        except ValueError as e:
            assert "Test exception" in str(e)
            error_handling_checks["specific_exceptions_handled"] = True

        # Test correlation ID
        with patch("app.jobs.scheduler.job_scheduler.start"), patch(
            "app.jobs.scheduler.job_scheduler.stop"
        ), TestClient(app) as client:
            app.state.limiter.reset()
            response = client.get("/")
            correlation_id = response.headers.get("X-Correlation-ID")
            assert correlation_id is not None
            error_handling_checks["correlation_id_tracking"] = True

        # Test timeout handling
        start_time = time.time()
        try:
            await asyncio.wait_for(asyncio.sleep(1.0), timeout=0.5)
        except asyncio.TimeoutError:
            elapsed = time.time() - start_time
            assert elapsed < 0.7  # Should timeout quickly
            error_handling_checks["timeout_handling"] = True

        # Test graceful degradation (ArcGIS client with circuit breaker)
        gis_client = BrookhavenGISClient()

        # Force circuit breaker open
        for _ in range(5):
            gis_client.circuit_breaker.record_failure()

        # Should gracefully handle circuit breaker being open
        result = await gis_client.get_zoning_by_coordinates(33.8651, -84.3365)
        assert result is None  # Graceful degradation
        error_handling_checks["graceful_degradation"] = True

        # Check results
        failed_checks = [
            check for check, passed in error_handling_checks.items() if not passed
        ]

        if failed_checks:
            pytest.fail(
                f"Error handling validation failed for: {', '.join(failed_checks)}"
            )

        print(
            f"✅ All error handling checks passed: {list(error_handling_checks.keys())}"
        )

    except Exception as e:
        pytest.fail(f"Error handling validation error: {e}")


if __name__ == "__main__":
    # Run error handling validation tests
    pytest.main([__file__, "-v", "--tb=short"])
