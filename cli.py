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


async def test_scraping(
    max_pages: int = 1,
    platforms: list[str] | None = None,
    land_only: bool = True,
):
    """Test web scraping functionality"""
    label = ", ".join(platforms) if platforms else "all platforms"
    type_label = "land only" if land_only else "all property types"
    print(f"Testing web scraping ({label}, {type_label}, max {max_pages} pages)...")

    search_params = {"location": "Brookhaven_GA", "max_pages": max_pages}
    if platforms:
        search_params["platforms"] = platforms
    if land_only:
        search_params["land_only"] = True

    listings = await scraping_service.scrape_all_platforms(search_params)

    print(f"✅ Found {len(listings)} listings")

    for i, listing in enumerate(listings[:10], 1):
        print(f"\n{i}. {listing.address}")
        print(f"   Price: ${listing.price:,}" if listing.price else "   Price: Unknown")
        print(
            f"   Size: {listing.acres} acres" if listing.acres else "   Size: Unknown"
        )
        print(f"   Source: {listing.source_platform}")


async def test_rentcast(wide_search: bool = False, show: int = 20, usage_only: bool = False):
    """Live RentCast pull — uses exactly one API call (two if --wide)."""
    from app.scrapers.rentcast_client import rentcast_usage_tracker

    if usage_only:
        status = rentcast_usage_tracker.status()
        print(f"RentCast usage for {status['month']}:")
        print(f"   {status['count']} / {status['cap']} calls used "
              f"({status['remaining']} remaining before the guard blocks calls)")
        print(f"   Usage file: {rentcast_usage_tracker.path}")
        return

    if not (settings.rentcast_api_key or "").strip():
        print("❌ RENTCAST_API_KEY is not set in .env")
        return

    status = rentcast_usage_tracker.status()
    if status["remaining"] <= 0:
        print(
            f"❌ RentCast monthly cap already reached ({status['count']}/{status['cap']} "
            f"for {status['month']}). Skipping to avoid overage billing — raise "
            "RENTCAST_MONTHLY_CAP in .env if you're sure your plan can absorb more calls."
        )
        return

    print("Pulling live RentCast land listings (1 API call)...")
    search_params = {"platforms": ["rentcast"], "max_pages": 1, "land_only": True}
    if wide_search:
        search_params["rentcast_wide_search"] = True
        print("Wide radius search enabled (still 1 API call)")

    records = await scraping_service.scrape_all_normalized(search_params)
    print(f"✅ RentCast returned {len(records)} listings")

    for i, record in enumerate(records[:show], 1):
        acres = (
            f"{record.lot_acres:.3f} ac"
            if record.lot_acres is not None
            else "unknown size"
        )
        price = f"${record.price:,}" if record.price else "no price"
        print(f"\n{i}. {record.address_raw}")
        print(f"   Price: {price} | Size: {acres} | Type: {record.property_type}")
        print(f"   Parcel/MLS: {record.parcel_id or 'n/a'}")
        print(f"   Link: {record.listing_url}")

    if len(records) > show:
        print(f"\n... and {len(records) - show} more (use --show to see more)")

    status = rentcast_usage_tracker.status()
    print(f"\nRentCast usage: {status['count']}/{status['cap']} calls used "
          f"for {status['month']} ({status['remaining']} remaining)")


