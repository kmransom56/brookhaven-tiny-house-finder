"""
Project tracker, enhanced financial analysis with grants/subsidies,
and letter template generator for Brookhaven Bungalow Court development.
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/project", tags=["Project Tracker"])


# --- GRANTS & SUBSIDIES DATABASE ---

GRANTS_AND_SUBSIDIES = [
    {
        "id": "homes_rebate",
        "name": "HOMES Rebate (Federal)",
        "amount_per_unit": 8000,
        "max_units": 4,
        "type": "rebate",
        "description": "Federal energy efficiency rebate for low-income households (≤80% AMI)",
        "apply_to": "construction",
        "agency": "Georgia Department of Community Affairs (DCA)",
        "website": "https://dca.georgia.gov",
        "phone": "(404) 679-4940",
    },
    {
        "id": "hear_rebate",
        "name": "HEAR Rebate (Federal)",
        "amount_per_unit": 14000,
        "max_units": 4,
        "type": "rebate",
        "description": "Heat pumps, electrical panels, insulation, wiring upgrades",
        "apply_to": "construction",
        "agency": "Georgia Department of Community Affairs (DCA)",
        "website": "https://dca.georgia.gov",
        "phone": "(404) 679-4940",
    },
    {
        "id": "ga_solar_tax_exempt",
        "name": "GA Solar Property Tax Exemption",
        "amount_per_unit": 0,
        "max_units": 0,
        "type": "tax_exemption",
        "description": "100% property tax exemption on solar system value — your $85K power center adds $0 to property tax",
        "apply_to": "energy",
        "agency": "DeKalb County Tax Assessor",
        "website": "https://www.dekalbcountyga.gov/tax-assessor",
        "phone": "(404) 371-0841",
    },
    {
        "id": "va_eem",
        "name": "VA Energy Efficient Mortgage (EEM)",
        "amount_per_unit": 0,
        "max_units": 0,
        "type": "loan_enhancement",
        "description": "Finance solar/battery/energy upgrades into your VA loan at 0% down",
        "apply_to": "energy",
        "agency": "Your VA-approved lender",
        "website": "https://www.va.gov/housing-assistance/home-loans/loan-types/",
        "phone": "Contact your lender",
    },
    {
        "id": "hud_vash",
        "name": "HUD-VASH Housing Vouchers",
        "amount_per_unit": 0,
        "max_units": 3,
        "type": "rental_subsidy",
        "description": "Guaranteed market-rate rent paid directly by PHA for veteran tenants. Near-zero vacancy risk.",
        "apply_to": "rental_income",
        "agency": "DeKalb County Housing Authority",
        "website": "https://www.dekalbhousing.org",
        "phone": "(404) 270-2500",
    },
    {
        "id": "ssvf_incentive",
        "name": "SSVF Landlord Incentive",
        "amount_per_unit": 3600,
        "max_units": 3,
        "type": "cash_incentive",
        "description": "Up to 2 months rent bonus per lease for renting to veterans. Yours to keep.",
        "apply_to": "one_time",
        "agency": "VA Supportive Services for Veteran Families",
        "website": "https://va.gov/homeless/ssvf/",
        "phone": "(877) 4AID-VET",
    },
]


# --- CONSTRUCTION COMPANIES ---

CONSTRUCTION_COMPANIES = [
    {
        "name": "Mustard Seed Tiny Homes",
        "location": "Buford, GA",
        "specialty": "Modular tiny homes, permanent foundation, community developments",
        "website": "https://mustardseedtinyhomes.com",
        "type": "tiny_home_builder",
    },
    {
        "name": "Dragon Tiny Homes",
        "location": "Snellville, GA",
        "specialty": "Largest tiny home builder in GA, custom builds, multi-unit projects",
        "website": "https://www.dragontinyhomes.com",
        "type": "tiny_home_builder",
    },
    {
        "name": "Cottage Smith",
        "location": "Atlanta, GA",
        "specialty": "ADU and tiny homes, Atlanta zoning expertise, custom designs",
        "website": "https://mycottagesmith.com",
        "type": "tiny_home_builder",
    },
    {
        "name": "Young Tiny Homes",
        "location": "NE Atlanta / Athens, GA",
        "specialty": "Stick-built on-site, full customization",
        "website": "https://youngtinyhomes.com",
        "type": "tiny_home_builder",
    },
    {
        "name": "Southern Chalet",
        "location": "North Georgia",
        "specialty": "Pre-cut kits, move-in ready in 2 months, engineer-approved plans",
        "website": "https://thesouthernchalet.com",
        "type": "tiny_home_builder",
    },
    {
        "name": "Custom Solar Solutions",
        "location": "Sandy Springs, GA",
        "specialty": "3000+ installations, solar + battery, NABCEP certified",
        "website": "https://customsolarsolutions.com",
        "type": "solar_installer",
    },
    {
        "name": "Creative Solar USA",
        "location": "Georgia",
        "specialty": "Since 2008, residential PV + battery + EV charging",
        "website": "https://creativesolarusa.com",
        "type": "solar_installer",
    },
    {
        "name": "Zero Grid Power",
        "location": "Atlanta, GA",
        "specialty": "Solar + battery, in-house crews, off-grid focus",
        "website": "https://zerogridpower.com",
        "type": "solar_installer",
    },
    {
        "name": "Precious Price — Gather ADU",
        "location": "Atlanta, GA",
        "specialty": "Tiny home & ADU specialist, produced 'GOING TINY' docuseries, 10+ years experience",
        "website": "https://preciouscprice.com",
        "type": "realtor",
    },
    {
        "name": "Gina Wylly Johnson — Norton Commercial & Acreage Group",
        "location": "Metro Atlanta, GA",
        "specialty": "40 years experience, 20,000+ acres transacted, land/lots, zoning & permitting expertise",
        "website": "https://linkedin.com/in/gina-wylly-johnson-6abba227",
        "type": "realtor",
    },
    {
        "name": "Lida Velasquez",
        "location": "Metro Atlanta, GA",
        "specialty": "23+ years, land identification for investors, development properties",
        "website": "https://lidavelasquez.com",
        "type": "realtor",
    },
    {
        "name": "Tina Vliet",
        "location": "Georgia",
        "specialty": "19+ years, VA & USDA loans, land and commercial investors",
        "website": "https://tinavliet.georgiamls.com",
        "type": "realtor",
    },
    {
        "name": "Marshall McCart",
        "location": "Georgia",
        "specialty": "Licensed since 1995, UGA BBA in Real Estate, land/farms, cash-flow & pro-forma analysis",
        "website": "https://marshallmccart.georgiamls.com",
        "type": "realtor",
    },
    {
        "name": "Jesse Clark — Adams Realtors (Commercial)",
        "location": "Atlanta, GA",
        "specialty": "20+ yrs commercial RE, Army veteran (Iraq), land development, rezoning, mixed-use sites",
        "website": "https://www.adamscre.com/agent-bios-jesse-clark",
        "phone": "404.556.7544",
        "type": "realtor",
    },
    {
        "name": "Henry Veasley — The Veasley Capital Group",
        "location": "Metro Atlanta, GA",
        "specialty": "Land acquisition & development, investment properties, finance background",
        "website": "https://www.henryveasley.realtor",
        "phone": "(470) 907-8266",
        "type": "realtor",
    },
    {
        "name": "The Atlas Group",
        "location": "Atlanta & North Georgia",
        "specialty": "Raw land to build-ready sites, end-to-end from acquisition to exit, 20+ yrs multifamily ops",
        "website": "https://atlasgroupga.com",
        "type": "realtor",
    },
    {
        "name": "Kenneth Adcox — NorthGroup Real Estate",
        "location": "Brookhaven, GA",
        "specialty": "Active Brookhaven lot listings, local market knowledge",
        "website": "https://www.northgroup.com",
        "phone": "704-412-2804",
        "type": "realtor",
    },
    {
        "name": "Jim Wassel — EXP Realty",
        "location": "Decatur / DeKalb County, GA",
        "specialty": "Development lots with completed site plans, active DeKalb land listings",
        "website": "https://www.exprealty.com",
        "type": "realtor",
    },
    {
        "name": "Advantage ADU",
        "location": "Atlanta, GA",
        "specialty": "Turnkey ADU packages $99K-$180K, full 10-step process: survey, permitting, construction",
        "website": "https://advantageaduatl.com",
        "type": "tiny_home_builder",
    },
    {
        "name": "RMR Tiny Homes",
        "location": "Atlanta, GA",
        "specialty": "Full turnkey ADU, permits/design/utilities/construction, dedicated project manager, multi-county",
        "website": "https://rmrtinyhomes.com",
        "type": "tiny_home_builder",
    },
    {
        "name": "Live Big Tiny Homes",
        "location": "Georgia",
        "specialty": "On-site built tiny homes & ADUs, 6-10 month completion, full design-permit-build",
        "website": "https://livebigtinyhomes.com",
        "type": "tiny_home_builder",
    },
    {
        "name": "Luxe Development Partners",
        "location": "Georgia",
        "specialty": "GA's leading tiny home community design-build, luxury cottage clusters, full permitting-to-brand",
        "website": "https://luxedevpartners.com",
        "type": "design_build",
    },
    {
        "name": "Alair Buckhead + MicroLife Institute",
        "location": "Atlanta / DeKalb County, GA",
        "specialty": "Cottage court specialists, breaking ground in DeKalb County, zoning reform expertise, sustainability focus",
        "website": "https://www.alairhomes.com/buckhead",
        "type": "design_build",
    },
    {
        "name": "PerchBuilt",
        "location": "Atlanta, GA",
        "specialty": "Design-build with in-house architect, ADUs, tiny homes, lot subdivisions, project planning",
        "website": "https://perchbuilt.com",
        "type": "design_build",
    },
    {
        "name": "Bowser Construction Group",
        "location": "Brookhaven, GA",
        "specialty": "Licensed GC since 2016, multifamily, deep Brookhaven permit/regulatory expertise, 48hr estimates",
        "website": "https://bowserconstructiongroup.com",
        "type": "general_contractor",
    },
    {
        "name": "Brooks Built Homes",
        "location": "Atlanta, GA",
        "specialty": "20+ yrs, single & multi-family, full turnkey: pre-construction, design, GC, renovation",
        "website": "https://brooksbuilthomes.com",
        "type": "general_contractor",
    },
    {
        "name": "Gain Solar",
        "location": "Northeast Georgia",
        "specialty": "12+ yrs, NABCEP certified, grid-tie, battery backup, off-grid systems, unrestricted electrical license",
        "website": "https://gainsolarpower.com",
        "type": "solar_installer",
    },
    {
        "name": "EQ-CRE Capital (Veteran-Owned)",
        "location": "Atlanta, GA",
        "specialty": "West Point grad, combat veteran founder, $1B+ deals, connects veteran developers with capital",
        "website": "https://www.eqcrecapital.com",
        "type": "capital_advisor",
    },
]


# --- PROJECT PHASES & DOCUMENTS ---

PROJECT_PHASES = [
    {
        "phase": 1,
        "name": "Pre-Development & Planning",
        "status": "not_started",
        "steps": [
            {
                "order": 1,
                "task": "Get VA loan pre-approval with Energy Efficient Mortgage (EEM) add-on",
                "document": "VA Certificate of Eligibility (COE)",
                "agency": "VA-approved lender",
                "notes": "Request COE online at va.gov or through your lender. Mention EEM for solar/battery financing.",
                "status": "not_started",
            },
            {
                "order": 2,
                "task": "Apply for HOMES and HEAR rebate pre-qualification",
                "document": "HOMES/HEAR Application",
                "agency": "Georgia DCA — (404) 679-4940",
                "notes": "Must apply BEFORE construction begins. Income qualification required.",
                "status": "not_started",
            },
            {
                "order": 3,
                "task": "Register as HUD-VASH landlord (pre-registration)",
                "document": "VA Landlord Contact Form",
                "agency": "DeKalb County Housing Authority — (404) 270-2500",
                "notes": "Pre-registration is optional but recommended. You do NOT need a property yet. This puts you in their landlord database so veterans can find you.",
                "status": "not_started",
            },
            {
                "order": 4,
                "task": "Contact SSVF program about landlord incentives",
                "document": "SSVF Landlord Interest Form",
                "agency": "VA SSVF — (877) 4AID-VET",
                "notes": "Express intent to house veterans. They will connect you with local SSVF grantees.",
                "status": "not_started",
            },
            {
                "order": 5,
                "task": "Identify target lots using the app (RS-50, RS-60, RS-75, RSA only)",
                "document": "Lot analysis reports from this app",
                "agency": "Self — use the Tiny House Lot Finder",
                "notes": "Score lots, verify zoning, check parcel data. Focus on lots scoring 80+.",
                "status": "not_started",
            },
        ],
    },
    {
        "phase": 2,
        "name": "Land Acquisition",
        "status": "not_started",
        "steps": [
            {
                "order": 6,
                "task": "Make offer on lot with VA loan contingency",
                "document": "Purchase Agreement / Offer Letter",
                "agency": "Real estate attorney / agent",
                "notes": "Include contingencies for zoning verification, VA appraisal, and soil test.",
                "status": "not_started",
            },
            {
                "order": 7,
                "task": "VA appraisal of land + planned development",
                "document": "VA Appraisal Report",
                "agency": "VA-assigned appraiser",
                "notes": "Lender orders this. Include construction plans so appraiser values the completed project.",
                "status": "not_started",
            },
            {
                "order": 8,
                "task": "Title search and survey",
                "document": "Title Report, Survey Plat",
                "agency": "Title company / surveyor",
                "notes": "Verify no liens, easements, or encumbrances. Survey confirms lot boundaries and area.",
                "status": "not_started",
            },
            {
                "order": 9,
                "task": "Close on land with VA construction-perm loan",
                "document": "Closing Disclosure, Deed, VA Note",
                "agency": "VA-approved lender / closing attorney",
                "notes": "VA construction-to-permanent loan covers land + build in one loan.",
                "status": "not_started",
            },
        ],
    },
    {
        "phase": 3,
        "name": "Permitting & Design",
        "status": "not_started",
        "steps": [
            {
                "order": 10,
                "task": "Submit site plan to City of Brookhaven",
                "document": "Site Plan Application, Architectural Drawings",
                "agency": "Brookhaven Community Development — (404) 637-0500",
                "notes": "Show 4 tiny homes, driveways, utilities, power center location. Must comply with RS zone setbacks.",
                "status": "not_started",
            },
            {
                "order": 11,
                "task": "Apply for building permits (4 units)",
                "document": "Building Permit Application",
                "agency": "Brookhaven Community Development",
                "notes": "Each unit needs its own permit. Include smart home wiring plans.",
                "status": "not_started",
            },
            {
                "order": 12,
                "task": "Apply for electrical permit (power center)",
                "document": "Electrical Permit Application",
                "agency": "Brookhaven Community Development",
                "notes": "Separate permit for solar array, battery, wind turbine, and interconnection.",
                "status": "not_started",
            },
            {
                "order": 13,
                "task": "Apply for Georgia Power interconnection (net metering)",
                "document": "Distributed Generation Interconnection Application",
                "agency": "Georgia Power — (888) 660-5890",
                "notes": "Required to sell excess solar back to the grid. Apply after electrical permit.",
                "status": "not_started",
            },
            {
                "order": 14,
                "task": "Finalize contracts with builders",
                "document": "Construction Contract, Scope of Work",
                "agency": "Selected tiny home builder + solar installer",
                "notes": "Get fixed-price contracts. Include smart home package and power center specs.",
                "status": "not_started",
            },
        ],
    },
    {
        "phase": 4,
        "name": "Construction",
        "status": "not_started",
        "steps": [
            {
                "order": 15,
                "task": "Site preparation (grading, utilities, foundation)",
                "document": "Site prep completion certificate",
                "agency": "General contractor",
                "notes": "Coordinate water, sewer, gas connections. Prepare foundations for 4 units.",
                "status": "not_started",
            },
            {
                "order": 16,
                "task": "Tiny home construction / delivery & placement",
                "document": "Builder progress reports, inspection cards",
                "agency": "Tiny home builder",
                "notes": "If prefab: units built off-site, delivered, placed on foundations. If stick-built: on-site construction.",
                "status": "not_started",
            },
            {
                "order": 17,
                "task": "Smart home system installation",
                "document": "Smart home commissioning report",
                "agency": "Smart home installer / electrician",
                "notes": "Smart locks, thermostats, lighting, cameras, hubs for all 4 units.",
                "status": "not_started",
            },
            {
                "order": 18,
                "task": "Power center installation (solar + battery + wind)",
                "document": "Solar installation completion, interconnection test",
                "agency": "Solar installer",
                "notes": "Install panels, batteries, wind turbine, inverters. Test grid interconnection.",
                "status": "not_started",
            },
            {
                "order": 19,
                "task": "Final inspections (building, electrical, plumbing)",
                "document": "Certificate of Occupancy (CO) for each unit",
                "agency": "Brookhaven Building Inspector",
                "notes": "All 4 units must pass. CO required before anyone can move in.",
                "status": "not_started",
            },
        ],
    },
    {
        "phase": 5,
        "name": "Lease-Up & Operations",
        "status": "not_started",
        "steps": [
            {
                "order": 20,
                "task": "Request HUD NSPIRE property inspection",
                "document": "HUD NSPIRE Inspection Report",
                "agency": "DeKalb County Housing Authority",
                "notes": "Required for HUD-VASH. Schedule after CO is issued. Must pass before voucher tenants can move in.",
                "status": "not_started",
            },
            {
                "order": 21,
                "task": "Submit Request for Tenancy Approval (RFTA) for each veteran tenant",
                "document": "HUD Form 52517 (RFTA)",
                "agency": "DeKalb County Housing Authority",
                "notes": "One per unit. PHA reviews proposed rent against fair market rate.",
                "status": "not_started",
            },
            {
                "order": 22,
                "task": "Execute leases and Housing Assistance Payments (HAP) contract",
                "document": "Lease Agreement, HAP Contract (HUD Form 52641)",
                "agency": "DeKalb County Housing Authority",
                "notes": "HAP contract guarantees PHA payments to you. Lease is between you and tenant.",
                "status": "not_started",
            },
            {
                "order": 23,
                "task": "Claim SSVF landlord incentives",
                "document": "SSVF Landlord Incentive Request",
                "agency": "Local SSVF grantee",
                "notes": "Up to 2 months rent per lease. Submit after lease execution.",
                "status": "not_started",
            },
            {
                "order": 24,
                "task": "File for HOMES/HEAR rebate disbursement",
                "document": "Rebate claim with receipts and inspection proof",
                "agency": "Georgia DCA",
                "notes": "Submit after construction complete. Include invoices for qualifying equipment.",
                "status": "not_started",
            },
            {
                "order": 25,
                "task": "File GA solar property tax exemption",
                "document": "PT-48-A (Solar Energy Property Tax Exemption)",
                "agency": "DeKalb County Tax Assessor — (404) 371-0841",
                "notes": "File with your next property tax return. Include solar system cost documentation.",
                "status": "not_started",
            },
            {
                "order": 26,
                "task": "Move in and begin operations",
                "document": "None — you're home!",
                "agency": "You",
                "notes": "You live in unit #4. Veterans in units #1-3 with HUD-VASH vouchers. Power center running. Smart homes active.",
                "status": "not_started",
            },
        ],
    },
]


# --- FINANCIAL ANALYSIS WITH GRANTS ---


def build_financial_analysis(
    land_cost=140000,
    construction_per_unit=75000,
    smart_home_per_unit=8000,
    solar_system=40000,
    battery_storage=25000,
    wind_turbine=12000,
    power_install=8000,
    site_prep=30000,
    permits=15000,
    units=4,
    rental_units=3,
    rent_per_unit=1800,
    interest_rate=6.5,
    loan_term=30,
    lot_address="TBD",
    lot_zoning="TBD",
    lot_acres=0.0,
    lot_parcel_id="TBD",
    lot_score=0.0,
    lot_id=None,
):
    """Build financial analysis dict — reusable for any lot"""

    power_center = solar_system + battery_storage + wind_turbine + power_install
    construction_total = (construction_per_unit + smart_home_per_unit) * units
    subtotal = land_cost + construction_total + power_center + site_prep + permits
    contingency = subtotal * 0.10
    gross_investment = subtotal + contingency

    # Calculate grants
    homes_rebate = min(units, 4) * 8000
    hear_rebate = min(units, 4) * 14000
    ssvf_incentive = min(rental_units, 3) * (rent_per_unit * 2)
    total_grants = homes_rebate + hear_rebate
    total_one_time = ssvf_incentive

    net_investment = gross_investment - total_grants
    loan_amount = net_investment

    # Monthly mortgage
    monthly_rate = (interest_rate / 100) / 12
    num_payments = loan_term * 12
    if monthly_rate > 0:
        monthly_payment = (
            loan_amount
            * (monthly_rate * (1 + monthly_rate) ** num_payments)
            / ((1 + monthly_rate) ** num_payments - 1)
        )
    else:
        monthly_payment = loan_amount / num_payments

    # Monthly expenses (solar tax exempt saves on property tax)
    taxable_value = net_investment - power_center  # solar exempt
    property_tax = taxable_value * 0.01 / 12
    insurance = 2000 / 12
    maintenance = net_investment * 0.015 / 12
    utility_cost = 50  # near-zero with off-grid
    total_expenses = (
        monthly_payment + property_tax + insurance + maintenance + utility_cost
    )

    # HUD-VASH income (guaranteed, near-zero vacancy)
    gross_rent = rent_per_unit * rental_units
    vacancy_rate = 0.02  # 2% with HUD-VASH (vs 5% market)
    net_rent = gross_rent * (1 - vacancy_rate)
    monthly_cash_flow = net_rent - total_expenses
    annual_cash_flow = monthly_cash_flow * 12
    dscr = net_rent / monthly_payment if monthly_payment > 0 else 0

    # 5-year projection
    five_year = []
    remaining = loan_amount
    cumulative_cf = 0
    for year in range(1, 6):
        annual_cf = monthly_cash_flow * 12
        cumulative_cf += annual_cf
        annual_interest = remaining * (interest_rate / 100)
        annual_principal = (monthly_payment * 12) - annual_interest
        remaining -= annual_principal
        prop_value = gross_investment * (1.03**year)
        equity = prop_value - remaining
        five_year.append(
            {
                "year": year,
                "equity": round(equity),
                "cumulative_cash_flow": round(cumulative_cf),
                "property_value": round(prop_value),
                "loan_balance": round(remaining),
            }
        )

    # Annual figures for lender presentation
    annual_mortgage = round(monthly_payment * 12, 2)
    annual_tax = round(property_tax * 12, 2)
    annual_insurance = round(insurance * 12, 2)
    annual_maintenance = round(maintenance * 12, 2)
    annual_utilities = utility_cost * 12
    annual_expenses = round(total_expenses * 12, 2)
    annual_gross_rent = round(gross_rent * 12, 2)
    annual_vacancy_loss = round(gross_rent * vacancy_rate * 12, 2)
    annual_net_rent = round(net_rent * 12, 2)
    annual_noi = round(
        (net_rent - (property_tax + insurance + maintenance + utility_cost)) * 12, 2
    )

    result = {
        "project_summary": {
            "name": "Brookhaven Veteran Bungalow Court",
            "type": "4-unit smart, off-grid tiny home development",
            "location": "Brookhaven, GA (RS-50/RS-60/RS-75 zone)",
            "total_units": units,
            "rental_units": rental_units,
            "owner_occupied_units": 1,
            "tenant_program": "HUD-VASH (government-guaranteed rent for veterans)",
            "financing": "VA Construction-to-Permanent loan with Energy Efficient Mortgage (EEM)",
            "down_payment": "$0 (VA benefit)",
        },
        "investment_breakdown": {
            "land_acquisition": land_cost,
            "construction": {
                "prefab_tiny_homes": {
                    "per_unit": construction_per_unit,
                    "units": units,
                    "total": construction_per_unit * units,
                },
                "smart_home_packages": {
                    "per_unit": smart_home_per_unit,
                    "units": units,
                    "total": smart_home_per_unit * units,
                },
                "construction_subtotal": construction_total,
            },
            "power_center": {
                "solar_array_20kw": solar_system,
                "battery_storage": battery_storage,
                "wind_turbine_hybrid": wind_turbine,
                "installation_and_wiring": power_install,
                "power_center_subtotal": power_center,
            },
            "other_costs": {
                "site_preparation": site_prep,
                "permits_and_fees": permits,
                "contingency_10_pct": round(contingency),
            },
            "gross_project_cost": round(gross_investment),
            "grants_and_rebates_applied": {
                "federal_homes_rebate": {
                    "per_unit": 8000,
                    "units": min(units, 4),
                    "total": -homes_rebate,
                },
                "federal_hear_rebate": {
                    "per_unit": 14000,
                    "units": min(units, 4),
                    "total": -hear_rebate,
                },
                "total_rebates": -total_grants,
            },
            "net_project_cost_after_rebates": round(net_investment),
            "va_loan_amount": round(loan_amount),
        },
        "monthly_expense_breakdown": {
            "mortgage_principal_and_interest": {
                "monthly": round(monthly_payment, 2),
                "annual": annual_mortgage,
                "note": f"${loan_amount:,.0f} at {interest_rate}% fixed, {loan_term}-year term",
            },
            "property_tax": {
                "monthly": round(property_tax, 2),
                "annual": annual_tax,
                "note": f"1% of taxable value (${taxable_value:,.0f}). Solar system (${power_center:,.0f}) is 100% tax exempt under GA law.",
            },
            "insurance": {
                "monthly": round(insurance, 2),
                "annual": annual_insurance,
                "note": "Homeowner's insurance for 4-unit new construction",
            },
            "maintenance_reserve": {
                "monthly": round(maintenance, 2),
                "annual": annual_maintenance,
                "note": "1.5% of property value annually. New construction typically requires less.",
            },
            "utilities": {
                "monthly": utility_cost,
                "annual": annual_utilities,
                "note": "Grid connection fee only. Solar/wind/battery power center covers all electricity.",
            },
            "total_monthly_expenses": round(total_expenses, 2),
            "total_annual_expenses": annual_expenses,
        },
        "monthly_income_breakdown": {
            "gross_rental_income": {
                "per_unit": rent_per_unit,
                "rental_units": rental_units,
                "monthly": round(gross_rent, 2),
                "annual": annual_gross_rent,
                "note": f"All-inclusive rent (utilities included). {rental_units} units rented to veterans via HUD-VASH vouchers.",
            },
            "vacancy_loss": {
                "rate_pct": vacancy_rate * 100,
                "monthly": round(gross_rent * vacancy_rate, 2),
                "annual": annual_vacancy_loss,
                "note": "2% vacancy rate (vs 5% market average). HUD-VASH rent is government-guaranteed by DeKalb County Housing Authority.",
            },
            "effective_gross_income": {
                "monthly": round(net_rent, 2),
                "annual": annual_net_rent,
            },
        },
        "profitability_analysis": {
            "net_operating_income_noi": {
                "monthly": round(annual_noi / 12, 2),
                "annual": annual_noi,
                "note": "Effective gross income minus operating expenses (excludes mortgage)",
            },
            "net_cash_flow_after_debt_service": {
                "monthly": round(monthly_cash_flow, 2),
                "annual": round(annual_cash_flow, 2),
                "note": "Income remaining after all expenses including mortgage",
            },
            "debt_service_coverage_ratio": {
                "dscr": round(dscr, 2),
                "note": f"Net rent ${net_rent:,.0f}/mo ÷ mortgage ${monthly_payment:,.0f}/mo = {dscr:.2f}x. Lenders typically require ≥1.25x.",
                "meets_lender_requirement": dscr >= 1.25,
            },
            "cap_rate": {
                "rate_pct": round((annual_noi / gross_investment) * 100, 2),
                "note": "Annual NOI ÷ gross project cost",
            },
            "cash_on_cash_return": {
                "rate_pct": "Infinite (VA $0 down)",
                "note": "No cash invested — VA loan covers 100% of project cost",
            },
            "break_even_occupancy": {
                "rate_pct": round(
                    (total_expenses / (rent_per_unit * rental_units)) * 100, 1
                ),
                "note": "Minimum occupancy needed to cover all expenses",
            },
        },
        "additional_income_and_savings": {
            "ssvf_landlord_incentive": {
                "amount": round(total_one_time),
                "type": "one-time cash bonus",
                "note": f"Up to 2 months rent per lease × {rental_units} veterans = ${total_one_time:,.0f}. Paid by VA SSVF program.",
            },
            "solar_property_tax_savings": {
                "annual_savings": round(power_center * 0.01),
                "note": f"GA 100% solar property tax exemption saves ${power_center * 0.01:,.0f}/yr on ${power_center:,.0f} power center.",
            },
            "net_metering_credits": {
                "estimated_monthly": "Varies — excess solar sold back to Georgia Power",
                "note": "20kW array may produce surplus in sunny months, generating utility credits.",
            },
            "vacancy_savings_vs_market": {
                "annual_savings": round(gross_rent * 0.03 * 12),
                "note": "HUD-VASH 2% vacancy vs market 5% = savings from government-guaranteed occupancy.",
            },
        },
        "risk_mitigation_for_lender": {
            "rent_guarantee": "HUD-VASH rent is paid directly by DeKalb County Housing Authority (federal program). Not dependent on tenant's personal income.",
            "vacancy_protection": "Government voucher program maintains near-full occupancy. VA case managers assist with tenant retention.",
            "property_quality": "New construction meets VA appraisal standards, HUD NSPIRE inspection standards, and Brookhaven building codes.",
            "energy_independence": "Off-grid power center eliminates utility cost risk. Solar/battery/wind with net metering provides hedge against energy inflation.",
            "owner_occupied": "Owner lives on-site in unit #4, ensuring property maintenance and tenant oversight.",
            "zoning_compliance": "RS-50/RS-60/RS-75 zones allow tiny houses by right — no variance or rezoning needed.",
        },
        "five_year_projection": five_year,
        "grants_and_subsidies_detail": GRANTS_AND_SUBSIDIES,
    }

    if lot_id is not None:
        result["lot_details"] = {
            "lot_id": lot_id,
            "address": lot_address,
            "zoning_district": lot_zoning,
            "acres": lot_acres,
            "parcel_id": lot_parcel_id,
            "lot_score": lot_score,
            "land_cost_used": land_cost,
        }
        result["project_summary"]["lot_address"] = lot_address
        result["project_summary"]["zoning_district"] = lot_zoning

    return result


@router.get("/financial-analysis")
async def get_financial_analysis(
    land_cost: float = 140000,
    construction_per_unit: float = 75000,
    smart_home_per_unit: float = 8000,
    solar_system: float = 40000,
    battery_storage: float = 25000,
    wind_turbine: float = 12000,
    power_install: float = 8000,
    site_prep: float = 30000,
    permits: float = 15000,
    units: int = 4,
    rental_units: int = 3,
    rent_per_unit: float = 1800,
    interest_rate: float = 6.5,
    loan_term: int = 30,
    request: Request = None,
):
    """Generic financial analysis with customizable parameters"""
    return build_financial_analysis(
        land_cost=land_cost,
        construction_per_unit=construction_per_unit,
        smart_home_per_unit=smart_home_per_unit,
        solar_system=solar_system,
        battery_storage=battery_storage,
        wind_turbine=wind_turbine,
        power_install=power_install,
        site_prep=site_prep,
        permits=permits,
        units=units,
        rental_units=rental_units,
        rent_per_unit=rent_per_unit,
        interest_rate=interest_rate,
        loan_term=loan_term,
    )


@router.get("/financial-analysis/lot/{lot_id}")
async def get_lot_financial_analysis(
    lot_id: int,
    construction_per_unit: float = 75000,
    smart_home_per_unit: float = 8000,
    rent_per_unit: float = 1950,
    interest_rate: float = 6.5,
    request: Request = None,
):
    """Generate financial document for a specific scored lot using its real data"""
    from app.core.database import get_async_session
    from sqlmodel import select
    from sqlalchemy.orm import selectinload
    from app.models import Lot, LotScore, ZoningData

    async with get_async_session() as session:
        query = (
            select(Lot)
            .options(selectinload(Lot.scores), selectinload(Lot.zoning_data))
            .where(Lot.id == lot_id)
        )
        result = await session.execute(query)
        lot = result.scalars().first()

        if not lot:
            return JSONResponse(
                status_code=404, content={"error": f"Lot {lot_id} not found"}
            )

        latest_score = (
            max(lot.scores, key=lambda s: s.created_at) if lot.scores else None
        )
        zoning = lot.zoning_data[0] if lot.zoning_data else None

        return build_financial_analysis(
            land_cost=lot.price,
            construction_per_unit=construction_per_unit,
            smart_home_per_unit=smart_home_per_unit,
            rent_per_unit=rent_per_unit,
            interest_rate=interest_rate,
            lot_address=lot.address,
            lot_zoning=zoning.zoning_district if zoning else "Unknown",
            lot_acres=lot.acres,
            lot_parcel_id=zoning.parcel_id if zoning else "Unknown",
            lot_score=latest_score.total_score if latest_score else 0,
            lot_id=lot.id,
        )


@router.get("/financial-analysis/all")
async def get_all_lot_financial_analyses(
    rent_per_unit: float = 1950,
    min_score: float = 70,
    request: Request = None,
):
    """Generate financial documents for ALL scored lots that pass the minimum score"""
    from app.core.database import get_async_session
    from sqlmodel import select, text as sql_text
    from sqlalchemy.orm import selectinload
    from app.models import Lot, LotScore

    async with get_async_session() as session:
        lot_ids_result = await session.execute(
            sql_text(
                "SELECT DISTINCT l.id FROM lot l "
                "JOIN lotscore ls ON l.id = ls.lot_id "
                "WHERE ls.total_score >= :min_score "
                "ORDER BY ls.total_score DESC"
            ),
            {"min_score": min_score},
        )
        lot_ids = [row[0] for row in lot_ids_result.all()]

        if not lot_ids:
            return {
                "total_lots": 0,
                "analyses": [],
                "note": f"No lots with score >= {min_score}",
            }

        query = (
            select(Lot)
            .where(Lot.id.in_(lot_ids))
            .options(selectinload(Lot.scores), selectinload(Lot.zoning_data))
        )
        result = await session.execute(query)
        lots = result.scalars().all()

        analyses = []
        for lot in lots:
            latest_score = (
                max(lot.scores, key=lambda s: s.created_at) if lot.scores else None
            )
            zoning = lot.zoning_data[0] if lot.zoning_data else None

            analysis = build_financial_analysis(
                land_cost=lot.price,
                rent_per_unit=rent_per_unit,
                lot_address=lot.address,
                lot_zoning=zoning.zoning_district if zoning else "Unknown",
                lot_acres=lot.acres,
                lot_parcel_id=zoning.parcel_id if zoning else "Unknown",
                lot_score=latest_score.total_score if latest_score else 0,
                lot_id=lot.id,
            )
            analyses.append(analysis)

        analyses.sort(key=lambda a: a["lot_details"]["lot_score"], reverse=True)

        return {
            "total_lots": len(analyses),
            "rent_per_unit_used": rent_per_unit,
            "min_score_filter": min_score,
            "analyses": analyses,
        }


# --- PROJECT TRACKER ---


@router.post("/cleanup")
async def cleanup_bad_lots():
    """Remove lots with unknown addresses or unknown/missing zoning"""
    from app.core.database import get_async_session
    from sqlmodel import text as sql_text

    async with get_async_session() as session:
        # Find lot IDs to delete
        bad_lots = await session.execute(
            sql_text(
                "SELECT DISTINCT l.id, l.address, "
                "COALESCE(z.zoning_district, 'NO ZONING') as zone "
                "FROM lot l LEFT JOIN zoningdata z ON l.id = z.lot_id "
                "WHERE l.address LIKE '%Unknown%' "
                "OR z.zoning_district = 'UNKNOWN' "
                "OR z.lot_id IS NULL"
            )
        )
        rows = bad_lots.all()
        removed = []

        for row in rows:
            lot_id, address, zone = row[0], row[1], row[2]
            removed.append({"id": lot_id, "address": address, "zone": zone})
            await session.execute(
                sql_text("DELETE FROM lotscore WHERE lot_id = :id"), {"id": lot_id}
            )
            await session.execute(
                sql_text("DELETE FROM zoningdata WHERE lot_id = :id"), {"id": lot_id}
            )
            await session.execute(
                sql_text("DELETE FROM lot WHERE id = :id"), {"id": lot_id}
            )

        await session.commit()

    return {
        "removed_count": len(removed),
        "removed_lots": removed,
    }


@router.get("/tracker")
async def get_project_tracker():
    """Get full project tracker with phases, steps, and documents"""
    return {
        "project_name": "Brookhaven Veteran Bungalow Court",
        "description": "4-unit smart, off-grid tiny home bungalow court for veterans in Brookhaven, GA",
        "phases": PROJECT_PHASES,
        "total_steps": sum(len(p["steps"]) for p in PROJECT_PHASES),
        "companies": CONSTRUCTION_COMPANIES,
    }


@router.post("/tracker/{step_order}/update")
async def update_step_status(step_order: int, status: str = "completed"):
    """Update a project step status"""
    for phase in PROJECT_PHASES:
        for step in phase["steps"]:
            if step["order"] == step_order:
                step["status"] = status
                return {"updated": True, "step": step}
    return {"updated": False, "error": "Step not found"}


# --- LETTER GENERATOR ---


@router.get("/letter/{letter_type}")
async def generate_letter(
    letter_type: str,
    owner_name: str = "Keith Ransom",
    project_address: str = "Brookhaven, GA 30319",
    lot_address: str = "TBD — Lot Under Evaluation",
    units: int = 4,
    rent_per_unit: float = 1800,
):
    """Generate professional letters for contractors, agencies, and lenders"""

    rental_units = units - 1
    today = datetime.now().strftime("%B %d, %Y")
    project_desc = (
        f"a {units}-unit smart, off-grid tiny home bungalow court in {project_address}, "
        f"designed to house military veterans using HUD-VASH vouchers. Each unit will be "
        f"approximately 700 sq ft with smart home features (keyless entry, smart thermostat, "
        f"automated lighting, security cameras) and powered by a shared solar/wind/battery "
        f"power center providing near-zero utility costs."
    )

    letters = {
        "contractor": {
            "subject": "Request for Proposal — Veteran Bungalow Court Development",
            "body": f"""{today}

