#!/usr/bin/env python3
"""
Command Line Interface for Tiny House Lot Finder
Provides manual testing and administrative functions
"""
import asyncio
import sys
import argparse
import json
from pathlib import Path
from datetime import datetime

# Add app directory to path
sys.path.append(str(Path(__file__).parent / "app"))

from app.core.config import settings
from app.core.database import create_db_and_tables, sync_engine
from app.services.arcgis_client import gis_client
from app.services.rules_engine import rules_engine
from app.services.email_service import notification_service
from app.scrapers.listings_scraper import scraping_service
from app.models import Lot, LotScore, ZoningData
from sqlmodel import Session, select


async def test_arcgis(address: str = None, lat: float = None, lon: float = None):
    """Test ArcGIS connectivity and zoning lookup"""
    print("Testing ArcGIS connection...")

    # Test basic connectivity
    connected = await gis_client.test_connection()
    print(f"ArcGIS Connection: {'✅ Connected' if connected else '❌ Failed'}")

    if not connected:
        return

    # Test zoning lookup
    if address:
        print(f"\nTesting zoning lookup for address: {address}")
        zoning_info = await gis_client.get_zoning_by_address(address)
    elif lat and lon:
        print(f"\nTesting zoning lookup for coordinates: {lat}, {lon}")
        zoning_info = await gis_client.get_zoning_by_coordinates(lat, lon)
    else:
        # Default Brookhaven coordinates
        lat, lon = 33.8659, -84.3370
        print(f"\nTesting zoning lookup for default coordinates: {lat}, {lon}")
        zoning_info = await gis_client.get_zoning_by_coordinates(lat, lon)

    if zoning_info:
        print("✅ Zoning Data Retrieved:")
        print(f"  District: {zoning_info.zoning_district}")
        print(f"  Overlay: {zoning_info.overlay_district or 'None'}")
        print(f"  Lot Area: {zoning_info.lot_area_sqft or 'Unknown'} sq ft")
        print(f"  Parcel ID: {zoning_info.parcel_id or 'Unknown'}")
    else:
        print("❌ No zoning data found")


async def test_scraping(max_pages: int = 1):
    """Test web scraping functionality"""
    print(f"Testing web scraping (max {max_pages} pages)...")

    search_params = {"location": "Brookhaven_GA", "max_pages": max_pages}

    listings = await scraping_service.scrape_all_platforms(search_params)

    print(f"✅ Found {len(listings)} listings")

    for i, listing in enumerate(listings[:5], 1):  # Show first 5
        print(f"\n{i}. {listing.address}")
        print(f"   Price: ${listing.price:,}" if listing.price else "   Price: Unknown")
        print(
            f"   Size: {listing.acres} acres" if listing.acres else "   Size: Unknown"
        )
        print(f"   Source: {listing.source_platform}")


