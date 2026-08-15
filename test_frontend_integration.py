#!/usr/bin/env python3
"""
Frontend Integration Test Script
Tests the complete frontend-backend integration
"""
import asyncio
import aiohttp
import sys
import os
from pathlib import Path

# Add the app directory to the path
sys.path.insert(0, str(Path(__file__).parent))

BASE_URL = "http://localhost:8000"


async def test_endpoint(session, endpoint, method="GET", data=None):
    """Test a single endpoint"""
    try:
        url = f"{BASE_URL}{endpoint}"
        if method == "GET":
            async with session.get(url) as response:
                return response.status, await response.text()
        elif method == "POST":
            async with session.post(url, json=data) as response:
                return response.status, await response.text()
    except Exception as e:
        return None, str(e)


async def run_integration_tests():
    """Run comprehensive integration tests"""
    print("🧪 Brookhaven Bungalow Court - Frontend Integration Tests")
    print("=" * 60)

    async with aiohttp.ClientSession() as session:
        tests = [
            # Frontend Tests
            ("Frontend HTML", "/", "GET"),
            ("Static CSS", "/static/css/style.css", "GET"),
            ("Static JS", "/static/js/app.js", "GET"),
            ("Favicon", "/static/images/favicon.svg", "GET"),
            # API Tests
            ("Health Check", "/api/v1/health", "GET"),
            ("Dashboard Summary", "/api/v1/report/summary", "GET"),
            ("Lots List", "/api/v1/lots", "GET"),
            ("Lenders Simple", "/api/v1/bungalow/lenders_simple", "GET"),
            # Form Endpoints
            (
                "Lot Analysis",
                "/api/v1/lots/score-address",
                "POST",
                {
                    "address": "123 Test St, Brookhaven, GA",
                    "price": 150000,
                    "acres": 0.75,
                },
            ),
        ]

        passed = 0
        failed = 0

        for test_name, endpoint, method, *data in tests:
            print(f"Testing {test_name}...")

            request_data = data[0] if data else None
            status, response = await test_endpoint(
                session, endpoint, method, request_data
            )

            if status is None:
                print(f"  ❌ Connection failed: {response}")
                failed += 1
            elif 200 <= status < 300:
                print(f"  ✅ Passed (HTTP {status})")
                passed += 1
            else:
                print(f"  ❌ Failed (HTTP {status})")
                failed += 1

        print("\n" + "=" * 60)
        print(f"Test Results: {passed} passed, {failed} failed")

        if failed == 0:
            print("🎉 All integration tests passed!")
            return True
        else:
            print("⚠️  Some tests failed. Check server logs for details.")
            return False


async def test_bungalow_analysis():
    """Test the bungalow court analysis specifically"""
    print("\n🏠 Testing Bungalow Court Analysis...")

    async with aiohttp.ClientSession() as session:
        # Test the simplified bungalow analysis endpoint
        params = {
            "address": "123 Bungalow Lane, Brookhaven, GA",
            "purchase_price": 400000,
            "lot_acres": 1.5,
            "unit_count": 4,
            "expected_monthly_rent": 1200,
            "down_payment_percent": 10,
            "interest_rate": 6.5,
            "loan_term_years": 30,
            "construction_cost": 200000,
            "other_costs": 50000,
            "owner_occupied": True,
        }

        try:
            url = f"{BASE_URL}/api/v1/bungalow/analyze_lot_simple"
            async with session.post(url, params=params) as response:
                status = response.status
                data = await response.json()

                if status == 200:
                    print("  ✅ Bungalow analysis successful!")
                    print(
                        f"  📊 Total Investment: ${data['analysis_summary']['total_investment']:,.0f}"
                    )
                    print(
                        f"  💰 Monthly Cash Flow: ${data['analysis_summary']['monthly_cash_flow']:.0f}"
                    )
                    print(f"  📈 DSCR: {data['analysis_summary']['dscr']:.2f}")
                    print(
                        f"  🏦 VA Eligible: {data['analysis_summary']['va_eligible']}"
                    )
                    return True
                else:
                    print(f"  ❌ Bungalow analysis failed (HTTP {status})")
                    return False

        except Exception as e:
            print(f"  ❌ Bungalow analysis error: {e}")
            return False


def check_file_structure():
    """Check if all required files exist"""
    print("📁 Checking file structure...")

    required_files = [
        "static/index.html",
        "static/css/style.css",
        "static/js/app.js",
        "static/images/favicon.svg",
        "main.py",
        "app/api/endpoints.py",
        "app/api/bungalow_endpoints.py",
    ]

    missing_files = []
    for file_path in required_files:
        if not os.path.exists(file_path):
            missing_files.append(file_path)

    if missing_files:
        print("  ❌ Missing files:")
        for file_path in missing_files:
            print(f"    - {file_path}")
        return False
    else:
        print("  ✅ All required files present")
        return True


async def main():
    """Main test function"""
    print("Starting Frontend Integration Tests...")
    print("Make sure the server is running on http://localhost:8000\n")

    # Check file structure first
    if not check_file_structure():
        print("❌ File structure check failed!")
        return False

    # Run integration tests
    integration_success = await run_integration_tests()

    # Test bungalow analysis
    bungalow_success = await test_bungalow_analysis()

    print("\n" + "=" * 60)
    if integration_success and bungalow_success:
        print("🎉 ALL TESTS PASSED - Frontend integration is working!")
        print("\n✨ You can now access the complete application at:")
        print("   🌐 Frontend: http://localhost:8000")
        print("   📚 API Docs: http://localhost:8000/docs")
        print("   ❤️  Health: http://localhost:8000/status")
        return True
    else:
        print("❌ Some tests failed. Please check the server logs.")
        return False


if __name__ == "__main__":
    asyncio.run(main())
