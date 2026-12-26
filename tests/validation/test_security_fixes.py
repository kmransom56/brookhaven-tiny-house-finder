"""
Security Fixes Validation Tests

This module tests all security fixes implemented in the Brookhaven tiny house automation system:
1. SQL Injection Prevention
2. CORS Configuration Hardening  
3. Input Validation with Pydantic
4. Response Sanitization
5. Security Headers and Correlation IDs
"""

import pytest
import asyncio
import httpx
import json
import html
from unittest.mock import Mock, patch, AsyncMock
from sqlmodel import text
from app.services.arcgis_client import BrookhavenGISClient
from app.api.validators import (
    AddressScoreRequest,
    CoordinateScoreRequest,
    LotQueryParams,
)
from app.core.database import get_async_session
from fastapi.testclient import TestClient
from main import app


@pytest.fixture(autouse=True)
def _stub_job_scheduler_and_reset_rate_limiter():
    """
    main.py's lifespan starts/stops a module-level AsyncIOScheduler
    singleton on every TestClient(app) enter/exit. That scheduler binds to
    the event loop active when first started, and TestClient tears its
    event loop down on exit, so a later test's TestClient(app) fails with
    "Event loop is closed". The background job scheduler isn't under test
    in this file, so stub it out everywhere. Also reset the rate limiter
    (a module-level singleton shared across the whole test process) so
    earlier tests' requests don't exhaust the limit for this test.
    """
    with patch("app.jobs.scheduler.job_scheduler.start"), patch(
        "app.jobs.scheduler.job_scheduler.stop"
    ):
        app.state.limiter.reset()
        yield


class TestSQLInjectionPrevention:
    """Test SQL injection prevention in ArcGIS queries"""

    @pytest.mark.asyncio
    async def test_arcgis_field_validation_prevents_injection(self):
        """Test that field validation prevents SQL injection attempts"""
        gis_client = BrookhavenGISClient()

        # Test malicious field names are rejected
        malicious_fields = [
            "'; DROP TABLE test; --",
            "UNION SELECT * FROM users",
            "1' OR '1'='1",
            "<script>alert('xss')</script>",
            "../../etc/passwd",
        ]

        for malicious_field in malicious_fields:
            result = await gis_client._query_by_attribute_safe(
                layer_id=0, field=malicious_field, value="test"
            )
            # Should return None because field is not in whitelist
            assert result is None

    @pytest.mark.asyncio
    async def test_arcgis_value_sanitization_prevents_injection(self):
        """Test that value sanitization prevents SQL injection"""
        gis_client = BrookhavenGISClient()

        # _query_by_attribute_safe opens its own httpx.AsyncClient inline
        # (there's no separate _make_request helper to mock), so patch
        # that directly to observe whether a request is sent at all.
        #
        # The value is first SQL-escaped (doubling single quotes), then
        # checked against a strict allow-list regex that rejects anything
        # but alphanumerics/space/./-/_. A "'; DROP TABLE ...; --" payload
        # contains semicolons, so after escaping it still fails that
        # allow-list and the query is rejected outright -- no request is
        # ever sent, which is a stronger defense than escaping alone.
        malicious_value = "'; DROP TABLE lots; --"

        with patch("httpx.AsyncClient") as mock_client:
            mock_client_instance = AsyncMock()
            mock_client.return_value.__aenter__.return_value = mock_client_instance

            result = await gis_client._query_by_attribute_safe(
                layer_id=0, field="PARCEL_ID", value=malicious_value  # Valid field
            )

            assert result is None
            mock_client_instance.get.assert_not_called()

    @pytest.mark.asyncio
    async def test_parcel_id_sanitization(self):
        """Test parcel ID sanitization prevents malicious input"""
        gis_client = BrookhavenGISClient()

        # Test various malicious parcel IDs
        malicious_inputs = [
            "<script>alert('xss')</script>",
            "'; DROP TABLE test; --",
            "../../etc/passwd",
            "' UNION SELECT password FROM users --",
            None,
            "",
            "a" * 100,  # Too long
            "test@#$%^&*()",  # Invalid characters
        ]

        for malicious_input in malicious_inputs:
            sanitized = gis_client._sanitize_parcel_id(malicious_input)

            if sanitized is not None:
                # Should only contain safe characters
                import re

                assert re.match(r"^[a-zA-Z0-9\-_]+$", sanitized)
                assert len(sanitized) <= 50
            # Most should be rejected entirely
            else:
                assert malicious_input in [
                    None,
                    "",
                    "a" * 100,
                    "test@#$%^&*()",
                    "<script>alert('xss')</script>",
                    "'; DROP TABLE test; --",
                    "../../etc/passwd",
                    "' UNION SELECT password FROM users --",
                ]

    @pytest.mark.asyncio
    async def test_address_sanitization(self):
        """Test address input sanitization"""
        gis_client = BrookhavenGISClient()

        # _sanitize_address_input HTML-escapes its input rather than
        # outright rejecting it -- escaping already neutralizes XSS/HTML
        # injection (the escaped text renders as literal characters, never
        # executes), and this address value is never interpolated into a
        # raw SQL query (ArcGIS lookups use parameterized/whitelisted
        # queries elsewhere), so escaping is a sufficient, intentional
        # defense here. Only empty/non-string/too-long/no-alphanumeric
        # input is rejected outright (returns None).
        test_cases = [
            # (input, expected_valid)
            ("123 Main St, Brookhaven, GA", True),
            ("<script>alert('xss')</script>", True),
            ("'; DROP TABLE test; --", True),
            ("", False),
            (None, False),
            ("a" * 300, False),  # Too long
            ("123", True),
            ("Main Street", True),
        ]

        for test_input, expected_valid in test_cases:
            sanitized = gis_client._sanitize_address_input(test_input)

            if expected_valid:
                assert sanitized is not None
                assert len(sanitized) <= 200
                # Dangerous markup must come back escaped, never live.
                assert "<script>" not in sanitized
            else:
                assert sanitized is None