Dear [Company Name],

I am writing to request a proposal for the construction of {project_desc}

PROJECT SPECIFICATIONS:
• {units} tiny homes, each approximately 700 sq ft on permanent foundations
• Smart home package per unit: smart locks, thermostat (Nest/Ecobee), automated lighting, security cameras, voice assistant hub
• Prefab/modular construction preferred for cost efficiency
• Must meet City of Brookhaven RS-zone building codes
• Must meet VA appraisal standards (permanent foundation, full kitchen/bath, minimum 400 sq ft)
• Must meet HUD NSPIRE inspection standards for voucher housing

LOT DETAILS:
• Address: {lot_address}
• Zoning: RS-50 / RS-60 / RS-75 (single-family residential, tiny house by right)
• Target lot size: 8,000–15,000 sq ft

FINANCIAL STRUCTURE:
• VA Construction-to-Permanent loan (0% down payment)
• Energy Efficient Mortgage (EEM) add-on for power center
• Federal HOMES/HEAR rebates applied to construction costs
• Target construction budget: $75,000–$100,000 per unit (excluding land and power center)

REQUESTED IN YOUR PROPOSAL:
1. Fixed-price quote per unit (including smart home package)
2. Estimated construction timeline
3. Site preparation costs (foundations, utilities, driveways)
4. Warranty terms
5. Experience with multi-unit tiny home projects
6. Experience with VA-standard construction (if any)
7. References from similar projects

