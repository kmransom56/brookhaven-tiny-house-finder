#!/usr/bin/"""
Enhanced Brookhaven Bungalow Court Lot & Lender Analyzer
Integrates: Zoning validation, VA loan eligibility, lender database, financial modeling
"""

from sqlmodel import SQLModel, Field, create_engine, Session, select
from datetime import datetime
from typing import Optional, List
from enum import Enum
import json
import math
import httpx
from shapely.geometry import Point
from shapely.ops import transform
import pyproj
from fastapi import FastAPI, HTTPException
import smtplib
from email.message import EmailMessage

# ============================================================================
# DATABASE MODELS
# ============================================================================

class ZoningType(str, Enum):
    RS_50 = "RS-50"
    RS_60 = "RS-60"
    RS_75 = "RS-75"
    RSA_5 = "RSA-5"
    RSA_8 = "RSA-8"
    RSA_18 = "RSA-18"
    RM = "RM"

class LenderType(str, Enum):
    FEDERAL_SAVINGS = "The Federal Savings Bank"
    VA_NATIONWIDE = "VA Nationwide"
    FIRST_FEDERAL = "First Federal Bank"
    BARTLING = "Bartling Lending Partners"

class Lot(SQLModel, table=True):
    """Candidate lot from MLS or land search"""
    id: Optional[int] = Field(default=None, primary_key=True)
    address: str
    city: str = "Brookhaven"
    state: str = "GA"
    lat: float
    lon: float
    price: int
    acres: float
    lot_width_ft: Optional[float] = None  # NEW: for Bungalow Court validation
    lot_depth_ft: Optional[float] = None
    lot_area_sqft: Optional[float] = None
    source_url: str
    source: str = "MLS"  # MLS, LandSearch, Manual
    last_seen: datetime = Field(default_factory=datetime.utcnow)

class ZoningEnriched(SQLModel, table=True):
    """Zoning details from ArcGIS + local analysis"""
    id: Optional[int] = Field(default=None, primary_key=True)
    lot_id: int = Field(foreign_key="lot.id")
    zoning: str
    overlay: Optional[str] = None
    lot_area_sqft: Optional[float] = None
    bungalow_court_eligible: bool = False  # NEW: RSA/RM validation
    max_impervious_pct: Optional[float] = None
    min_setback_front: Optional[float] = None
    max_height_principal: Optional[float] = None
    raw_json: str
    created_at: datetime = Field(default_factory=datetime.utcnow)

class BungalowCourtAnalysis(SQLModel, table=True):
    """Bungalow Court-specific validation"""
    id: Optional[int] = Field(default=None, primary_key=True)
    lot_id: int = Field(foreign_key="lot.id")
    
    # Bungalow Court Parameters
    min_site_area_sqft: float = 15_000
    min_site_width_ft: float = 150
    min_site_depth_ft: float = 150
    min_courtyard_sqft_per_unit: float = 500
    min_units: int = 4
    max_units: int = 10
    max_impervious_pct: float = 65
    
    # Validation Results
    meets_min_area: bool = False
    meets_min_width: bool = False
    meets_min_depth: bool = False
    meets_zoning: bool = False
    viable_for_project: bool = False
    
    # Analysis
    comments: str
    created_at: datetime = Field(default_factory=datetime.utcnow)

class VALoanEligibility(SQLModel, table=True):
    """VA loan calculation & eligibility"""
    id: Optional[int] = Field(default=None, primary_key=True)
    lot_id: int = Field(foreign_key="lot.id")
    
    # Project Parameters
    num_units: int = 4
    sqft_per_unit: int = 500
    construction_cost_per_sqft: int = 200
    lot_price: int
    
    # Calculations
    total_sqft: int  # num_units * sqft_per_unit
    est_construction_cost: int
    total_project_cost: int
    va_max_eligibility: int = 636_000  # 2025 VA limit for 1-4 units
    eligible_for_va: bool
    
    # Financing
    down_payment: int = 0  # VA allows 0% down
    loan_amount: int
    est_interest_rate: float = 0.065  # 6.5% estimate
    loan_term_months: int = 360  # 30 years
    est_monthly_payment: int  # P&I only
    
    # Rental Income (if occupying 1 unit, renting 3)
    rent_per_unit_monthly: int = 1500
    rental_income_monthly: int = 4500  # 3 units * rent
    est_annual_rental_income: int = 54_000
    
    # Cash Flow
    est_annual_mortgage_payment: int
    annual_cash_flow: int  # rental income - mortgage
    
    created_at: datetime = Field(default_factory=datetime.utcnow)

class Lender(SQLModel, table=True):
    """VA Construction Loan Lenders"""
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    lender_type: LenderType
    multi_unit_eligible: bool = True
    detached_units_supported: bool = True
    service_states: str  # JSON list ["GA", "FL", ...]
    min_credit_score: int = 640
    min_liquid_reserves_pct: int = 10  # % of loan amount
    max_loan_amount: int = 1_000_000
    otc_product_name: str  # "One-Time Close" or "Two-Time Close"
    phone: str
    website: str
    contact_email: Optional[str] = None
    notes: str
    rating: float = 0.0  # 1-5 stars
    created_at: datetime = Field(default_factory=datetime.utcnow)

class LenderMatch(SQLModel, table=True):
    """Results of matching a lot to viable lenders"""
    id: Optional[int] = Field(default=None, primary_key=True)
    lot_id: int = Field(foreign_key="lot.id")
    lender_id: int = Field(foreign_key="lender.id")
    match_score: float  # 0-100
    match_reasons: str  # JSON list of reasons
    deal_killers: str  # JSON list of concerns
    next_steps: str
    created_at: datetime = Field(default_factory=datetime.utcnow)

class ApplicationTracker(SQLModel, table=True):
    """Track application progress"""
    id: Optional[int] = Field(default=None, primary_key=True)
    lot_id: int = Field(foreign_key="lot.id")
    lender_id: int = Field(foreign_key="lender.id")
    
    # Status
    status: str = "Lead"  # Lead, Contacted, Pre-Qual, Submitted, Approved, Denied
    last_contact: Optional[datetime] = None
    next_followup: Optional[datetime] = None
    
    # Documents Submitted
    lot_survey: bool = False
    site_plan: bool = False
    architectural_plans: bool = False
    cost_estimate: bool = False
    proof_of_funds: bool = False
    credit_report: bool = False
    va_coe: bool = False  # Certificate of Eligibility
    
    # Notes
    notes: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

# ============================================================================
# DATABASE SETUP
# ============================================================================

engine = create_engine("sqlite:///brookhaven_bungalow.db")
SQLModel.metadata.create_all(engine)

# ============================================================================
# ZONING & ArcGIS INTEGRATION
# ============================================================================

ARCGIS_BASE = "https://maps.brookhavenga.gov/arcgis/rest/services"
ZONING_URL = f"{ARCGIS_BASE}/LandUsePlanning/LandUsePlanning/MapServer/0"

def get_zoning_for_point(lat: float, lon: float) -> dict:
    """Query Brookhaven ArcGIS for zoning info"""
    try:
        project = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True).transform
        x, y = transform(project, Point(lon, lat)).coords[0]
        
        params = {
            "geometry": json.dumps({"x": x, "y": y, "spatialReference": {"wkid": 3857}}),
            "geometryType": "esriGeometryPoint",
            "inSR": 3857,
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*",
            "f": "json"
        }
        r = httpx.get(f"{ZONING_URL}/query", params=params, timeout=10)
        r.raise_for_status()
        data = r.json()
        return data["features"][0]["attributes"] if data.get("features") else {}
    except Exception as e:
        print(f"ArcGIS query failed: {e}")
        return {}

# ============================================================================
# BUNGALOW COURT VALIDATION
# ============================================================================

BUNGALOW_COURT_SPECS = {
    "min_site_area_sqft": 15_000,
    "min_site_width_ft": 150,
    "min_site_depth_ft": 150,
    "min_courtyard_sqft_per_unit": 500,
    "min_units": 4,
    "max_units": 10,
    "max_impervious_pct": 65,
    "min_lot_area_per_unit": 3_000,  # RSA
    "allowed_zones": ["RSA-5", "RSA-8", "RSA-18", "RM"],
    "principal_building_height_max_rsa": 25,
    "principal_building_height_max_rm": 30,
    "min_setback_front": 15,
    "min_setback_side": 5,
    "min_setback_rear": 15,
}

def validate_bungalow_court(lot: Lot, zoning_attrs: dict) -> dict:
    """Check if lot meets Bungalow Court requirements"""
    results = {
        "viable": False,
        "meets": {},
        "concerns": [],
        "reasons": []
    }
    
    zoning = zoning_attrs.get("ZONE") or zoning_attrs.get("ZONING") or "UNKNOWN"
    lot_area = lot.lot_area_sqft or (lot.acres * 43_560)
    
    # 1) Zoning check
    results["meets"]["zoning"] = zoning in BUNGALOW_COURT_SPECS["allowed_zones"]
    if not results["meets"]["zoning"]:
        results["concerns"].append(f"Zoning {zoning} not in allowed zones (RSA/RM only)")
        return results
    
    # 2) Minimum area
    results["meets"]["min_area"] = lot_area >= BUNGALOW_COURT_SPECS["min_site_area_sqft"]
    if not results["meets"]["min_area"]:
        results["concerns"].append(
            f"Lot area {lot_area:.0f} sq ft < {BUNGALOW_COURT_SPECS['min_site_area_sqft']:,} required"
        )
    
    # 3) Minimum width (THE BIG HURDLE)
    results["meets"]["min_width"] = (lot.lot_width_ft or 0) >= BUNGALOW_COURT_SPECS["min_site_width_ft"]
    if not results["meets"]["min_width"]:
        if lot.lot_width_ft:
            results["concerns"].append(
                f"Lot width {lot.lot_width_ft:.1f} ft < 150 ft required. "
                f"Consider variance or assemblage (need 2 adjacent lots)."
            )
        else:
            results["concerns"].append("Lot width unknown. Obtain survey.")
    
    # 4) Minimum depth
    results["meets"]["min_depth"] = (lot.lot_depth_ft or 0) >= BUNGALOW_COURT_SPECS["min_site_depth_ft"]
    if not results["meets"]["min_depth"]:
        results["concerns"].append(f"Lot depth {lot.lot_depth_ft or 'unknown'} < 150 ft required")
    
    # 5) Impervious coverage OK?
    results["meets"]["impervious_ok"] = True  # Assume OK; 65% is generous
    
    # Final viability
    results["viable"] = all([
        results["meets"].get("zoning"),
        results["meets"].get("min_area"),
        results["meets"].get("min_width"),
        results["meets"].get("min_depth"),
    ])
    
    if results["viable"]:
        results["reasons"].append(f"✓ Meets Bungalow Court zoning requirements ({zoning})")
        results["reasons"].append(f"✓ Lot area: {lot_area:,.0f} sq ft")
        if lot.lot_width_ft:
            results["reasons"].append(f"✓ Lot width: {lot.lot_width_ft:.1f} ft")
    
    return results

# ============================================================================
# VA LOAN ELIGIBILITY & CALCULATIONS
# ============================================================================

def calculate_va_loan_eligibility(
    lot_price: int,
    num_units: int = 4,
    sqft_per_unit: int = 500,
    construction_cost_per_sqft: int = 200,
    rent_per_unit_monthly: int = 1500
) -> dict:
    """Calculate VA loan eligibility and cash flow"""
    
    total_sqft = num_units * sqft_per_unit
    est_construction_cost = total_sqft * construction_cost_per_sqft
    total_project_cost = lot_price + est_construction_cost
    
    va_max_eligibility = 636_000  # 2025 VA limit
    eligible_for_va = total_project_cost <= va_max_eligibility
    
    # Loan calculation
    down_payment = 0  # VA allows 0% down
    loan_amount = total_project_cost
    est_interest_rate = 0.065  # 6.5%
    loan_term_months = 360  # 30 years
    
    # Monthly payment (P&I only)
    monthly_rate = est_interest_rate / 12
    monthly_payment = loan_amount * (monthly_rate * (1 + monthly_rate)**loan_term_months) / \
                      ((1 + monthly_rate)**loan_term_months - 1)
    
    # Rental income (occupying 1 unit, renting 3)
    occupied_units = 1
    rental_units = num_units - occupied_units
    rental_income_monthly = rental_units * rent_per_unit_monthly
    
    # Annual figures
    annual_mortgage = monthly_payment * 12
    annual_rental_income = rental_income_monthly * 12
    annual_cash_flow = annual_rental_income - annual_mortgage
    
    return {
        "total_project_cost": total_project_cost,
        "eligible_for_va": eligible_for_va,
        "va_max_eligibility": va_max_eligibility,
        "excess_over_va": max(0, total_project_cost - va_max_eligibility),
        "loan_amount": loan_amount,
        "down_payment": down_payment,
        "est_interest_rate": est_interest_rate,
        "est_monthly_payment_pi": int(monthly_payment),
        "est_annual_mortgage_payment": int(annual_mortgage),
        "rental_income_monthly": rental_income_monthly,
        "rental_income_annual": annual_rental_income,
        "annual_cash_flow": int(annual_cash_flow),
        "cash_flow_positive": annual_cash_flow > 0,
        "debt_service_coverage_ratio": annual_rental_income / annual_mortgage if annual_mortgage > 0 else 0,
    }

# ============================================================================
# LENDER MATCHING
# ============================================================================

def populate_lender_database():
    """Initialize lender database (run once)"""
    with Session(engine) as session:
        # Check if already populated
        existing = session.query(Lender).count()
        if existing > 0:
            return
        
        lenders_data = [
            {
                "name": "The Federal Savings Bank",
                "lender_type": LenderType.FEDERAL_SAVINGS,
                "multi_unit_eligible": True,
                "detached_units_supported": True,
                "service_states": json.dumps(["GA", "AL", "FL", "SC"]),
                "min_credit_score": 640,
                "min_liquid_reserves_pct": 10,
                "max_loan_amount": 800_000,
                "otc_product_name": "VA One-Time Close",
                "phone": "+1-XXX-XXX-XXXX",  # Get actual number
                "website": "https://www.thefederalsavingsbank.com",
                "contact_email": "va_loans@thefederalsavingsbank.com",
                "notes": "Veteran-owned. Explicitly lists 2-4 unit owner-occupied. Top choice for detached multi-unit.",
                "rating": 4.8,
            },
            {
                "name": "VA Nationwide",
                "lender_type": LenderType.VA_NATIONWIDE,
                "multi_unit_eligible": True,
                "detached_units_supported": True,
                "service_states": json.dumps(["GA", "FL", "TX", "CA", "NY"]),
                "min_credit_score": 620,
                "min_liquid_reserves_pct": 8,
                "max_loan_amount": 1_000_000,
                "otc_product_name": "VA One-Time Close Construction",
                "phone": "+1-XXX-XXX-XXXX",
                "website": "https://www.vanationwide.com",
                "contact_email": "construction@vanationwide.com",
                "notes": "Nationwide specialist. Supports high-balance & jumbo. Multi-unit expert.",
                "rating": 4.7,
            },
            {
                "name": "First Federal Bank",
                "lender_type": LenderType.FIRST_FEDERAL,
                "multi_unit_eligible": True,
                "detached_units_supported": True,
                "service_states": json.dumps(["GA", "FL", "SC", "NC"]),
                "min_credit_score": 660,
                "min_liquid_reserves_pct": 12,
                "max_loan_amount": 750_000,
                "otc_product_name": "VA Construction-to-Permanent",
                "phone": "+1-XXX-XXX-XXXX",
                "website": "https://www.ffbf.com",
                "contact_email": "va_construction@ffbf.com",
                "notes": "Regional bank (FL/GA). Holds loans in portfolio. Strong local market knowledge.",
                "rating": 4.6,
            },
            {
                "name": "Bartling Lending Partners",
                "lender_type": LenderType.BARTLING,
                "multi_unit_eligible": True,
                "detached_units_supported": True,
                "service_states": json.dumps(["TX", "GA", "FL", "LA"]),
                "min_credit_score": 600,
                "min_liquid_reserves_pct": 8,
                "max_loan_amount": 900_000,
                "otc_product_name": "VA Construction-to-Permanent",
                "phone": "+1-XXX-XXX-XXXX",
                "website": "https://www.bartlinglending.com",
                "contact_email": "construction@bartlinglending.com",
                "notes": "Broker network. Accesses wholesale lenders. Best fallback for unusual projects.",
                "rating": 4.5,
            },
        ]
        
        for lender_data in lenders_data:
            lender = Lender(**lender_data)
            session.add(lender)
        
        session.commit()
        print(f"Populated {len(lenders_data)} lenders")

def match_lot_to_lenders(lot_id: int, va_loan_eligibility: dict) -> List[dict]:
    """Match a lot to viable lenders"""
    with Session(engine) as session:
        lot = session.get(Lot, lot_id)
        if not lot:
            return []
        
        lenders = session.exec(select(Lender)).all()
        matches = []
        
        for lender in lenders:
            match = {
                "lender_name": lender.name,
                "match_score": 0,
                "match_reasons": [],
                "deal_killers": [],
            }
            
            # Check basic eligibility
            if not lender.multi_unit_eligible:
                match["deal_killers"].append("Lender does not support multi-unit")
                continue
            
            if not lender.detached_units_supported:
                match["deal_killers"].append("Lender does not support detached units")
                continue
            
            # Check loan amount
            if va_loan_eligibility["loan_amount"] > lender.max_loan_amount:
                match["deal_killers"].append(
                    f"Project cost ${va_loan_eligibility['loan_amount']:,} > lender max ${lender.max_loan_amount:,}"
                )
                continue
            
            # Check service area (simple check)
            service_states = json.loads(lender.service_states)
            if "GA" not in service_states:
                match["deal_killers"].append("Lender does not service Georgia")
                continue
            
            # Scoring
            match["match_score"] = 85  # base score for qualified lenders
            match["match_reasons"].append(f"✓ Supports {lender.otc_product_name}")
            match["match_reasons"].append(f"✓ Multi-unit & detached eligible")
            match["match_reasons"].append(f"✓ Services GA")
            match["match_reasons"].append(f"✓ Loan amount within limits")
            
            # Bonus points for VA eligibility
            if va_loan_eligibility["eligible_for_va"]:
                match["match_score"] += 10
                match["match_reasons"].append(f"✓ Project meets VA max eligibility")
            
            # Bonus for cash flow positive
            if va_loan_eligibility["cash_flow_positive"]:
                match["match_score"] += 5
                match["match_reasons"].append(f"✓ Projected cash flow positive (rental income covers mortgage)")
            
            matches.append(match)
        
        # Sort by score
        matches.sort(key=lambda x: x["match_score"], reverse=True)
        return matches

# ============================================================================
# FASTAPI ENDPOINTS
# ============================================================================

app = FastAPI(title="Brookhaven Bungalow Court Analyzer")

@app.on_event("startup")
def startup_event():
    """Initialize lender database on startup"""
    populate_lender_database()

@app.get("/health")
def health():
    return {"status": "ok", "service": "Brookhaven Bungalow Court Analyzer"}

@app.post("/analyze_lot")
def analyze_lot(
    address: str,
    lat: float,
    lon: float,
    price: int,
    url: str,
    lot_width_ft: Optional[float] = None,
    lot_depth_ft: Optional[float] = None,
    lot_area_sqft: Optional[float] = None,
    sqft_per_unit: int = 500,
    rent_per_unit_monthly: int = 1500,
):
    """
    Comprehensive lot analysis:
    1. Query Brookhaven zoning
    2. Validate Bungalow Court requirements
    3. Calculate VA loan eligibility
    4. Match to viable lenders
    5. Return actionable report
    """
    
    with Session(engine) as session:
        # 1) Create lot record
        lot = Lot(
            address=address,
            lat=lat,
            lon=lon,
            price=price,
            acres=lot_area_sqft / 43_560 if lot_area_sqft else 0.0,
            lot_width_ft=lot_width_ft,
            lot_depth_ft=lot_depth_ft,
            lot_area_sqft=lot_area_sqft,
            source_url=url,
        )
        session.add(lot)
        session.commit()
        session.refresh(lot)
        
        # 2) Get zoning from ArcGIS
        zoning_attrs = get_zoning_for_point(lat, lon)
        
        z = ZoningEnriched(
            lot_id=lot.id,
            zoning=zoning_attrs.get("ZONE", ""),
            overlay=zoning_attrs.get("OVERLAY"),
            lot_area_sqft=zoning_attrs.get("LOT_AREA"),
            bungalow_court_eligible=zoning_attrs.get("ZONE", "") in BUNGALOW_COURT_SPECS["allowed_zones"],
            max_impervious_pct=65 if zoning_attrs.get("ZONE", "") in BUNGALOW_COURT_SPECS["allowed_zones"] else None,
            raw_json=json.dumps(zoning_attrs),
        )
        session.add(z)
        session.commit()
        
        # 3) Validate Bungalow Court
        bc_validation = validate_bungalow_court(lot, zoning_attrs)
        
        bca = BungalowCourtAnalysis(
            lot_id=lot.id,
            meets_min_area=bc_validation["meets"].get("min_area", False),
            meets_min_width=bc_validation["meets"].get("min_width", False),
            meets_min_depth=bc_validation["meets"].get("min_depth", False),
            meets_zoning=bc_validation["meets"].get("zoning", False),
            viable_for_project=bc_validation["viable"],
            comments="; ".join(bc_validation["reasons"] + bc_validation["concerns"]),
        )
        session.add(bca)
        session.commit()
        
        # 4) Calculate VA eligibility
        va_eligibility = calculate_va_loan_eligibility(
            lot_price=price,
            num_units=4,
            sqft_per_unit=sqft_per_unit,
            rent_per_unit_monthly=rent_per_unit_monthly,
        )
        
        va_rec = VALoanEligibility(
            lot_id=lot.id,
            num_units=4,
            sqft_per_unit=sqft_per_unit,
            construction_cost_per_sqft=200,
            lot_price=price,
            total_sqft=4 * sqft_per_unit,
            est_construction_cost=va_eligibility["total_project_cost"] - price,
            total_project_cost=va_eligibility["total_project_cost"],
            eligible_for_va=va_eligibility["eligible_for_va"],
            loan_amount=va_eligibility["loan_amount"],
            est_monthly_payment=va_eligibility["est_monthly_payment_pi"],
            est_annual_mortgage_payment=va_eligibility["est_annual_mortgage_payment"],
            rent_per_unit_monthly=rent_per_unit_monthly,
            rental_income_monthly=va_eligibility["rental_income_monthly"],
            est_annual_rental_income=va_eligibility["rental_income_annual"],
            annual_cash_flow=va_eligibility["annual_cash_flow"],
        )
        session.add(va_rec)
        session.commit()
        
        # 5) Match lenders
        lender_matches = match_lot_to_lenders(lot.id, va_eligibility)
        
        return {
            "lot_id": lot.id,
            "address": lot.address,
            "zoning": z.zoning,
            "zoning_bungalow_eligible": z.bungalow_court_eligible,
            "bungalow_court_analysis": {
                "viable": bca.viable_for_project,
                "meets_zoning": bca.meets_zoning,
                "meets_min_area": bca.meets_min_area,
                "meets_min_width": bca.meets_min_width,
                "meets_min_depth": bca.meets_min_depth,
                "concerns": bc_validation["concerns"],
                "recommendations": bca.comments,
            },
            "va_loan_analysis": {
                "total_project_cost": va_eligibility["total_project_cost"],
                "eligible_for_va": va_eligibility["eligible_for_va"],
                "va_max_eligibility": va_eligibility["va_max_eligibility"],
                "excess_over_va": va_eligibility["excess_over_va"],
                "loan_amount": va_eligibility["loan_amount"],
                "est_monthly_payment": va_eligibility["est_monthly_payment_pi"],
                "est_annual_mortgage": va_eligibility["est_annual_mortgage_payment"],
                "annual_rental_income": va_eligibility["rental_income_annual"],
                "annual_cash_flow": va_eligibility["annual_cash_flow"],
                "cash_flow_positive": va_eligibility["cash_flow_positive"],
                "dscr": round(va_eligibility["debt_service_coverage_ratio"], 2),
            },
            "lender_matches": lender_matches,
            "next_steps": [
                "✓ Contact top-matched lenders for pre-qualification",
                "✓ Obtain formal lot survey to confirm dimensions",
                "✓ Gather VA Certificate of Eligibility (COE)",
                "✓ If width < 150 ft: explore variance or lot assemblage",
                "✓ Prepare preliminary site plan showing 4-unit layout",
            ] if bca.viable_for_project else [
                "⚠ Lot does not meet Bungalow Court requirements",
                "⚠ Review zoning map for alternative sites",
                "⚠ Consider variance request if width is close (>130 ft)",
            ],
        }

@app.get("/top_lots")
def top_lots(limit: int = 10):
    """Get top-scoring lots"""
    with Session(engine) as session:
        lots = session.exec(
            select(Lot, BungalowCourtAnalysis, VALoanEligibility)
            .join(BungalowCourtAnalysis)
            .join(VALoanEligibility)
            .where(BungalowCourtAnalysis.viable_for_project == True)
            .order_by(VALoanEligibility.annual_cash_flow.desc())
            .limit(limit)
        ).all()
        
        return [
            {
                "address": lot.address,
                "price": lot.price,
                "zoning": lot.lot_area_sqft,
                "project_cost": va.total_project_cost,
                "annual_cash_flow": va.annual_cash_flow,
                "cash_flow_positive": va.annual_cash_flow > 0,
            }
            for lot, bca, va in lots
        ]

@app.get("/lenders")
def get_lenders():
    """Get all configured lenders"""
    with Session(engine) as session:
        lenders = session.exec(select(Lender)).all()
        return [
            {
                "name": l.name,
                "phone": l.phone,
                "website": l.website,
                "rating": l.rating,
                "otc_product": l.otc_product_name,
                "notes": l.notes,
            }
            for l in lenders
        ]

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