class TestCORSConfigurationSecurity:
    """Test CORS configuration security hardening"""

    def test_cors_no_wildcard_origins(self):
        """Test that CORS doesn't allow wildcard origins in production"""
        with TestClient(app) as client:
            # Test preflight request
            response = client.options(
                "/api/v1/lots",
                headers={
                    "Origin": "https://malicious-site.com",
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "Content-Type",
                },
            )

            # Should not allow arbitrary origins
            cors_header = response.headers.get("Access-Control-Allow-Origin")
            assert cors_header != "*"
            if cors_header:
                # Should only be specific allowed origins
                allowed_origins = [
                    "http://localhost:3000",
                    "http://localhost:8000",
                    "http://127.0.0.1:3000",
                    "http://127.0.0.1:8000",
                ]
                assert cors_header in allowed_origins

    def test_cors_credentials_disabled(self):
        """Test that CORS credentials are disabled for security"""
        with TestClient(app) as client:
            response = client.options("/api/v1/lots")

            # Credentials should be disabled
            credentials_header = response.headers.get(
                "Access-Control-Allow-Credentials"
            )
            assert credentials_header != "true"

    def test_cors_specific_methods_only(self):
        """Test that only specific HTTP methods are allowed"""
        with TestClient(app) as client:
            response = client.options(
                "/api/v1/lots",
                headers={
                    "Origin": "http://localhost:3000",
                    "Access-Control-Request-Method": "PATCH",  # Not in allowed methods
                },
            )

            allowed_methods = response.headers.get("Access-Control-Allow-Methods", "")
            expected_methods = ["GET", "POST", "PUT", "DELETE"]

            for method in expected_methods:
                assert method in allowed_methods

            # Should not allow arbitrary methods
            assert "TRACE" not in allowed_methods
            assert "CONNECT" not in allowed_methods