POWER CENTER (separate contractor — for coordination):
A shared off-grid power center (20kW solar, battery storage, hybrid wind turbine) will be installed by a separate solar contractor. Your construction must include electrical pre-wiring and conduit for interconnection.

TENANT PROFILE:
All rental units will be occupied by military veterans through the HUD-VASH voucher program, with rent guaranteed by the DeKalb County Housing Authority at fair market rate (${rent_per_unit:.0f}/month per unit).

I would appreciate a proposal within 30 days. Please do not hesitate to contact me for a site visit or further discussion.

Sincerely,
{owner_name}
Brookhaven Veteran Bungalow Court Project
""",
        },
        "solar": {
            "subject": "Request for Proposal — Off-Grid Power Center for Veteran Housing",
            "body": f"""{today}

Dear [Company Name],

I am requesting a proposal for a shared off-grid power center serving {project_desc}

POWER CENTER SPECIFICATIONS:
• 20kW solar array (ground mount or carport structure preferred)
• Battery storage system (2-day autonomy for 4 units, e.g., 2x Tesla Powerwall or equivalent)
• Hybrid wind turbine (supplemental generation)
• Inverter system with automatic grid failover
• Net metering interconnection with Georgia Power
• Monitoring system accessible via app

SITE DETAILS:
• Address: {lot_address}
• {units} tiny homes, approximately 700 sq ft each
• Estimated total consumption: 3,000–4,000 kWh/month across all units
• All units pre-wired for solar interconnection