async def score_lot(
    address: str = None,
    lat: float = None,
    lon: float = None,
    price: int = 150000,
    acres: float = 0.25,
):
    """Test lot scoring functionality"""
    if not address and not (lat and lon):
        print("Error: Must provide either address or coordinates")
        return

    print("Testing lot scoring...")

    # Create temporary lot object
    lot = Lot(
        address=address or f"Test Location ({lat}, {lon})",
        price=price,
        acres=acres,
        source_url="CLI Test",
        source_platform="manual",
        lat=lat,
        lon=lon,
    )

    # Get zoning data
    if address:
        zoning_info = await gis_client.get_zoning_by_address(address)
    else:
        zoning_info = await gis_client.get_zoning_by_coordinates(lat, lon)

    zoning_data = None
    if zoning_info:
        zoning_data = ZoningData(
            lot_id=0,  # Temporary
            zoning_district=zoning_info.zoning_district,
            overlay_district=zoning_info.overlay_district,
            lot_area_sqft=zoning_info.lot_area_sqft,
            parcel_id=zoning_info.parcel_id,
            raw_response=str(zoning_info.raw_data) if zoning_info.raw_data else "{}",
        )

    # Score the lot
    result = await rules_engine.evaluate_lot(lot, zoning_data)

    print(f"\n📊 Scoring Results for {lot.address}:")
    print(f"Total Score: {result.total_score:.1f}/100")
    print(f"Status: {result.status.value}")
    print(f"VA Loan Eligible: {'✅ Yes' if result.va_loan_eligible else '❌ No'}")
    print(f"Tiny House Eligible: {'✅ Yes' if result.tiny_house_eligible else '❌ No'}")

    print(f"\n✅ Passed Checks:")
    for check in result.passed_checks:
        print(f"  • {check}")

    if result.failed_checks:
        print(f"\n❌ Failed Checks:")
        for check in result.failed_checks:
            print(f"  • {check}")

    if result.warnings:
        print(f"\n⚠️  Warnings:")
        for warning in result.warnings:
            print(f"  • {warning}")

    print(f"\n💰 Cost Estimates:")
    print(f"  Land Price: ${lot.price:,}")
    print(f"  Build Cost: ${result.estimated_build_cost:,}")
    print(f"  Total Cost: ${result.estimated_total_cost:,}")


async def test_email():
    """Test email notification system"""
    print("Testing email notification...")

    if not notification_service._can_send_email():
        print("❌ Email not configured. Check SMTP settings in .env")
        return

    # Create test summary
    test_data = {
        "week_range": f"CLI Test - {datetime.now().strftime('%B %d, %Y')}",
        "total_lots": 3,
        "high_score_count": 1,
        "avg_score": 78.5,
    }

    success = await notification_service.send_weekly_summary(test_data)

    if success:
        print("✅ Test email sent successfully")
    else:
        print("❌ Failed to send test email")


async def database_status():
    """Show database status and statistics"""
    print("Database Status:")

    try:
        session = Session(sync_engine)

        # Count records
        total_lots = len(session.exec(select(Lot)).all())
        total_scores = len(session.exec(select(LotScore)).all())
        total_zoning = len(session.exec(select(ZoningData)).all())

        print(f"  Total Lots: {total_lots}")
        print(f"  Total Scores: {total_scores}")
        print(f"  Zoning Records: {total_zoning}")

        # Show recent activity
        recent_lots = session.exec(
            select(Lot).order_by(Lot.last_seen.desc()).limit(5)
        ).all()

        if recent_lots:
            print(f"\n📋 Recent Lots:")
            for lot in recent_lots:
                print(
                    f"  • {lot.address} (${lot.price:,}) - {lot.last_seen.strftime('%Y-%m-%d')}"
                )

        session.close()

    except Exception as e:
        print(f"❌ Database error: {e}")


def setup_database():
    """Initialize database tables"""
    print("Setting up database...")
    try:
        create_db_and_tables()
        print("✅ Database tables created")
    except Exception as e:
        print(f"❌ Database setup failed: {e}")


async def harvest_portal_cookies_cli(
    platform: str,
    *,
    all_platforms: bool = False,
    headed: bool = True,
    timeout_sec: int = 300,
    no_camofox: bool = False,
):
    """CLI wrapper for Playwright cookie harvesting."""
    from app.scrapers.cookie_login import (
        harvest_all_portal_cookies,
        harvest_portal_cookies,
    )
    from app.scrapers.portal_login import (
        consumer_portal_keys_for_login,
        list_login_platform_keys,
    )

    if all_platforms:
        keys = consumer_portal_keys_for_login()
        print(f"Harvesting cookies for: {', '.join(keys)}")
        results = await harvest_all_portal_cookies(
            keys,
            headed=headed,
            timeout_sec=timeout_sec,
            push_to_camofox=not no_camofox,
        )
        for result in results:
            print(
                f"  {result.platform_key}: {result.cookie_count} cookies -> "
                f"{result.cookie_path}"
            )
        return

    if platform == "list":
        print("Supported portals:")
        for key in list_login_platform_keys():
            print(f"  - {key}")
        return

    result = await harvest_portal_cookies(
        platform,
        headed=headed,
        timeout_sec=timeout_sec,
        push_to_camofox=not no_camofox,
    )
    print(f"Saved {result.cookie_count} cookies to {result.cookie_path}")
    print(f"Final URL: {result.current_url}")
    if result.imported_to_camofox:
        print("Imported cookies into Camofox session")