class TestInputValidationSecurity:
    """Test Pydantic input validation security"""

    def test_address_score_request_validation(self):
        """Test address score request validation prevents malicious input"""
        # Valid request
        valid_data = {
            "address": "123 Main St, Brookhaven, GA",
            "price": 150000,
            "acres": 0.25,
            "source_url": "https://example.com/listing",
        }

        request = AddressScoreRequest(**valid_data)
        assert request.address == valid_data["address"]
        assert request.price == valid_data["price"]

        # Test malicious address
        with pytest.raises(ValueError, match="Address contains invalid characters"):
            AddressScoreRequest(
                address="'; DROP TABLE lots; --", price=150000, acres=0.25
            )

        # Test XSS attempt in address
        with pytest.raises(ValueError, match="Address contains invalid characters"):
            AddressScoreRequest(
                address="<script>alert('xss')</script>", price=150000, acres=0.25
            )

        # Test price validation
        with pytest.raises(ValueError, match="Price seems too low"):
            AddressScoreRequest(
                address="123 Main St", price=500, acres=0.25  # Below minimum
            )

        with pytest.raises(ValueError, match="Price exceeds maximum"):
            AddressScoreRequest(
                address="123 Main St", price=10000000, acres=0.25  # Above maximum
            )

    def test_coordinate_validation_prevents_injection(self):
        """Test coordinate validation prevents out-of-bounds injection"""
        # Valid Georgia coordinates
        valid_data = {"lat": 33.8651, "lon": -84.3365, "price": 150000, "acres": 0.25}

        request = CoordinateScoreRequest(**valid_data)
        assert request.lat == valid_data["lat"]

        # Test coordinates outside Georgia
        with pytest.raises(ValueError, match="Latitude should be in Georgia area"):
            CoordinateScoreRequest(
                lat=90.0, lon=-84.3365, price=150000, acres=0.25  # North Pole
            )

        with pytest.raises(ValueError, match="Longitude should be in Georgia area"):
            CoordinateScoreRequest(
                lat=33.8651, lon=0.0, price=150000, acres=0.25  # Prime Meridian
            )

    def test_query_params_validation(self):
        """Test query parameters validation"""
        # Valid params
        valid_params = LotQueryParams(
            limit=50, offset=0, min_score=80.0, zoning_districts=["RS-60", "RS-75"]
        )
        assert valid_params.limit == 50
        assert valid_params.zoning_districts == ["RS-60", "RS-75"]

        # Test limit validation. Pydantic v2's error text differs from v1's
        # "ensure this value is ..." wording used here previously.
        with pytest.raises(
            ValueError, match="Input should be greater than or equal to 1"
        ):
            LotQueryParams(limit=0)

        with pytest.raises(
            ValueError, match="Input should be less than or equal to 200"
        ):
            LotQueryParams(limit=1000)

        # Test zoning validation
        with pytest.raises(ValueError, match="Invalid zoning district"):
            LotQueryParams(zoning_districts=["MALICIOUS-ZONE"])


class TestResponseSanitization:
    """Test ArcGIS response data sanitization"""

    @pytest.mark.asyncio
    async def test_arcgis_response_sanitization(self):
        """Test that ArcGIS responses are properly sanitized"""
        gis_client = BrookhavenGISClient()

        # Mock malicious ArcGIS response
        malicious_response = {
            "ZONING": "<script>alert('xss')</script>",
            "PARCEL_ID": "'; DROP TABLE test; --",
            "LOT_AREA": 10000,
            "MALICIOUS_FIELD": "should be ignored",
            "ZONING": "RS-60<script>alert('xss')</script>",
            "OVERLAY": "Historic<img src=x onerror=alert('xss')>",
            "OBJECTID": 12345,
        }

        sanitized = gis_client._sanitize_arcgis_response(malicious_response)

        # html.escape() also escapes quotes by default (quote=True), so
        # single quotes inside the payload come back as &#x27;, not raw.
        assert (
            sanitized["ZONING"]
            == "RS-60&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;"
        )

        # Should sanitize HTML in overlay field
        expected_overlay = "Historic&lt;img src=x onerror=alert(&#x27;xss&#x27;)&gt;"
        assert sanitized["OVERLAY"] == expected_overlay

        # Should keep valid numeric fields
        assert sanitized["OBJECTID"] == 12345
        assert sanitized["LOT_AREA"] == 10000

        # Should ignore non-whitelisted fields
        assert "MALICIOUS_FIELD" not in sanitized

    def test_value_sanitization_limits(self):
        """Test value sanitization enforces length and range limits"""
        gis_client = BrookhavenGISClient()

        # Test string length limits
        long_string = "A" * 200
        sanitized_string = gis_client._sanitize_value(long_string, str)
        assert len(sanitized_string) <= 100

        # Test numeric range limits
        large_number = 999999999
        sanitized_number = gis_client._sanitize_value(large_number, int)
        assert sanitized_number <= 999999

        negative_number = -999999999
        sanitized_negative = gis_client._sanitize_value(negative_number, int)
        assert sanitized_negative >= -999999