FINANCIAL STRUCTURE:
• VA Energy Efficient Mortgage (EEM) — power center cost rolled into VA loan at 0% down
• Georgia 100% solar property tax exemption applies
• Federal HOMES/HEAR rebates may offset heat pump and electrical panel costs
• Target budget: $85,000–$100,000 for complete power center

REQUESTED IN YOUR PROPOSAL:
1. Fixed-price quote for complete power center (solar + battery + wind + installation)
2. Estimated energy production (kWh/year) and utility offset percentage
3. Net metering revenue estimate (Georgia Power)
4. System warranty terms
5. Maintenance plan and costs
6. Timeline from permitting to commissioning
7. Assistance with Georgia Power interconnection application
8. Experience with multi-unit residential installations

TENANT PROFILE:
This project houses military veterans through HUD-VASH. "All-inclusive utilities" (enabled by this power center) is a key tenant benefit and marketing differentiator.

I would appreciate a proposal within 30 days.

Sincerely,
{owner_name}
Brookhaven Veteran Bungalow Court Project
""",
        },
        "housing_authority": {
            "subject": "HUD-VASH Landlord Pre-Registration — Veteran Bungalow Court",
            "body": f"""{today}

DeKalb County Housing Authority
750 Commerce Drive, Suite 201
Decatur, GA 30030

