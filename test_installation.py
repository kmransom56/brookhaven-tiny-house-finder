#!/usr/bin/env python3
"""
Quick installation and functionality test
"""
import asyncio
import sys
from pathlib import Path

# Add app to path
sys.path.insert(0, str(Path(__file__).parent / "app"))

async def test_imports():
    """Test that all modules can be imported"""
    print("Testing imports...")
    
    try:
        from app.core.config import settings
        print("✅ Configuration loaded")
        
        from app.core.database import create_db_and_tables
        print("✅ Database module imported")
        
        from app.models import Lot, LotScore, ZoningData
        print("✅ Data models imported")
        
        from app.services.arcgis_client import gis_client
        print("✅ ArcGIS client imported")
        
        from app.services.rules_engine import rules_engine
        print("✅ Rules engine imported")
        
        from app.services.email_service import notification_service
        print("✅ Email service imported")
        
        from app.scrapers.listings_scraper import scraping_service
        print("✅ Scraping service imported")
        
        from app.jobs.scheduler import job_scheduler
        print("✅ Job scheduler imported")
        
        print("\n🎉 All imports successful!")
        return True
        
    except ImportError as e:
        print(f"❌ Import error: {e}")
        return False
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False


async def test_database():
    """Test database creation"""
    print("\nTesting database...")
    
    try:
        from app.core.database import create_db_and_tables, get_db_session
        from app.models import Lot
        from sqlmodel import select
        
        # Create tables
        create_db_and_tables()
        print("✅ Database tables created")
        
        # Test database session
        session = get_db_session()
        try:
            # Try to query (should work even if empty)
            lots = session.exec(select(Lot)).all()
            print(f"✅ Database query successful ({len(lots)} lots)")
        finally:
            session.close()
        
        return True
        
    except Exception as e:
        print(f"❌ Database test failed: {e}")
        return False


async def test_configuration():
    """Test configuration loading"""
    print("\nTesting configuration...")
    
    try:
        from app.core.config import settings
        
        print(f"✅ App Name: {settings.app_name}")
        print(f"✅ Database URL: {settings.database_url}")
        print(f"✅ VA Max: ${settings.va_max_eligibility:,}")
        print(f"✅ Target House Size: {settings.target_house_size_sqft} sq ft")
        
        # Check email config
        if settings.smtp_user and settings.smtp_password:
            print("✅ Email configuration detected")
        else:
            print("⚠️  Email not configured (optional for testing)")
        
        return True
        
    except Exception as e:
        print(f"❌ Configuration test failed: {e}")
        return False


async def test_basic_functionality():
    """Test basic functionality"""
    print("\nTesting basic functionality...")
    
    try:
        from app.services.rules_engine import rules_engine
        from app.models import Lot, ZoningData
        
        # Create a test lot
        test_lot = Lot(
            address="123 Test St, Brookhaven, GA",
            price=150000,
            acres=0.25,
            source_url="test",
            source_platform="test"
        )
        
        # Create test zoning data
        test_zoning = ZoningData(
            lot_id=1,
            zoning_district="RS-60",
            lot_area_sqft=10000
        )
        
        # Test scoring
        result = await rules_engine.evaluate_lot(test_lot, test_zoning)
        print(f"✅ Lot scoring test: {result.total_score:.1f}/100")
        
        return True
        
    except Exception as e:
        print(f"❌ Functionality test failed: {e}")
        return False


async def run_tests():
    """Run all tests"""
    print("🏠 Tiny House Lot Finder - Installation Test\n")
    
    tests = [
        test_imports,
        test_configuration,
        test_database,
        test_basic_functionality,
    ]
    
    results = []
    
    for test in tests:
        try:
            result = await test()
            results.append(result)
        except Exception as e:
            print(f"❌ Test {test.__name__} crashed: {e}")
            results.append(False)
        
        print()  # Add spacing
    
    # Summary
    passed = sum(results)
    total = len(results)
    
    print("=" * 50)
    print(f"Test Results: {passed}/{total} passed")
    
    if passed == total:
        print("🎉 All tests passed! Installation looks good.")
        print("\nNext steps:")
        print("1. Copy .env.example to .env and configure your settings")
        print("2. Run 'python main.py' to start the application")
        print("3. Visit http://localhost:8000/docs to see the API")
        print("4. Use 'python cli.py test arcgis' to test ArcGIS connectivity")
        return True
    else:
        print("❌ Some tests failed. Check the errors above.")
        print("\nCommon issues:")
        print("- Missing dependencies: pip install -r requirements.txt")
        print("- Python version: Requires Python 3.8+")
        print("- File permissions: Ensure you can write to the directory")
        return False


if __name__ == "__main__":
    # Handle Windows event loop policy
    if sys.platform.startswith('win'):
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    
    success = asyncio.run(run_tests())
    sys.exit(0 if success else 1)