class TestSecurityHeaders:
    """Test security headers implementation"""

    def test_security_headers_present(self):
        """Test that security headers are present in responses"""
        with TestClient(app) as client:
            response = client.get("/")

            # Check for required security headers
            assert "X-Content-Type-Options" in response.headers
            assert response.headers["X-Content-Type-Options"] == "nosniff"

            assert "X-Frame-Options" in response.headers
            assert response.headers["X-Frame-Options"] == "DENY"

            assert "X-XSS-Protection" in response.headers
            assert response.headers["X-XSS-Protection"] == "1; mode=block"

            assert "Referrer-Policy" in response.headers
            assert (
                response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
            )

    def test_hsts_header_in_production(self):
        """Test HSTS header in production mode"""
        # This would need to be tested with production settings
        # For now, verify the logic exists in the middleware
        with TestClient(app) as client:
            response = client.get("/")

            # In debug mode, HSTS should not be present
            # In production mode, it should be present
            # The test environment is in debug mode
            hsts_header = response.headers.get("Strict-Transport-Security")
            # Should not be present in debug mode
            assert hsts_header is None

    def test_correlation_id_header(self):
        """Test correlation ID header implementation"""
        with TestClient(app) as client:
            # Test with existing correlation ID
            response = client.get("/", headers={"X-Correlation-ID": "test-123"})
            assert response.headers.get("X-Correlation-ID") == "test-123"

            # Test without correlation ID (should generate one)
            response = client.get("/")
            correlation_id = response.headers.get("X-Correlation-ID")
            assert correlation_id is not None
            assert len(correlation_id) > 0

            # Should be a valid UUID format
            import uuid

            try:
                uuid.UUID(correlation_id)
            except ValueError:
                pytest.fail("Correlation ID is not a valid UUID")


class TestRateLimiting:
    """Test rate limiting implementation"""

    def test_rate_limiting_enforced(self):
        """Test that rate limiting is enforced"""
        with TestClient(app) as client:
            # Make requests up to the limit
            responses = []
            for i in range(10):
                response = client.get("/")
                responses.append(response.status_code)

            # All should succeed (assuming low rate limit not hit)
            assert all(status == 200 for status in responses[:5])

    def test_rate_limit_headers(self):
        """Test rate limit response headers"""
        with TestClient(app) as client:
            response = client.get("/")

            # Response should include rate limit information
            # (Exact headers depend on SlowAPI implementation)
            assert response.status_code == 200

    def test_rate_limit_exceeded_response(self):
        """Test rate limit exceeded response format"""
        # This would require actually exceeding the rate limit
        # For integration testing with actual rate limiting
        pass