RE: HUD-VASH Landlord Pre-Registration

Dear Housing Authority Administrator,

I am writing to pre-register as a HUD-VASH landlord for a planned veteran housing development in Brookhaven, GA.

PROJECT OVERVIEW:
I am developing {project_desc}

UNIT DETAILS:
• {rental_units} rental units available for HUD-VASH veterans (1 unit owner-occupied)
• Each unit: ~700 sq ft, 1 bedroom, 1 bath, full kitchen
• Smart home features: keyless entry, smart thermostat, automated lighting, security system
• Utilities included (solar/wind powered — $0 electric cost to tenant)
• New construction — will meet all HUD NSPIRE standards
• Proposed rent: ${rent_per_unit:.0f}/month per unit (all-inclusive)

DEVELOPMENT TIMELINE:
• Land acquisition: Pending (evaluating RS-zoned lots in Brookhaven)
• Construction: Estimated 6–9 months after land closing
• Target occupancy: Within 12–18 months
• Financing: VA Construction-to-Permanent loan with EEM

MY REQUEST:
1. Pre-register me in your HUD-VASH landlord database
2. Confirm the current fair market rent for 1BR units in Brookhaven/DeKalb County
3. Provide any landlord orientation materials or upcoming information sessions
4. Connect me with a HUD-VASH case manager who can advise on property requirements
5. Advise on the NSPIRE inspection scheduling process for new construction

I am also interested in the SSVF landlord incentive program and would appreciate a referral to the local SSVF grantee.

I am a veteran committed to providing quality housing for fellow veterans. I look forward to partnering with your office.

Sincerely,
{owner_name}
Brookhaven Veteran Bungalow Court Project
""",
        },
        "va_lender": {
            "subject": "VA Construction-to-Permanent Loan with EEM — Veteran Bungalow Court",
            "body": f"""{today}

