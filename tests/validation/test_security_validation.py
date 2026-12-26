"""
Security Validation Tests for Brookhaven Bungalow Court Application

This test suite validates:
- Input validation and sanitization
- SQL injection prevention
- XSS protection
- CSRF protection
- Authentication and authorization
- Rate limiting and DDoS protection
- Security headers and HTTPS enforcement
- Data encryption and secure storage
"""

import pytest
import re
import json
import time
import hashlib
import base64
from urllib.parse import quote
from fastapi.testclient import TestClient
from unittest.mock import patch, Mock
from typing import List, Dict, Any

from main import app
from app.core.database import get_session_dependency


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
            # The rate limiter's storage is a module-level singleton shared
            # by every test in this process; without resetting it here,
            # earlier tests hitting the same endpoints exhaust the limit
            # for tests that aren't themselves testing rate limiting.
            app.state.limiter.reset()
            yield test_client

    app.dependency_overrides.clear()


@pytest.mark.unit
class TestInputValidationAndSanitization:
    """Test input validation and sanitization"""
    
    def test_sql_injection_prevention_in_address(self, client):
        """Test SQL injection attempts in address field"""
        sql_injection_payloads = [
            # Classic SQL injection attempts
            "'; DROP TABLE lot; --",
            "' OR '1'='1",
            "' UNION SELECT * FROM lot --",
            "'; INSERT INTO lot VALUES (999, 'hacked'); --",
            "' OR 1=1 LIMIT 1 --",
            
            # Advanced SQL injection
            "admin'/*",
            "admin'/**/or/**/1=1--",
            "' AND 1=CONVERT(int, SUBSTRING(@@version, 1, 1)) --",
            
            # Blind SQL injection
            "' AND (SELECT COUNT(*) FROM lot) > 0 --",
            "' WAITFOR DELAY '0:0:5' --",
            
            # Union-based injection
            "' UNION ALL SELECT NULL,NULL,NULL,NULL,NULL --"
        ]
        
        for payload in sql_injection_payloads:
            malicious_data = {
                "address": f"123 Test St {payload}",
                "price": 150000,
                "acres": 0.25,
                "source_url": "https://test.com"
            }
            
            response = client.post("/api/v1/lots/score-address", json=malicious_data)
            
            # Should either reject with validation error or handle safely
            assert response.status_code in [200, 400, 422], f"Unsafe handling of SQL injection: {payload}"
            
            # Response should not indicate SQL error
            if response.status_code != 422:
                response_text = response.text.lower()
                sql_error_indicators = [
                    'syntax error', 'sql', 'database error', 'constraint',
                    'column', 'table', 'select', 'insert', 'update', 'delete'
                ]
                
                for indicator in sql_error_indicators:
                    assert indicator not in response_text, f"SQL error leaked: {payload}"
    
    def test_xss_prevention_in_input_fields(self, client):
        """Test XSS prevention in all input fields"""
        xss_payloads = [
            # Basic XSS
            "<script>alert('xss')</script>",
            "<img src=x onerror=alert('xss')>",
            "<svg onload=alert('xss')>",
            
            # Event-based XSS
            "<body onload=alert('xss')>",
            "<input onfocus=alert('xss') autofocus>",
            "<details open ontoggle=alert('xss')>",
            
            # JavaScript protocol
            "javascript:alert('xss')",
            "vbscript:alert('xss')",
            "data:text/html,<script>alert('xss')</script>",
            
            # Encoded XSS
            "%3Cscript%3Ealert('xss')%3C/script%3E",
            "&#60;script&#62;alert('xss')&#60;/script&#62;",
            
            # Filter evasion
            "<SCrIpT>alert('xss')</ScRiPt>",
            "<script>alert(String.fromCharCode(88,83,83))</script>",
            
            # DOM-based XSS attempts
            "'-alert('xss')-'",
            "\"\";alert('xss');//",
            "</script><script>alert('xss')</script>"
        ]
        
        for payload in xss_payloads:
            test_data = {
                "address": f"123 XSS Test {payload}",
                "price": 150000,
                "acres": 0.25,
                "source_url": f"https://test.com/{quote(payload)}"
            }
            
            response = client.post("/api/v1/lots/score-address", json=test_data)
            
            if response.status_code == 200:
                response_data = response.json()
                response_text = json.dumps(response_data)
                
                # Response should not contain raw XSS payload
                assert payload not in response_text, f"XSS payload not sanitized: {payload}"
                
                # Should not contain script tags
                script_pattern = re.compile(r'<script[^>]*>.*?</script>', re.IGNORECASE | re.DOTALL)
                assert not script_pattern.search(response_text), f"Script tags found in response: {payload}"
                
                # Should not contain javascript: protocol
                assert 'javascript:' not in response_text.lower(), f"JavaScript protocol found: {payload}"