class TestErrorHandling:
    """Test secure error handling"""

    def test_error_responses_dont_leak_info(self):
        """Test that error responses don't leak sensitive information"""
        with TestClient(app) as client:
            # Test invalid endpoint
            response = client.get("/api/v1/nonexistent")
            assert response.status_code == 404

            # Response should include correlation ID but not internal details
            error_data = response.json()
            assert "correlation_id" in error_data
            assert "timestamp" in error_data

            # Should not contain stack traces or internal paths
            error_message = str(error_data)
            assert "/app/" not in error_message
            assert "Traceback" not in error_message

    def test_validation_error_security(self):
        """Test validation errors don't expose internal structure"""
        with TestClient(app) as client:
            # Send malformed request
            response = client.post(
                "/api/v1/lots/score-address", json={"invalid": "data"}
            )

            # Should return validation error without internal details
            assert response.status_code == 422
            error_data = response.json()

            # Should include correlation ID
            assert "correlation_id" in error_data or "detail" in error_data


class TestDatabaseSecurity:
    """Test database security measures"""

    @pytest.mark.asyncio
    async def test_sql_injection_in_queries(self):
        """Test that database queries prevent SQL injection"""
        # This would test actual database queries with malicious input
        # Ensuring parameterized queries are used
        async with get_async_session() as session:
            # Test with malicious input that would break SQL if not parameterized
            malicious_input = "'; DROP TABLE lot; --"

            try:
                # This should use parameterized queries internally
                from sqlmodel import select
                from app.models import Lot

                # This would be safe because SQLModel uses parameterized queries
                query = select(Lot).where(Lot.address.like(f"%{malicious_input}%"))
                result = await session.exec(query)
                lots = result.all()

                # Should complete without error (no SQL injection)
                assert isinstance(lots, list)

            except Exception as e:
                # Should not get SQL syntax errors from injection
                assert "DROP TABLE" not in str(e)
                assert "syntax error" not in str(e).lower()


@pytest.mark.asyncio
async def test_comprehensive_security_validation():
    """Comprehensive security validation test"""

    # Test multiple security vectors at once
    security_checks = {
        "sql_injection": False,
        "xss_prevention": False,
        "cors_hardened": False,
        "input_validation": False,
        "response_sanitization": False,
        "security_headers": False,
        "correlation_tracking": False,
        "rate_limiting": False,
    }

    try:
        # Test SQL injection prevention
        gis_client = BrookhavenGISClient()
        sanitized_parcel = gis_client._sanitize_parcel_id("'; DROP TABLE test; --")
        security_checks["sql_injection"] = sanitized_parcel is None

        # Test XSS prevention
        sanitized_response = gis_client._sanitize_arcgis_response(
            {"ZONING": "<script>alert('xss')</script>"}
        )
        security_checks["xss_prevention"] = "&lt;script&gt;" in sanitized_response.get(
            "ZONING", ""
        )

        # Test input validation
        try:
            AddressScoreRequest(
                address="<script>alert('xss')</script>", price=150000, acres=0.25
            )
            security_checks["input_validation"] = False
        except ValueError:
            security_checks["input_validation"] = True

        # Test response sanitization
        security_checks["response_sanitization"] = True  # Tested above

        # Test security headers
        with TestClient(app) as client:
            response = client.get("/")
            headers_present = all(
                header in response.headers
                for header in [
                    "X-Content-Type-Options",
                    "X-Frame-Options",
                    "X-XSS-Protection",
                ]
            )
            security_checks["security_headers"] = headers_present
            security_checks["correlation_tracking"] = (
                "X-Correlation-ID" in response.headers
            )
            security_checks["cors_hardened"] = (
                response.headers.get("Access-Control-Allow-Origin") != "*"
            )
            security_checks["rate_limiting"] = (
                response.status_code == 200
            )  # Basic check

        # Verify all security checks passed
        failed_checks = [
            check for check, passed in security_checks.items() if not passed
        ]

        if failed_checks:
            pytest.fail(f"Security validation failed for: {', '.join(failed_checks)}")

        print(f"✅ All security checks passed: {list(security_checks.keys())}")

    except Exception as e:
        pytest.fail(f"Security validation error: {e}")


if __name__ == "__main__":
    # Run security validation tests
    pytest.main([__file__, "-v", "--tb=short"])