Dear [Loan Officer Name],

I am requesting information about a VA Construction-to-Permanent loan with an Energy Efficient Mortgage (EEM) add-on for a veteran housing development.

PROJECT OVERVIEW:
{project_desc}

LOAN REQUIREMENTS:
• VA Construction-to-Permanent loan (single close preferred)
• $0 down payment (VA benefit)
• Energy Efficient Mortgage (EEM) add-on to finance:
  - 20kW solar array ($40,000)
  - Battery storage system ($25,000)
  - Hybrid wind turbine ($12,000)
  - Installation and wiring ($8,000)
  - Total EEM portion: ~$85,000

ESTIMATED PROJECT COSTS:
• Land acquisition: ~${int(140000):,}
• Construction (4 units + smart home): ~${int(332000):,}
• Power center (solar/battery/wind): ~$85,000
• Site prep and permits: ~$45,000
• Contingency (10%): ~$60,000
• GROSS TOTAL: ~$662,000
• Less HOMES/HEAR rebates: -$88,000
• NET LOAN AMOUNT: ~$574,000

INCOME PROJECTION:
• {rental_units} units rented to veterans via HUD-VASH at ${rent_per_unit:.0f}/month
• Rent guaranteed by DeKalb County Housing Authority (PHA)
• Near-zero vacancy rate with government vouchers
• Estimated DSCR: 1.3x–1.5x

I NEED TO UNDERSTAND:
1. Do you offer VA construction-to-permanent loans?
2. Can the EEM cover the full power center cost (~$85K)?
3. What is the maximum loan amount I qualify for?
4. Can HUD-VASH rental income be used to qualify?
5. What documentation do you need from me?
6. What is the typical timeline from application to closing?

I have my VA Certificate of Eligibility and can provide it upon request.

Sincerely,
{owner_name}
Brookhaven Veteran Bungalow Court Project
""",
        },
    }

    if letter_type not in letters:
        return JSONResponse(
            status_code=400,
            content={
                "error": f"Unknown letter type: {letter_type}",
                "available_types": list(letters.keys()),
            },
        )

    letter = letters[letter_type]
    return {
        "letter_type": letter_type,
        "subject": letter["subject"],
        "body": letter["body"],
        "instructions": f"Replace bracketed placeholders (e.g., [Company Name]) before sending.",
        "companies": (
            [
                c
                for c in CONSTRUCTION_COMPANIES
                if (letter_type == "contractor" and c["type"] == "tiny_home_builder")
                or (letter_type == "solar" and c["type"] == "solar_installer")
            ]
            if letter_type in ("contractor", "solar")
            else []
        ),
    }


@router.get("/letters")
async def list_letter_types():
    """List all available letter templates"""
    return {
        "available_letters": [
            {
                "type": "contractor",
                "description": "RFP to tiny home builders",
                "send_to": "Tiny home construction companies",
            },
            {
                "type": "solar",
                "description": "RFP to solar/energy installers",
                "send_to": "Solar and off-grid energy companies",
            },
            {
                "type": "housing_authority",
                "description": "HUD-VASH landlord pre-registration",
                "send_to": "DeKalb County Housing Authority",
            },
            {
                "type": "va_lender",
                "description": "VA construction loan inquiry with EEM",
                "send_to": "VA-approved lenders",
            },
            {
                "type": "realtor",
                "description": "Land search engagement with exact criteria",
                "send_to": "Realtors with land/development experience",
            },
            {
                "type": "design_build",
                "description": "End-to-end turnkey project delivery",
                "send_to": "Design-build firms and general contractors",
            },
            {
                "type": "capital",
                "description": "Capital advisory for veteran developer",
                "send_to": "Veteran-focused capital advisors",
            },
        ],
        "companies": CONSTRUCTION_COMPANIES,
    }


@router.get("/package/{company_type}")
async def generate_project_package(
    company_type: str,
    owner_name: str = "Keith Ransom",
    owner_email: str = "",
    owner_phone: str = "",
    lot_id: int = None,
    rent_per_unit: float = 1950,
):
    """
    Generate a complete project hand-off package for a specific company type.
    Includes cover letter, full financial analysis, project specs, timeline,
    document checklist, and all relevant details so the company can immediately
    assign their team.

    company_type: contractor, solar, housing_authority, va_lender
    """
    today = datetime.now().strftime("%B %d, %Y")
    rental_units = 3
    units = 4

    # Get lot-specific financials if a lot is specified
    lot_info = None
    financials = None
    if lot_id:
        from app.core.database import get_async_session
        from sqlmodel import select
        from sqlalchemy.orm import selectinload
        from app.models import Lot

        async with get_async_session() as session:
            query = (
                select(Lot)
                .options(selectinload(Lot.scores), selectinload(Lot.zoning_data))
                .where(Lot.id == lot_id)
            )
            result = await session.execute(query)
            lot = result.scalars().first()
            if lot:
                latest_score = (
                    max(lot.scores, key=lambda s: s.created_at) if lot.scores else None
                )
                zoning = lot.zoning_data[0] if lot.zoning_data else None
                lot_info = {
                    "address": lot.address,
                    "price": lot.price,
                    "acres": lot.acres,
                    "zoning": zoning.zoning_district if zoning else "TBD",
                    "parcel_id": zoning.parcel_id if zoning else "TBD",
                    "lot_area_sqft": zoning.lot_area_sqft if zoning else None,
                    "overlay": zoning.overlay_district if zoning else None,
                    "score": latest_score.total_score if latest_score else 0,
                }
                financials = build_financial_analysis(
                    land_cost=lot.price,
                    rent_per_unit=rent_per_unit,
                    lot_address=lot.address,
                    lot_zoning=zoning.zoning_district if zoning else "TBD",
                    lot_acres=lot.acres,
                    lot_parcel_id=zoning.parcel_id if zoning else "TBD",
                    lot_score=latest_score.total_score if latest_score else 0,
                    lot_id=lot.id,
                )

    if not financials:
        financials = build_financial_analysis(rent_per_unit=rent_per_unit)

    lot_addr = lot_info["address"] if lot_info else "TBD — Lot Under Evaluation"
    lot_zone = lot_info["zoning"] if lot_info else "RS-50 / RS-60 / RS-75 (target)"
    lot_price = f"${lot_info['price']:,}" if lot_info else "~$140,000 (estimated)"
    lot_acres_str = f"{lot_info['acres']} acres" if lot_info else "~0.2 acres (target)"
    lot_parcel = lot_info["parcel_id"] if lot_info else "TBD"

    inv = financials["investment_breakdown"]
    mo = financials["monthly_expense_breakdown"]
    inc = financials["monthly_income_breakdown"]
    prof = financials["profitability_analysis"]

    # --- Build the full project document ---
    project_doc = f"""{'='*70}
BROOKHAVEN VETERAN BUNGALOW COURT — PROJECT PACKAGE
Prepared by: {owner_name}
Date: {today}
{'='*70}

EXECUTIVE SUMMARY
─────────────────
This document contains all information needed to evaluate and bid on
a 4-unit smart, off-grid tiny home bungalow court in Brookhaven, GA.
The development will house military veterans using HUD-VASH vouchers
(government-guaranteed rent). The project is financed through a VA
Construction-to-Permanent loan with $0 down payment.

All rental income is guaranteed by the federal HUD-VASH program through
the DeKalb County Housing Authority. The owner will occupy unit #4.

OWNER / DEVELOPER
─────────────────
Name:          {owner_name}
Email:         {owner_email or '[To be provided]'}
Phone:         {owner_phone or '[To be provided]'}
VA Status:     Veteran (VA loan eligible)

{'='*70}
SECTION 1: LOT DETAILS
{'='*70}
Address:       {lot_addr}
Zoning:        {lot_zone}
Parcel ID:     {lot_parcel}
Lot Size:      {lot_acres_str}
Purchase Price:{lot_price}
Lot Score:     {lot_info['score'] if lot_info else 'N/A'}/100

Zoning Notes:
• RS-50/RS-60/RS-75 zones allow single-family tiny homes BY RIGHT
• No zoning variance or special permit required
• No zoning meeting needed
• Permanent foundation required (planned)

{'='*70}
SECTION 2: DEVELOPMENT SPECIFICATIONS
{'='*70}

UNIT SPECIFICATIONS (x4 identical units):
• Size:            ~700 sq ft per unit (≤800 sq ft tiny house standard)
• Bedrooms:        1 bedroom, 1 bathroom, full kitchen, living area
• Foundation:      Permanent (slab or pier — meets VA requirements)
• Construction:    Prefab/modular preferred for cost efficiency
• Compliance:      Must meet VA appraisal + HUD NSPIRE standards

SMART HOME PACKAGE (per unit):
• Smart locks with keyless entry (PIN + app)
• Smart thermostat (Nest or Ecobee)
• Automated lighting with scenes/schedules
• Security cameras (exterior) + video doorbell
• Voice assistant hub (Alexa or Google Home)
• Centralized app control for all systems
• Smart smoke/CO detectors
• Cost estimate: $8,000 per unit ($32,000 total)