async def main():
    """Main CLI function"""
    parser = argparse.ArgumentParser(description="Tiny House Lot Finder CLI")

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Test commands
    test_parser = subparsers.add_parser("test", help="Run tests")
    test_subparsers = test_parser.add_subparsers(dest="test_type")

    # ArcGIS test
    arcgis_parser = test_subparsers.add_parser("arcgis", help="Test ArcGIS connection")
    arcgis_parser.add_argument("--address", help="Test address")
    arcgis_parser.add_argument("--lat", type=float, help="Latitude")
    arcgis_parser.add_argument("--lon", type=float, help="Longitude")

    # Scraping test
    scrape_parser = test_subparsers.add_parser("scraping", help="Test web scraping")
    scrape_parser.add_argument(
        "--pages", type=int, default=1, help="Max pages to scrape"
    )

    # Scoring test
    score_parser = test_subparsers.add_parser("scoring", help="Test lot scoring")
    score_parser.add_argument("--address", help="Lot address")
    score_parser.add_argument("--lat", type=float, help="Latitude")
    score_parser.add_argument("--lon", type=float, help="Longitude")
    score_parser.add_argument("--price", type=int, default=150000, help="Lot price")
    score_parser.add_argument(
        "--acres", type=float, default=0.25, help="Lot size in acres"
    )

    # Email test
    test_subparsers.add_parser("email", help="Test email notifications")

    # Database commands
    subparsers.add_parser("setup-db", help="Initialize database")
    subparsers.add_parser("db-status", help="Show database status")

    cookies_parser = subparsers.add_parser(
        "cookies", help="Harvest portal session cookies via Playwright"
    )
    cookies_sub = cookies_parser.add_subparsers(dest="cookies_command")
    login_parser = cookies_sub.add_parser(
        "login", help="Interactive browser login and cookie export"
    )
    login_parser.add_argument(
        "--platform",
        default="realtor",
        help="Portal key (realtor, zillow_brookhaven, loopnet, ...) or 'list'",
    )
    login_parser.add_argument(
        "--all",
        action="store_true",
        help="Harvest all consumer portals sequentially",
    )
    login_parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="Seconds to wait for login completion (default: 300)",
    )
    login_parser.add_argument(
        "--headless",
        action="store_true",
        help="Run headless (not recommended for CAPTCHA portals)",
    )
    login_parser.add_argument(
        "--no-camofox",
        action="store_true",
        help="Skip pushing cookies to Camofox after save",
    )

    args = parser.parse_args()

    if args.command == "test":
        if args.test_type == "arcgis":
            await test_arcgis(args.address, args.lat, args.lon)
        elif args.test_type == "scraping":
            await test_scraping(args.pages)
        elif args.test_type == "scoring":
            await score_lot(args.address, args.lat, args.lon, args.price, args.acres)
        elif args.test_type == "email":
            await test_email()
        else:
            print("Available tests: arcgis, scraping, scoring, email")

    elif args.command == "setup-db":
        setup_database()

    elif args.command == "db-status":
        await database_status()

    elif args.command == "cookies":
        if args.cookies_command == "login":
            await harvest_portal_cookies_cli(
                args.platform,
                all_platforms=args.all,
                headed=not args.headless,
                timeout_sec=args.timeout,
                no_camofox=args.no_camofox,
            )
        else:
            print("Available cookies commands: login")

    else:
        parser.print_help()


if __name__ == "__main__":
    # Handle Windows event loop policy
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    asyncio.run(main())