async def test_gsccca(address: str, exact: bool = False, capture_session: bool = False):
    """Live GSCCCA Premium PT-61 address search (requires subscription in .env)."""
    from app.scrapers.gsccca_client import (
        GSCCCAClientError,
        SESSION_MISSING_MESSAGE,
        capture_gsccca_session_via_browser,
        get_gsccca_client,
        resolve_cookie_file,
    )

    client = get_gsccca_client()
    if capture_session:
        print(
            "Opening browser for a single manual login. "
            "If your account is locked, wait 30–60 min before trying."
        )
        try:
            path = await capture_gsccca_session_via_browser()
            print(f"✅ Saved GSCCCA session cookies to {path}")
        except Exception as exc:
            print(f"❌ Session capture failed: {exc}")
        return

    if not client.configured:
        print("❌ No GSCCCA session cookies yet.")
        print(SESSION_MISSING_MESSAGE)
        return

    print(f"Searching GSCCCA PT-61 transfers for: {address}")
    print(f"Using saved session: {resolve_cookie_file()}")
    status = await client.test_connection()
    if not status.get("ok"):
        err = status.get("error", "")
        print(f"❌ GSCCCA connection failed: {err}")
        if "locked" in err.lower() or "too many" in err.lower():
            print("Wait for lockout to clear before trying again.")
        return

    try:
        result = await client.search_pt61_by_address(address, exact=exact)
    except GSCCCAClientError as exc:
        print(f"❌ {exc}")
        return
    if result.access_denied:
        print("❌ Account lacks Premium PT-61 address search access")
        return
    if result.error and not result.transfers:
        print(f"❌ Search error: {result.error}")
        return

    print(f"✅ Found {result.result_count} PT-61 transfer(s)")
    for i, transfer in enumerate(result.transfers[:10], 1):
        price = (
            f"${transfer.consideration:,}"
            if transfer.consideration is not None
            else "n/a"
        )
        print(f"\n{i}. {transfer.property_address or '—'}")
        print(f"   Sale date: {transfer.sale_date or 'n/a'} | Consideration: {price}")
        print(f"   Seller: {transfer.seller or 'n/a'}")
        print(f"   Buyer: {transfer.buyer or 'n/a'}")
        if transfer.document_number:
            print(f"   Document: {transfer.document_number}")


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
    scrape_parser.add_argument(
        "--platform",
        action="append",
        dest="platforms",
        help="Limit to platform key(s), e.g. rentcast (repeatable)",
    )
    scrape_parser.add_argument(
        "--land-only",
        action="store_true",
        help="RentCast: request Land listings only (1 API call)",
    )

    rentcast_parser = test_subparsers.add_parser(
        "rentcast",
        help="Live RentCast pull (1 API call, real listings)",
    )
    rentcast_parser.add_argument(
        "--wide",
        action="store_true",
        help="8-mile radius around Brookhaven instead of city filter",
    )
    rentcast_parser.add_argument(
        "--show",
        type=int,
        default=20,
        help="Max listings to print (default 20)",
    )
    rentcast_parser.add_argument(
        "--usage",
        action="store_true",
        help="Just print this month's call count vs. the cap — no API call made",
    )

    gsccca_parser = test_subparsers.add_parser(
        "gsccca",
        help="GSCCCA Premium PT-61 address search (subscription required)",
    )
    gsccca_parser.add_argument(
        "--address",
        help='Property address, e.g. "1206 Windsor Pkwy NE, Brookhaven, GA"',
    )
    gsccca_parser.add_argument(
        "--exact",
        action="store_true",
        help="Exact address match instead of stem search",
    )
    gsccca_parser.add_argument(
        "--capture-session",
        action="store_true",
        help="Open browser to complete login/reCAPTCHA and save cookies",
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

    args = parser.parse_args()

    if args.command == "test":
        if args.test_type == "arcgis":
            await test_arcgis(args.address, args.lat, args.lon)
        elif args.test_type == "scraping":
            await test_scraping(args.pages, args.platforms, args.land_only)
        elif args.test_type == "rentcast":
            await test_rentcast(args.wide, args.show, args.usage)
        elif args.test_type == "gsccca":
            if args.capture_session:
                await test_gsccca("", args.exact, True)
            elif not args.address:
                print("❌ Provide --address or use --capture-session")
            else:
                await test_gsccca(args.address, args.exact, False)
        elif args.test_type == "scoring":
            await score_lot(args.address, args.lat, args.lon, args.price, args.acres)
        elif args.test_type == "email":
            await test_email()
        else:
            print("Available tests: arcgis, scraping, rentcast, gsccca, scoring, email")

    elif args.command == "setup-db":
        setup_database()

    elif args.command == "db-status":
        await database_status()

    else:
        parser.print_help()


if __name__ == "__main__":
    # Handle Windows event loop policy
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    asyncio.run(main())