OFF-GRID POWER CENTER (shared, 4 units):
• 20kW solar array (ground mount or carport structure)
• Battery storage: 2-day autonomy for all 4 units
  (e.g., 2x Tesla Powerwall or equivalent ~27 kWh)
• Hybrid wind turbine (supplemental generation)
• Inverter system with automatic grid failover
• Net metering interconnection with Georgia Power
• Monitoring dashboard accessible via app
• Estimated production: 25,000-30,000 kWh/year
• Cost estimate: $85,000 total installed
• Result: Near-zero utility costs for all units

SITE REQUIREMENTS:
• Foundations for 4 units with proper spacing
• Shared driveway / parking (6+ spaces)
• Utility connections: water, sewer, gas (if needed)
• Electrical pre-wiring for solar interconnection per unit
• Landscaping and grading
• Cost estimate: $30,000 site prep + $15,000 permits

{'='*70}
SECTION 3: FINANCIAL ANALYSIS
{'='*70}

INVESTMENT BREAKDOWN:
  Land acquisition:          {lot_price}
  Construction (4 units):    ${inv['construction']['construction_subtotal']:,}
    - Prefab homes (4x):     ${inv['construction']['prefab_tiny_homes']['total']:,}
    - Smart home pkg (4x):   ${inv['construction']['smart_home_packages']['total']:,}
  Power center:              ${inv['power_center']['power_center_subtotal']:,}
    - Solar array (20kW):    ${inv['power_center']['solar_array_20kw']:,}
    - Battery storage:       ${inv['power_center']['battery_storage']:,}
    - Wind turbine:          ${inv['power_center']['wind_turbine_hybrid']:,}
    - Installation:          ${inv['power_center']['installation_and_wiring']:,}
  Site preparation:          ${inv['other_costs']['site_preparation']:,}
  Permits & fees:            ${inv['other_costs']['permits_and_fees']:,}
  Contingency (10%):         ${inv['other_costs']['contingency_10_pct']:,}
                             ──────────
  GROSS PROJECT COST:        ${inv['gross_project_cost']:,}

  Less federal rebates:
    HOMES rebate (4x$8K):    ${inv['grants_and_rebates_applied']['federal_homes_rebate']['total']:,}
    HEAR rebate (4x$14K):    ${inv['grants_and_rebates_applied']['federal_hear_rebate']['total']:,}
                             ──────────
  NET PROJECT COST:          ${inv['net_project_cost_after_rebates']:,}
  VA LOAN AMOUNT:            ${inv['va_loan_amount']:,}
  DOWN PAYMENT:              $0 (VA benefit)

MONTHLY EXPENSES:
  Mortgage (P&I):            ${mo['mortgage_principal_and_interest']['monthly']:,.2f}
    ({mo['mortgage_principal_and_interest']['note']})
  Property tax:              ${mo['property_tax']['monthly']:,.2f}
    ({mo['property_tax']['note']})
  Insurance:                 ${mo['insurance']['monthly']:,.2f}
  Maintenance reserve:       ${mo['maintenance_reserve']['monthly']:,.2f}
  Utilities:                 ${mo['utilities']['monthly']:,.2f}
    ({mo['utilities']['note']})
                             ──────────
  TOTAL MONTHLY EXPENSES:    ${mo['total_monthly_expenses']:,.2f}
  TOTAL ANNUAL EXPENSES:     ${mo['total_annual_expenses']:,.2f}

MONTHLY INCOME (HUD-VASH GUARANTEED):
  Rent ({inc['gross_rental_income']['rental_units']} units x ${inc['gross_rental_income']['per_unit']:,}):      ${inc['gross_rental_income']['monthly']:,.2f}
  Vacancy loss ({inc['vacancy_loss']['rate_pct']}%):         -${inc['vacancy_loss']['monthly']:,.2f}
    ({inc['vacancy_loss']['note']})
                             ──────────
  EFFECTIVE GROSS INCOME:    ${inc['effective_gross_income']['monthly']:,.2f}/mo
                             ${inc['effective_gross_income']['annual']:,.2f}/yr

PROFITABILITY:
  Net Operating Income:      ${prof['net_operating_income_noi']['monthly']:,.2f}/mo  (${prof['net_operating_income_noi']['annual']:,.2f}/yr)
  Net Cash Flow:             ${prof['net_cash_flow_after_debt_service']['monthly']:,.2f}/mo  (${prof['net_cash_flow_after_debt_service']['annual']:,.2f}/yr)
  DSCR:                      {prof['debt_service_coverage_ratio']['dscr']}x (lenders require ≥1.25x)
  Cap Rate:                  {prof['cap_rate']['rate_pct']}%
  Break-even Occupancy:      {prof['break_even_occupancy']['rate_pct']}%

5-YEAR EQUITY PROJECTION:
"""
    for y in financials["five_year_projection"]:
        project_doc += f"  Year {y['year']}: Value ${y['property_value']:,}  |  Equity ${y['equity']:,}  |  Loan ${y['loan_balance']:,}\n"

    project_doc += f"""
{'='*70}
SECTION 4: FINANCING STRUCTURE
{'='*70}
• VA Construction-to-Permanent Loan (single close)
• 0% down payment (VA benefit)
• Energy Efficient Mortgage (EEM) add-on covers $85K power center
• Loan amount: ${inv['va_loan_amount']:,}
• Interest rate: 6.5% fixed (estimate — subject to market)
• Term: 30 years
• Monthly P&I: ${mo['mortgage_principal_and_interest']['monthly']:,.2f}

GRANTS & SUBSIDIES APPLIED:
• Federal HOMES Rebate: $32,000 (energy efficiency, applied pre-construction)
• Federal HEAR Rebate: $56,000 (heat pumps, electrical, insulation)
• GA Solar Property Tax Exemption: 100% on $85K power center (saves ~$850/yr)
• SSVF Landlord Incentive: ~${int(rent_per_unit * 2 * 3):,} one-time (2 months rent x 3 veterans)
• HUD-VASH Vouchers: Government-guaranteed rent (near-zero vacancy)

{'='*70}
SECTION 5: TENANT PROGRAM — HUD-VASH
{'='*70}
• All 3 rental units reserved for military veterans
• Rent paid directly by DeKalb County Housing Authority (not by tenant)
• Fair market rate: ${rent_per_unit:,.0f}/mo per unit (all-inclusive, utilities included)
• VA case managers provide tenant support and lease compliance
• Near-zero vacancy — government matches veterans to available units
• SSVF program provides landlord incentive payments

Contact for HUD-VASH:
  DeKalb County Housing Authority
  750 Commerce Drive, Suite 201, Decatur, GA 30030
  Phone: (404) 270-2500
  Web: https://www.dekalbhousing.org

{'='*70}
SECTION 6: PROJECT TIMELINE
{'='*70}
"""
    phase_timelines = {
        1: "Month 1-2",
        2: "Month 2-4",
        3: "Month 4-6",
        4: "Month 6-12",
        5: "Month 12-14",
    }
    for phase in PROJECT_PHASES:
        timeline = phase_timelines.get(phase["phase"], "TBD")
        project_doc += f"\nPHASE {phase['phase']}: {phase['name']} ({timeline})\n"
        for step in phase["steps"]:
            project_doc += f"  {step['order']:2d}. {step['task']}\n"
            project_doc += f"      Document: {step['document']}\n"
            project_doc += f"      Agency: {step['agency']}\n"
            if step.get("notes"):
                project_doc += f"      Note: {step['notes']}\n"

    project_doc += f"""
{'='*70}
SECTION 7: COMPANIES & CONTACTS
{'='*70}

TINY HOME BUILDERS (Georgia):
"""
    for c in CONSTRUCTION_COMPANIES:
        if c["type"] == "tiny_home_builder":
            project_doc += f"  • {c['name']} — {c['location']}\n"
            project_doc += f"    {c['specialty']}\n"
            project_doc += f"    Web: {c['website']}\n\n"

    project_doc += "SOLAR / OFF-GRID INSTALLERS (Georgia):\n"
    for c in CONSTRUCTION_COMPANIES:
        if c["type"] == "solar_installer":
            project_doc += f"  • {c['name']} — {c['location']}\n"
            project_doc += f"    {c['specialty']}\n"
            project_doc += f"    Web: {c['website']}\n\n"

    project_doc += f"""
{'='*70}
SECTION 8: RISK MITIGATION
{'='*70}
"""
    for key, value in financials["risk_mitigation_for_lender"].items():
        label = key.replace("_", " ").upper()
        project_doc += f"• {label}:\n  {value}\n\n"

    project_doc += f"""{'='*70}
SECTION 9: ACTION REQUESTED
{'='*70}
"""
    if company_type == "contractor":
        project_doc += """Please provide:
1. Fixed-price quote per unit (including smart home package)
2. Estimated construction timeline (from permit to CO)
3. Site preparation costs (foundations, utilities, driveways)
4. Warranty terms and post-construction support
5. Experience with multi-unit tiny home projects
6. Experience with VA-standard construction (if any)
7. References from similar projects
8. Coordination plan with solar installer for electrical pre-wiring