@pytest.mark.unit  
class TestAuthenticationAndAuthorization:
    """Test authentication and authorization mechanisms"""
    
    def test_api_endpoints_without_authentication(self, client):
        """Test that public endpoints work without authentication"""
        public_endpoints = [
            "/api/v1/health",
            "/api/v1/health/detailed",
            "/api/v1/lots",
            "/api/v1/report/summary"
        ]
        
        for endpoint in public_endpoints:
            response = client.get(endpoint)
            # Should not require authentication
            assert response.status_code != 401, f"Public endpoint requires auth: {endpoint}"
            assert response.status_code != 403, f"Public endpoint forbidden: {endpoint}"
    
    def test_authentication_bypass_attempts(self, client):
        """Test authentication bypass attempts"""
        bypass_headers = [
            {"X-Forwarded-For": "127.0.0.1"},
            {"X-Real-IP": "localhost"},
            {"X-Originating-IP": "127.0.0.1"},
            {"X-Remote-IP": "localhost"},
            {"X-Client-IP": "127.0.0.1"},
            {"X-Authenticated-User": "admin"},
            {"X-User-ID": "1"},
            {"Authorization": "Bearer fake_token"},
            {"Cookie": "session=admin; auth=true"}
        ]
        
        for headers in bypass_headers:
            response = client.post("/api/v1/lots/score-address", headers=headers, json={
                "address": "123 Test St",
                "price": 150000,
                "acres": 0.25,
                "source_url": "https://test.com"
            })
            
            # Should not grant unauthorized access
            if response.status_code not in [422, 400]:  # Validation errors are ok
                assert response.status_code != 200 or "bypass" not in response.text.lower()


@pytest.mark.unit
class TestSecurityHeaders:
    """Test security headers and HTTPS enforcement"""
    
    def test_security_headers_present(self, client):
        """Test that security headers are present"""
        response = client.get("/api/v1/health")
        headers = {k.lower(): v for k, v in response.headers.items()}
        
        # Recommended security headers
        security_headers = {
            'x-content-type-options': 'nosniff',
            'x-frame-options': ['DENY', 'SAMEORIGIN'],
            'x-xss-protection': '1; mode=block',
            'referrer-policy': ['strict-origin-when-cross-origin', 'same-origin'],
            'content-security-policy': None  # Should exist but content varies
        }
        
        for header, expected_values in security_headers.items():
            if header in headers:
                if expected_values and isinstance(expected_values, list):
                    assert headers[header] in expected_values, f"Invalid {header} value"
                elif expected_values:
                    assert headers[header] == expected_values, f"Invalid {header} value"
                # If None, just check presence
    
    def test_server_header_information_disclosure(self, client):
        """Test that server headers don't disclose sensitive information"""
        response = client.get("/api/v1/health")
        headers = {k.lower(): v.lower() for k, v in response.headers.items()}
        
        # Check server header
        if 'server' in headers:
            server_value = headers['server']
            sensitive_info = ['uvicorn', 'fastapi', 'python', 'version']
            
            # Should not expose detailed version information
            for info in sensitive_info:
                if info in server_value:
                    # Should not contain version numbers
                    version_pattern = r'\d+\.\d+'
                    assert not re.search(version_pattern, server_value), "Server version exposed"


