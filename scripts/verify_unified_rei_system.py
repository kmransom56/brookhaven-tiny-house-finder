"""
verify_unified_rei_system.py
Manual verification script for the Unified REI Platform -- NOT part of the
pytest/CI suite. It asserts against hardcoded local paths under
/media/keith/NVMe/... and a manually-generated unified database and deal
memorandum PDF, none of which exist on a fresh checkout or in CI. Run it
locally with `pytest scripts/verify_unified_rei_system.py` (or directly)
after generating those artifacts on this machine.
"""

import os
import sqlite3
import pytest
from pathlib import Path

UNIFIED_DB = "/media/keith/NVMe/brookhaven-tiny-house-finder/brookhaven_unified.db"


def test_unified_database_exists_and_populated():
    """Verifies that brookhaven_unified.db exists and contains all 455+ migrated parcels."""
    assert os.path.exists(UNIFIED_DB), "Unified database does not exist!"
    
    conn = sqlite3.connect(UNIFIED_DB)
    cursor = conn.cursor()
    
    cursor.execute("SELECT count(*) FROM lots;")
    lot_count = cursor.fetchone()[0]
    assert lot_count >= 450, f"Expected >= 450 lots, found {lot_count}"
    
    cursor.execute("SELECT count(*) FROM bungalow_analyses;")
    analysis_count = cursor.fetchone()[0]
    assert analysis_count >= 450, f"Expected >= 450 analyses, found {analysis_count}"
    
    cursor.execute("SELECT count(*) FROM lender_matches;")
    lender_count = cursor.fetchone()[0]
    assert lender_count >= 450, f"Expected >= 450 lender matches, found {lender_count}"
    
    conn.close()


def test_dual_revenue_calculation():
    """Verifies dual-revenue microgrid + residential rental underwriting ($9,500/mo)."""
    conn = sqlite3.connect(UNIFIED_DB)
    cursor = conn.cursor()
    
    cursor.execute("SELECT estimated_residential_rent, microgrid_monthly_revenue, combined_gross_monthly, debt_service_coverage_ratio FROM bungalow_analyses WHERE lot_id = 1;")
    row = cursor.fetchone()
    conn.close()
    
    assert row is not None
    rent, microgrid, combined, dscr = row
    assert rent == 6000.0
    assert microgrid == 3500.0
    assert combined == 9500.0
    assert dscr >= 1.20


def test_deal_memorandum_generation():
    """Verifies Deal Memorandum PDF generation."""
    memo_pdf = Path("/media/keith/NVMe/brookhaven-tiny-house-finder/deal_memorandums/Deal_Memorandum_Lot_12_Brookhaven.pdf")
    assert memo_pdf.exists(), "Deal Memorandum PDF not generated!"
    assert memo_pdf.stat().st_size > 20000, "Deal Memorandum PDF size too small!"