Please submit your proposal within 30 days.
"""
    elif company_type == "solar":
        project_doc += """Please provide:
1. Fixed-price quote for complete power center
   (solar array + battery storage + wind turbine + installation)
2. Estimated energy production (kWh/year) and utility offset %
3. Net metering revenue estimate (Georgia Power)
4. System warranty and maintenance plan
5. Timeline from permitting to commissioning
6. Assistance with Georgia Power interconnection application
7. Experience with multi-unit residential installations
8. Coordination plan with construction contractor

Please submit your proposal within 30 days.
"""
    elif company_type == "housing_authority":
        project_doc += """I am requesting:
1. Pre-registration in the HUD-VASH landlord database
2. Confirmation of fair market rent for 1BR in Brookhaven/DeKalb
3. Landlord orientation materials or upcoming sessions
4. Contact with a HUD-VASH case manager for property guidance
5. NSPIRE inspection scheduling process for new construction
6. Referral to local SSVF grantee for landlord incentives
"""
    elif company_type == "va_lender":
        project_doc += """I need to understand:
1. Do you offer VA construction-to-permanent loans?
2. Can the EEM cover the full power center cost (~$85K)?
3. Maximum loan amount I qualify for
4. Can HUD-VASH rental income be used to qualify?
5. Required documentation
6. Timeline from application to closing
7. Experience with multi-unit VA construction loans

I have my VA Certificate of Eligibility available upon request.
"""
    elif company_type == "design_build":
        project_doc += f"""I am seeking a design-build firm to handle this project end-to-end.
This includes architectural design, permitting, construction, and commissioning
of all 4 units plus the off-grid power center.

SCOPE OF WORK — FULL TURNKEY DELIVERY:
1. Site planning and architectural design (4 x 700 sq ft tiny homes)
2. City of Brookhaven permitting (building, electrical, plumbing)
3. Site preparation (grading, foundations, utilities, driveways)
4. Construction of 4 tiny homes on permanent foundations
5. Smart home system installation in all units
6. Coordination with solar installer for power center integration
   (or provide solar/battery/wind installation in-house if capable)
7. Landscaping and final site work
8. All inspections through Certificate of Occupancy
9. HUD NSPIRE compliance verification (units must pass for voucher tenants)

DELIVERABLES:
1. Complete design package (architectural drawings, site plan, engineering)
2. Fixed-price contract for entire project (design through CO)
3. Project timeline with milestones
4. Single point of contact / project manager
5. Warranty terms (structural, mechanical, smart home systems)
6. Experience with similar cottage court / tiny home community projects
7. References from completed multi-unit projects
8. VA appraisal coordination (property must appraise for loan value)

KEY REQUIREMENTS:
• Must meet VA construction standards (permanent foundation, full kitchen/bath)
• Must meet HUD NSPIRE inspection standards
• Must comply with Brookhaven RS-zone building codes
• Smart home package required in every unit
• Electrical pre-wiring for solar power center interconnection
• Target construction budget: $430,000-$500,000 (excluding land)
• Target timeline: 6-9 months from permit to CO

ADVANTAGE OF END-TO-END:
I prefer a single firm handling the entire build to eliminate coordination
gaps between architect, GC, and subcontractors. If your firm cannot handle
the solar/power center component, please indicate and I will engage a
separate solar contractor for that scope.

Please submit your proposal within 30 days.
"""
    elif company_type == "capital":
        project_doc += f"""I am a veteran developer seeking capital advisory services for this project.

CAPITAL NEEDS:
• VA Construction-to-Permanent loan placement ($574K-$662K)
• Energy Efficient Mortgage (EEM) add-on for $85K power center
• Guidance on stacking federal/state grants with VA financing
• Connection to VA-approved lenders experienced with construction loans
• Advice on using HUD-VASH rental income for loan qualification

UNIQUE ASPECTS:
• I am a veteran using VA loan benefits ($0 down)
• All rental income is government-guaranteed (HUD-VASH)
• $88K in federal rebates (HOMES + HEAR) offset project cost
• DSCR of 1.58x exceeds standard lender requirements
• This is a veteran housing veterans — mission-aligned investment

I would appreciate a consultation to discuss:
1. Optimal financing structure for this project
2. Lender introductions (VA construction-perm specialists)
3. Grant stacking strategy and timing
4. Any additional capital sources for veteran housing development
"""
    elif company_type == "realtor":
        project_doc += f"""I am seeking a realtor experienced with land/lot acquisition for
small residential development. Here is exactly what I need:

LOT SEARCH CRITERIA:
1. Location: Brookhaven, GA (City of Brookhaven jurisdiction)
2. Zoning: MUST be RS-50, RS-60, RS-75, or RSA
   (These zones allow tiny homes by right — no variance needed)
3. Lot size: Minimum 8,000 sq ft (0.18 acres), preferred 10,000+ sq ft
4. Price range: $100,000 — $200,000
5. Utilities: Municipal water and sewer at street (or within 100 ft)
6. Topography: Relatively flat, minimal grading needed
7. No HOA restrictions prohibiting multi-unit or tiny homes
8. No flood zone (Zone X preferred)
9. Clear title, no liens or encumbrances

DISQUALIFYING FACTORS (do not present lots with these):
• Any zoning other than RS-50, RS-60, RS-75, or RSA
• Lots in overlay districts that restrict multi-unit (verify first)
• Lots requiring rezoning or variances for 4-unit tiny home development
• HOA-restricted communities
• Lots with easements that reduce buildable area below 6,000 sq ft
• Steep grade requiring significant grading costs

PURCHASE STRUCTURE:
• VA Construction-to-Permanent loan (single close, $0 down)
• Offer will include contingencies for:
  - VA appraisal
  - Zoning verification (city confirmation letter)
  - Soil/perc test
  - Survey
  - 30-day due diligence period
• Financing is pre-arranged — this is not a speculative inquiry

WHAT I NEED FROM YOU:
1. Identify 3-5 lots meeting the above criteria
2. For each lot, provide:
   - MLS listing or FSBO details
   - Confirmed zoning district (verify with City of Brookhaven)
   - Parcel ID and lot dimensions
   - Utility availability confirmation
   - Any known restrictions, easements, or HOA rules
   - Comparable recent sales in the area
3. Coordinate with my VA lender on the purchase contract
4. Represent my interests through closing

COMPENSATION:
Standard buyer's agent commission. My VA loan covers all closing costs.

TIMELINE:
I am ready to move immediately upon lot identification. The full project
(land acquisition through construction) is targeted for 12-14 months.

This is a fully funded, pre-planned project — not an exploratory inquiry.
All specifications, financing, and tenant arrangements are in place.
I need a realtor who can execute efficiently.
"""

    project_doc += f"""
{'='*70}
Prepared by the Brookhaven Veteran Bungalow Court Lot Finder System
{today}
{'='*70}
"""

    # Determine which companies this package should go to
    target_companies = []
    if company_type == "contractor":
        target_companies = [
            c for c in CONSTRUCTION_COMPANIES if c["type"] == "tiny_home_builder"
        ]
    elif company_type == "solar":
        target_companies = [
            c for c in CONSTRUCTION_COMPANIES if c["type"] == "solar_installer"
        ]
    elif company_type == "housing_authority":
        target_companies = [
            {
                "name": "DeKalb County Housing Authority",
                "location": "Decatur, GA",
                "specialty": "HUD-VASH voucher administration",
                "website": "https://www.dekalbhousing.org",
            }
        ]
    elif company_type == "va_lender":
        target_companies = [
            {
                "name": "Navy Federal Credit Union",
                "website": "https://www.navyfederal.org",
                "specialty": "VA loans, multi-unit",
            },
            {
                "name": "Veterans United Home Loans",
                "website": "https://www.veteransunited.com",
                "specialty": "VA loan specialist",
            },
            {
                "name": "PennyMac Loan Services",
                "website": "https://www.pennymac.com",
                "specialty": "VA construction loans",
            },
        ]
    elif company_type == "realtor":
        target_companies = [c for c in CONSTRUCTION_COMPANIES if c["type"] == "realtor"]
    elif company_type == "design_build":
        target_companies = [
            c
            for c in CONSTRUCTION_COMPANIES
            if c["type"] in ("design_build", "general_contractor")
        ]
    elif company_type == "capital":
        target_companies = [
            c for c in CONSTRUCTION_COMPANIES if c["type"] == "capital_advisor"
        ]

    return {
        "package_type": company_type,
        "generated": today,
        "owner": owner_name,
        "send_to": target_companies,
        "document": project_doc,
        "financial_data": financials,
        "project_tracker": PROJECT_PHASES,
        "instructions": (
            "This document contains everything needed for the receiving company "
            "to evaluate and bid on the project. Print or email the 'document' field "
            "as the main package. The 'financial_data' field contains the structured "
            "data for integration into their systems."
        ),
    }