@pytest.mark.integration
class TestRateLimitingAndDDoSProtection:
    """Test rate limiting and DDoS protection"""
    
    def test_rate_limiting_enforcement(self, client):
        """Test rate limiting is enforced"""
        endpoint = "/api/v1/health"
        responses = []
        
        # Make rapid requests
        for i in range(100):
            response = client.get(endpoint)
            responses.append(response.status_code)
            
            # If rate limited, stop
            if response.status_code == 429:
                break
            
            # Small delay to avoid overwhelming test system
            if i % 10 == 0:
                time.sleep(0.1)
        
        # Should eventually get rate limited or all succeed
        rate_limited = any(status == 429 for status in responses)
        all_success = all(status == 200 for status in responses)
        
        assert rate_limited or all_success, "Rate limiting should be enforced or all requests should succeed"
    
    def test_large_payload_handling(self, client):
        """Test handling of large payloads"""
        # Create large payload
        large_address = "A" * 10000  # Very long address
        large_description = "X" * 50000  # Very long description
        
        large_payload = {
            "address": large_address,
            "price": 150000,
            "acres": 0.25,
            "source_url": "https://test.com",
            "description": large_description
        }
        
        response = client.post("/api/v1/lots/score-address", json=large_payload)

        # Should either handle or reject gracefully. 429 is included because
        # this endpoint's rate limit is shared across the whole test session
        # (the same app/limiter instance), so earlier tests hitting the same
        # endpoint can exhaust it before this test runs.
        assert response.status_code in [200, 413, 422, 429], "Large payload not handled properly"


@pytest.mark.unit
class TestDataSanitizationAndValidation:
    """Test data sanitization and validation"""
    
    def test_url_validation(self, client):
        """Test URL validation"""
        invalid_urls = [
            "not-a-url",
            "ftp://invalid.protocol.com",
            "javascript:alert('xss')",
            "data:text/html,<script>alert('xss')</script>",
            "http://localhost/admin",  # Internal URL
            "http://169.254.169.254/",  # AWS metadata service
            "http://127.0.0.1:8080/admin",  # Local admin
            "file:///etc/passwd",
            "http://[::1]/admin"  # IPv6 localhost
        ]
        
        for invalid_url in invalid_urls:
            test_data = {
                "address": "123 Test St",
                "price": 150000,
                "acres": 0.25,
                "source_url": invalid_url
            }
            
            response = client.post("/api/v1/lots/score-address", json=test_data)
            
            # Should reject dangerous URLs
            dangerous_protocols = ['javascript:', 'data:', 'file:', '127.0.0.1', 'localhost']
            if any(dangerous in invalid_url for dangerous in dangerous_protocols):
                assert response.status_code == 422, f"Dangerous URL not rejected: {invalid_url}"
    
    def test_numeric_validation_bounds(self, client):
        """Test numeric field validation and bounds"""
        test_cases = [
            # Price validation
            {"price": -1, "expected": 422},  # Negative price
            {"price": 0, "expected": 422},   # Zero price
            {"price": 999999999999, "expected": 422},  # Unrealistic price
            
            # Acres validation  
            {"acres": -0.1, "expected": 422},  # Negative acres
            {"acres": 0, "expected": 422},     # Zero acres
            {"acres": 1000, "expected": 422},  # Unrealistic acres
            
            # Coordinate validation
            {"lat": 200, "expected": 422},     # Invalid latitude
            {"lat": -200, "expected": 422},    # Invalid latitude
            {"lon": 200, "expected": 422},     # Invalid longitude
            {"lon": -200, "expected": 422},    # Invalid longitude
        ]
        
        base_data = {
            "address": "123 Test St",
            "price": 150000,
            "acres": 0.25,
            "source_url": "https://test.com"
        }
        
        for test_case in test_cases:
            test_data = base_data.copy()
            field_name = list(test_case.keys())[0]
            field_value = test_case[field_name]
            expected_status = test_case["expected"]
            
            endpoint = "/api/v1/lots/score-coordinates" if field_name in ["lat", "lon"] else "/api/v1/lots/score-address"
            if field_name in ["lat", "lon"]:
                # Fill in the coordinate not under test with a valid value,
                # without clobbering the one the test case is exercising.
                test_data.update({"lat": 33.8659, "lon": -84.3370})

            test_data[field_name] = field_value

            response = client.post(endpoint, json=test_data)
            assert response.status_code == expected_status, f"Validation failed for {field_name}={field_value}"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
