"""
Enhanced API endpoints for bungalow court development analysis and lender matching
"""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    BackgroundTasks,
    Request,
    Path,
)
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select, and_, desc, func
from typing import List, Optional, Dict
import logging
from datetime import datetime, timedelta
import time
import asyncio

from app.core.database import get_session_dependency
from app.models import (
    Lot,
    BungalowCourtAnalysis,
    BungalowCourtAnalysisCreate,
    BungalowCourtAnalysisRead,
    BungalowCourtWithDetails,
    VALoanEligibility,
    VALoanEligibilityCreate,
    Lender,
    LenderCreate,
    LenderUpdate,
    LenderRead,
    LenderMatch,
    LenderMatchRead,
    ApplicationTracker,
    ApplicationTrackerCreate,
    ApplicationTrackerUpdate,
    ApplicationTrackerRead,
    DevelopmentType,
    ApplicationStatus,
    LenderType,
    LotWithBungalowAnalysis,
)
from app.models.bungalow_court import (
    FinancialAnalysisRequest,
    FinancialAnalysisResponse,
    ZoningComplianceRequest,
    ZoningComplianceResponse,
    LenderSearchFilters,
)
from app.services.bungalow_rules_engine import enhanced_rules_engine
from app.services.lender_service import lender_service
from app.services.arcgis_client import gis_client
from app.services.email_service import notification_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/bungalow", tags=["Bungalow Court"])


def get_correlation_id(request: Request) -> str:
    """Get correlation ID from request"""
    return getattr(request.state, "correlation_id", "N/A")


@router.get("/lenders_simple", tags=["Lenders"])
async def get_lenders_simple(
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Get simplified lender list for frontend"""
    correlation_id = get_correlation_id(http_request)

    try:
        # Return sample lenders for now since the full lender system might not be populated
        sample_lenders = [
            {
                "id": 1,
                "name": "Navy Federal Credit Union",
                "lender_type": "CREDIT_UNION",
                "supports_va_loans": True,
                "supports_multi_unit": True,
                "current_interest_rate": 6.25,
                "min_credit_score": 620,
                "specializes_tiny_house": False,
                "specializes_multi_unit": True,
                "notes": "Excellent VA loan rates and multi-unit expertise",
                "contact_email": "mortgage@navyfederal.org",
                "website_url": "https://www.navyfederal.org",
                "rating": 4.5,
            },
            {
                "id": 2,
                "name": "Veterans United Home Loans",
                "lender_type": "MORTGAGE_BROKER",
                "supports_va_loans": True,
                "supports_multi_unit": True,
                "current_interest_rate": 6.50,
                "min_credit_score": 580,
                "specializes_tiny_house": True,
                "specializes_multi_unit": True,
                "notes": "Specializes in VA loans, including tiny homes and multi-unit properties",
                "contact_email": "info@vu.com",
                "website_url": "https://www.veteransunited.com",
                "rating": 4.7,
            },
            {
                "id": 3,
                "name": "Quicken Loans Rocket Mortgage",
                "lender_type": "ONLINE",
                "supports_va_loans": True,
                "supports_multi_unit": False,
                "current_interest_rate": 6.75,
                "min_credit_score": 620,
                "specializes_tiny_house": True,
                "specializes_multi_unit": False,
                "notes": "Fast online processing, good for tiny homes",
                "contact_email": "support@quickenloans.com",
                "website_url": "https://www.rocketmortgage.com",
                "rating": 4.2,
            },
            {
                "id": 4,
                "name": "PennyMac Loan Services",
                "lender_type": "MORTGAGE_BROKER",
                "supports_va_loans": True,
                "supports_multi_unit": True,
                "current_interest_rate": 6.40,
                "min_credit_score": 600,
                "specializes_tiny_house": False,
                "specializes_multi_unit": True,
                "notes": "Good multi-unit financing options",
                "contact_email": "info@pennymac.com",
                "website_url": "https://www.pennymac.com",
                "rating": 4.0,
            },
            {
                "id": 5,
                "name": "SunTrust (now Truist) Bank",
                "lender_type": "BANK",
                "supports_va_loans": True,
                "supports_multi_unit": True,
                "current_interest_rate": 6.60,
                "min_credit_score": 640,
                "specializes_tiny_house": False,
                "specializes_multi_unit": True,
                "notes": "Strong Georgia presence, good for local development",
                "contact_email": "mortgage@truist.com",
                "website_url": "https://www.truist.com",
                "rating": 4.3,
            },
        ]

        return sample_lenders

    except Exception as e:
        logger.error(
            f"Error getting lenders: {e}", extra={"correlation_id": correlation_id}
        )
        raise HTTPException(status_code=500, detail="Failed to retrieve lenders")


@router.post("/analyze_lot_simple", tags=["Analysis"])
async def analyze_lot_simple(
    address: str,
    purchase_price: float,
    lot_acres: float,
    unit_count: int = 4,
    expected_monthly_rent: float = 1200,
    down_payment_percent: float = 10,
    interest_rate: float = 6.5,
    loan_term_years: int = 30,
    construction_cost: float = 0,
    other_costs: float = 0,
    owner_occupied: bool = True,
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Simplified bungalow court analysis endpoint for frontend"""
    correlation_id = get_correlation_id(http_request)

    try:
        logger.info(
            f"Starting simplified bungalow analysis for {address}",
            extra={"correlation_id": correlation_id},
        )

        # Create basic financial calculations
        total_investment = purchase_price + construction_cost + other_costs
        down_payment_amount = total_investment * (down_payment_percent / 100)
        loan_amount = total_investment - down_payment_amount

        # Calculate monthly payment
        monthly_rate = (interest_rate / 100) / 12
        num_payments = loan_term_years * 12

        if monthly_rate > 0:
            monthly_payment = (
                loan_amount
                * (monthly_rate * (1 + monthly_rate) ** num_payments)
                / ((1 + monthly_rate) ** num_payments - 1)
            )
        else:
            monthly_payment = loan_amount / num_payments

        # Calculate cash flow
        gross_monthly_rent = expected_monthly_rent * unit_count
        net_monthly_rent = gross_monthly_rent * 0.75  # Assume 75% for expenses
        monthly_cash_flow = net_monthly_rent - monthly_payment

        # Calculate ratios
        annual_noi = net_monthly_rent * 12
        annual_debt_service = monthly_payment * 12
        dscr = annual_noi / annual_debt_service if annual_debt_service > 0 else 0
        cash_on_cash_return = (
            (monthly_cash_flow * 12) / down_payment_amount * 100
            if down_payment_amount > 0
            else 0
        )

        # Basic zoning compliance (simplified)
        zoning_compliant = unit_count <= 6  # Basic rule

        # VA loan eligibility (simplified)
        va_eligible = owner_occupied and unit_count <= 4 and dscr >= 1.0

        response = {
            "analysis_summary": {
                "address": address,
                "total_investment": total_investment,
                "monthly_cash_flow": monthly_cash_flow,
                "dscr": dscr,
                "cash_on_cash_return": cash_on_cash_return,
                "va_eligible": va_eligible,
                "zoning_compliant": zoning_compliant,
            },
            "financial_details": {
                "purchase_price": purchase_price,
                "construction_cost": construction_cost,
                "other_costs": other_costs,
                "total_investment": total_investment,
                "down_payment": down_payment_amount,
                "loan_amount": loan_amount,
                "monthly_payment": monthly_payment,
                "gross_monthly_rent": gross_monthly_rent,
                "net_monthly_rent": net_monthly_rent,
                "annual_noi": annual_noi,
            },
            "development_details": {
                "unit_count": unit_count,
                "expected_monthly_rent": expected_monthly_rent,
                "lot_acres": lot_acres,
                "owner_occupied": owner_occupied,
            },
            "compliance": {
                "zoning_compliant": zoning_compliant,
                "va_eligible": va_eligible,
                "notes": [
                    "This is a simplified analysis",
                    "Professional consultation recommended",
                    "Actual zoning verification required",
                ],
            },
        }

        return response

    except Exception as e:
        logger.error(
            f"Error in simplified bungalow analysis: {e}",
            extra={"correlation_id": correlation_id},
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Analysis failed",
                "message": str(e),
                "correlation_id": correlation_id,
            },
        )


@router.post("/analyze_lot", response_model=BungalowCourtWithDetails, tags=["Analysis"])
async def analyze_lot_for_bungalow_court(
    request: FinancialAnalysisRequest,
    http_request: Request,
    session: AsyncSession = Depends(get_session_dependency),
):
    """
    Comprehensive analysis of a lot for bungalow court development
    """
    correlation_id = get_correlation_id(http_request)

    try:
        logger.info(
            f"Starting bungalow court analysis for lot {request.lot_id}",
            extra={"correlation_id": correlation_id},
        )

        # Get lot and zoning data
        lot_query = (
            select(Lot)
            .options(selectinload(Lot.zoning_data))
            .where(Lot.id == request.lot_id)
        )

        lot_result = await session.execute(lot_query)
        lot = lot_result.first()

        if not lot:
            raise HTTPException(status_code=404, detail="Lot not found")

        # Get latest zoning data
        zoning_data = None
        if lot.zoning_data:
            zoning_data = max(lot.zoning_data, key=lambda z: z.created_at)
        elif lot.lat and lot.lon:
            # Get zoning data if not available
            try:
                zoning_info = await asyncio.wait_for(
                    gis_client.get_zoning_by_coordinates(lot.lat, lot.lon), timeout=30
                )

                if zoning_info:
                    from app.models import ZoningData

                    zoning_data = ZoningData(
                        lot_id=lot.id,
                        zoning_district=zoning_info.zoning_district,
                        overlay_district=zoning_info.overlay_district,
                        lot_area_sqft=zoning_info.lot_area_sqft,
                        parcel_id=zoning_info.parcel_id,
                        raw_response=(
                            str(zoning_info.raw_data) if zoning_info.raw_data else "{}"
                        ),
                    )
                    session.add(zoning_data)
                    await session.commit()

            except asyncio.TimeoutError:
                logger.warning(
                    "ArcGIS query timed out", extra={"correlation_id": correlation_id}
                )

        # Run bungalow court analysis
        scoring_result = (
            await enhanced_rules_engine.evaluate_bungalow_court_development(
                lot, zoning_data, request
            )
        )

        # Create financial analysis response
        financial_analysis = FinancialAnalysisResponse(
            total_development_cost=scoring_result.estimated_total_cost,
            cost_breakdown=scoring_result.development_cost_breakdown,
            monthly_gross_rental_income=request.unit_count
            * request.expected_monthly_rent_per_unit,
            monthly_net_operating_income=int(
                scoring_result.financial_metrics.get("net_operating_income", 0) / 12
            ),
            annual_net_operating_income=int(
                scoring_result.financial_metrics.get("net_operating_income", 0)
            ),
            debt_service_coverage_ratio=scoring_result.financial_metrics.get(
                "debt_service_coverage_ratio", 0
            ),
            cash_on_cash_return=scoring_result.financial_metrics.get(
                "cash_on_cash_return", 0
            ),
            loan_to_value_ratio=scoring_result.financial_metrics.get(
                "loan_to_value", 0
            ),
            recommended_loan_amount=int(
                scoring_result.financial_metrics.get("loan_amount", 0)
            ),
            estimated_monthly_payment=int(
                scoring_result.financial_metrics.get("annual_debt_service", 0) / 12
            ),
            break_even_analysis={
                "months_to_break_even": 24,  # Simplified
                "total_cash_required": int(
                    scoring_result.financial_metrics.get("cash_investment", 0)
                ),
            },
            risk_factors=scoring_result.failed_checks + scoring_result.warnings,
            va_loan_compatible=scoring_result.va_loan_eligible,
            conventional_loan_options=scoring_result.recommended_financing,
        )

        # Create bungalow court analysis record
        bungalow_analysis = BungalowCourtAnalysis(
            lot_id=lot.id,
            development_type=request.development_type,
            unit_count=request.unit_count,
            unit_size_sqft=request.unit_size_sqft,
            total_development_sqft=request.unit_count * request.unit_size_sqft,
            estimated_rental_income=request.expected_monthly_rent_per_unit
            * request.unit_count,
            debt_service_coverage_ratio=financial_analysis.debt_service_coverage_ratio,
            cash_flow_projection={
                "monthly_noi": financial_analysis.monthly_net_operating_income,
                "annual_noi": financial_analysis.annual_net_operating_income,
                "cash_on_cash_return": financial_analysis.cash_on_cash_return,
            },
            development_cost_breakdown=financial_analysis.cost_breakdown,
            zoning_compliance={
                "compliant": scoring_result.zoning_compliant,
                "score": scoring_result.total_score,
                "passed_checks": scoring_result.passed_checks,
                "failed_checks": scoring_result.failed_checks,
            },
        )

        session.add(bungalow_analysis)
        await session.commit()
        await session.refresh(bungalow_analysis)

        # Calculate VA loan eligibility
        va_eligibility = None
        if scoring_result.va_loan_eligible:
            try:
                va_eligibility = await lender_service.calculate_va_loan_eligibility(
                    session, bungalow_analysis, financial_analysis
                )
            except Exception as e:
                logger.error(
                    f"Error calculating VA eligibility: {e}",
                    extra={"correlation_id": correlation_id},
                )

        # Find matching lenders
        lender_matches = []
        try:
            lender_matches = await lender_service.find_matching_lenders(
                session, bungalow_analysis, financial_analysis, max_results=5
            )
        except Exception as e:
            logger.error(
                f"Error finding lenders: {e}", extra={"correlation_id": correlation_id}
            )

        # Prepare response
        response = BungalowCourtWithDetails(
            **bungalow_analysis.dict(),
            va_loan_eligibility=[va_eligibility] if va_eligibility else [],
            lender_matches=lender_matches,
            application_trackers=[],
        )

        logger.info(
            f"Completed bungalow analysis {bungalow_analysis.id}: score {scoring_result.total_score:.1f}",
            extra={"correlation_id": correlation_id},
        )

        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error analyzing lot for bungalow court: {e}",
            extra={"correlation_id": correlation_id},
            exc_info=True,
        )
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": "Failed to analyze lot for bungalow court development",
                "correlation_id": correlation_id,
            },
        )


@router.get(
    "/analysis/{analysis_id}",
    response_model=BungalowCourtWithDetails,
    tags=["Analysis"],
)
async def get_bungalow_analysis(
    analysis_id: int = Path(..., description="Bungalow court analysis ID"),
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Get detailed bungalow court analysis by ID"""
    correlation_id = get_correlation_id(http_request)

    try:
        query = (
            select(BungalowCourtAnalysis)
            .options(
                selectinload(BungalowCourtAnalysis.va_loan_eligibility),
                selectinload(BungalowCourtAnalysis.lender_matches).selectinload(
                    LenderMatch.lender
                ),
                selectinload(BungalowCourtAnalysis.application_trackers).selectinload(
                    ApplicationTracker.lender
                ),
            )
            .where(BungalowCourtAnalysis.id == analysis_id)
        )

        result = await session.execute(query)
        analysis = result.first()

        if not analysis:
            raise HTTPException(status_code=404, detail="Analysis not found")

        return BungalowCourtWithDetails(
            **analysis.dict(),
            va_loan_eligibility=list(analysis.va_loan_eligibility),
            lender_matches=[
                LenderMatchRead(**lm.dict(), lender=lm.lender)
                for lm in analysis.lender_matches
            ],
            application_trackers=[
                ApplicationTrackerRead(**at.dict(), lender=at.lender)
                for at in analysis.application_trackers
            ],
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error getting bungalow analysis {analysis_id}: {e}",
            extra={"correlation_id": correlation_id},
        )
        raise HTTPException(status_code=500, detail="Failed to retrieve analysis")


@router.get(
    "/lots/{lot_id}/analyses",
    response_model=List[BungalowCourtAnalysisRead],
    tags=["Analysis"],
)
async def get_lot_bungalow_analyses(
    lot_id: int = Path(..., description="Lot ID"),
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Get all bungalow court analyses for a lot"""
    correlation_id = get_correlation_id(http_request)

    try:
        query = (
            select(BungalowCourtAnalysis)
            .where(BungalowCourtAnalysis.lot_id == lot_id)
            .order_by(desc(BungalowCourtAnalysis.created_at))
        )

        result = await session.execute(query)
        analyses = result.all()

        return [BungalowCourtAnalysisRead(**analysis.dict()) for analysis in analyses]

    except Exception as e:
        logger.error(
            f"Error getting lot analyses: {e}", extra={"correlation_id": correlation_id}
        )
        raise HTTPException(status_code=500, detail="Failed to retrieve lot analyses")


@router.post(
    "/zoning_compliance", response_model=ZoningComplianceResponse, tags=["Zoning"]
)
async def check_zoning_compliance(
    request: ZoningComplianceRequest,
    http_request: Request,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Check zoning compliance for bungalow court development"""
    correlation_id = get_correlation_id(http_request)

    try:
        # Get lot and zoning data
        lot_query = (
            select(Lot)
            .options(selectinload(Lot.zoning_data))
            .where(Lot.id == request.lot_id)
        )

        lot_result = await session.execute(lot_query)
        lot = lot_result.first()

        if not lot:
            raise HTTPException(status_code=404, detail="Lot not found")

        # Get zoning data
        zoning_data = None
        if lot.zoning_data:
            zoning_data = max(lot.zoning_data, key=lambda z: z.created_at)

        # Analyze zoning compliance
        compliant = True
        compliance_details = {}
        required_variances = []
        recommendations = []
        next_steps = []

        if zoning_data:
            zoning = zoning_data.zoning_district.upper()

            # Check basic zoning allowance
            if request.development_type == DevelopmentType.BUNGALOW_COURT:
                if zoning == "RSA":
                    compliance_details["base_zoning"] = (
                        "RSA allows cottage/bungalow court development"
                    )
                    if request.unit_count > 6:
                        required_variances.append(
                            "Unit count variance (>6 units in RSA)"
                        )
                        compliance_details["unit_count"] = (
                            f"{request.unit_count} units may exceed RSA guidelines"
                        )
                        compliant = False
                elif zoning.startswith("RM"):
                    compliance_details["base_zoning"] = (
                        "RM zoning allows multi-unit development"
                    )
                elif zoning in ["RS-50", "RS-60", "RS-75"]:
                    if request.unit_count > 4:
                        required_variances.append(
                            f"Multi-unit variance for {zoning} (>4 units)"
                        )
                        compliant = False
                    compliance_details["base_zoning"] = (
                        f"{zoning} may allow limited multi-unit with permits"
                    )
                else:
                    required_variances.append("Rezoning to multi-unit district")
                    compliant = False
                    compliance_details["base_zoning"] = (
                        f"Zoning {zoning} not suitable for multi-unit"
                    )

            # Check density
            if zoning_data.lot_area_sqft:
                density = (request.unit_count / zoning_data.lot_area_sqft) * 43560
                compliance_details["density"] = f"{density:.1f} units per acre"

                if density > 24:  # High density threshold
                    required_variances.append("Density variance (>24 units/acre)")
                    compliant = False

            # Check coverage
            if zoning_data.lot_area_sqft and request.total_footprint_sqft:
                coverage = request.total_footprint_sqft / zoning_data.lot_area_sqft
                max_coverage = zoning_data.maximum_coverage or 0.3
                compliance_details["lot_coverage"] = (
                    f"{coverage:.1%} coverage (max {max_coverage:.1%})"
                )

                if coverage > max_coverage:
                    required_variances.append("Lot coverage variance")
                    compliant = False

            # Check parking
            required_parking = request.unit_count * 1.5  # 1.5 spaces per unit
            if request.parking_spaces_planned < required_parking:
                required_variances.append(
                    f"Parking variance ({request.parking_spaces_planned} vs {required_parking} required)"
                )
                compliant = False

            compliance_details["parking"] = (
                f"{request.parking_spaces_planned} spaces planned, {required_parking} required"
            )

        else:
            compliant = False
            compliance_details["error"] = "No zoning data available"
            next_steps.append("Obtain zoning verification from city")

        # Generate recommendations
        if not compliant:
            if required_variances:
                recommendations.append(
                    "Consult with zoning attorney or land use planner"
                )
                recommendations.append(
                    "Consider pre-application meeting with city planning"
                )
                recommendations.append("Evaluate alternative development scenarios")

                next_steps.extend(
                    [
                        "Schedule pre-application meeting with Brookhaven Planning",
                        "Prepare variance application materials",
                        "Engage neighbors and community for support",
                    ]
                )
        else:
            recommendations.append("Proceed with site plan development")
            recommendations.append("Apply for development permits")

            next_steps.extend(
                [
                    "Prepare detailed site plan",
                    "Submit building permit applications",
                    "Schedule utility coordination meetings",
                ]
            )

        # Estimate approval likelihood and timeline
        if compliant:
            approval_likelihood = "high"
            timeline = "6-12 months (permitting and construction)"
        elif len(required_variances) <= 2:
            approval_likelihood = "medium"
            timeline = "12-18 months (variances + permitting)"
        else:
            approval_likelihood = "low"
            timeline = "18-24 months (rezoning may be required)"

        # Estimate costs
        estimated_costs = {
            "planning_fees": 5000 if compliant else 15000,
            "variance_fees": 0 if compliant else len(required_variances) * 2500,
            "permit_fees": request.unit_count * 3000,
            "professional_services": 25000 if compliant else 50000,
        }

        return ZoningComplianceResponse(
            compliant=compliant,
            compliance_details=compliance_details,
            required_variances=required_variances,
            approval_likelihood=approval_likelihood,
            estimated_approval_timeline=timeline,
            estimated_costs=estimated_costs,
            recommendations=recommendations,
            next_steps=next_steps,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error checking zoning compliance: {e}",
            extra={"correlation_id": correlation_id},
        )
        raise HTTPException(status_code=500, detail="Failed to check zoning compliance")


@router.get("/lenders", response_model=List[LenderRead], tags=["Lenders"])
async def search_lenders(
    lender_type: Optional[LenderType] = Query(
        None, description="Filter by lender type"
    ),
    va_approved: Optional[bool] = Query(
        None, description="Filter by VA approval status"
    ),
    specializes_multi_unit: Optional[bool] = Query(
        None, description="Filter by multi-unit specialization"
    ),
    specializes_tiny_homes: Optional[bool] = Query(
        None, description="Filter by tiny home specialization"
    ),
    specializes_construction: Optional[bool] = Query(
        None, description="Filter by construction specialization"
    ),
    min_loan_amount: Optional[int] = Query(None, description="Minimum loan amount"),
    max_loan_amount: Optional[int] = Query(None, description="Maximum loan amount"),
    service_area: Optional[str] = Query(
        None, description="Service area (e.g., 'Georgia')"
    ),
    min_rating: Optional[float] = Query(
        None, ge=0, le=5, description="Minimum customer rating"
    ),
    active_only: bool = Query(True, description="Include only active lenders"),
    offset: int = Query(0, ge=0, description="Result offset"),
    limit: int = Query(20, ge=1, le=100, description="Result limit"),
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Search lenders with comprehensive filters"""
    correlation_id = get_correlation_id(http_request)

    try:
        filters = LenderSearchFilters(
            lender_type=lender_type,
            va_approved=va_approved,
            specializes_multi_unit=specializes_multi_unit,
            specializes_tiny_homes=specializes_tiny_homes,
            specializes_construction=specializes_construction,
            min_loan_amount=min_loan_amount,
            max_loan_amount=max_loan_amount,
            service_area=service_area,
            min_rating=min_rating,
            active_only=active_only,
        )

        lenders = await lender_service.search_lenders(session, filters, offset, limit)
        return [LenderRead(**lender.dict()) for lender in lenders]

    except Exception as e:
        logger.error(
            f"Error searching lenders: {e}", extra={"correlation_id": correlation_id}
        )
        raise HTTPException(status_code=500, detail="Failed to search lenders")


@router.post("/lenders", response_model=LenderRead, tags=["Lenders"])
async def add_lender(
    lender_data: LenderCreate,
    http_request: Request,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Add a new lender to the database"""
    correlation_id = get_correlation_id(http_request)

    try:
        lender = await lender_service.add_lender(session, lender_data)
        return LenderRead(**lender.dict())

    except Exception as e:
        logger.error(
            f"Error adding lender: {e}", extra={"correlation_id": correlation_id}
        )
        raise HTTPException(status_code=500, detail="Failed to add lender")


@router.put("/lenders/{lender_id}", response_model=LenderRead, tags=["Lenders"])
async def update_lender(
    lender_id: int = Path(..., description="Lender ID"),
    lender_update: LenderUpdate = None,
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Update an existing lender"""
    correlation_id = get_correlation_id(http_request)

    try:
        lender = await lender_service.update_lender(session, lender_id, lender_update)
        return LenderRead(**lender.dict())

    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(
            f"Error updating lender {lender_id}: {e}",
            extra={"correlation_id": correlation_id},
        )
        raise HTTPException(status_code=500, detail="Failed to update lender")


@router.post(
    "/applications", response_model=ApplicationTrackerRead, tags=["Applications"]
)
async def track_application(
    application_data: ApplicationTrackerCreate,
    http_request: Request,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Create a new loan application tracker"""
    correlation_id = get_correlation_id(http_request)

    try:
        application = await lender_service.track_application(
            session,
            application_data.bungalow_analysis_id,
            application_data.lender_id,
            application_data,
        )

        return ApplicationTrackerRead(**application.dict())

    except Exception as e:
        logger.error(
            f"Error tracking application: {e}", extra={"correlation_id": correlation_id}
        )
        raise HTTPException(status_code=500, detail="Failed to track application")


@router.put(
    "/applications/{application_id}",
    response_model=ApplicationTrackerRead,
    tags=["Applications"],
)
async def update_application_status(
    application_id: int = Path(..., description="Application tracker ID"),
    status_update: ApplicationTrackerUpdate = None,
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Update loan application status"""
    correlation_id = get_correlation_id(http_request)

    try:
        application = await lender_service.update_application_status(
            session, application_id, status_update
        )

        return ApplicationTrackerRead(**application.dict())

    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(
            f"Error updating application {application_id}: {e}",
            extra={"correlation_id": correlation_id},
        )
        raise HTTPException(status_code=500, detail="Failed to update application")


@router.get(
    "/applications/analysis/{analysis_id}",
    response_model=List[ApplicationTrackerRead],
    tags=["Applications"],
)
async def get_applications_by_analysis(
    analysis_id: int = Path(..., description="Bungalow analysis ID"),
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Get all applications for a bungalow analysis"""
    correlation_id = get_correlation_id(http_request)

    try:
        applications = await lender_service.get_applications_by_analysis(
            session, analysis_id
        )

        return [
            ApplicationTrackerRead(**app.dict(), lender=app.lender)
            for app in applications
        ]

    except Exception as e:
        logger.error(
            f"Error getting applications for analysis {analysis_id}: {e}",
            extra={"correlation_id": correlation_id},
        )
        raise HTTPException(status_code=500, detail="Failed to retrieve applications")


@router.get(
    "/lots/{lot_id}/enhanced",
    response_model=LotWithBungalowAnalysis,
    tags=["Enhanced Lot View"],
)
async def get_enhanced_lot_view(
    lot_id: int = Path(..., description="Lot ID"),
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency),
):
    """Get enhanced lot view with all bungalow court analyses"""
    correlation_id = get_correlation_id(http_request)

    try:
        # Get lot with all related data
        lot_query = (
            select(Lot)
            .options(
                selectinload(Lot.zoning_data),
                selectinload(Lot.scores),
                selectinload(Lot.bungalow_analyses).selectinload(
                    BungalowCourtAnalysis.va_loan_eligibility
                ),
                selectinload(Lot.bungalow_analyses)
                .selectinload(BungalowCourtAnalysis.lender_matches)
                .selectinload(LenderMatch.lender),
                selectinload(Lot.bungalow_analyses)
                .selectinload(BungalowCourtAnalysis.application_trackers)
                .selectinload(ApplicationTracker.lender),
            )
            .where(Lot.id == lot_id)
        )

        result = await session.execute(lot_query)
        lot = result.first()

        if not lot:
            raise HTTPException(status_code=404, detail="Lot not found")

        # Get latest score
        latest_score = None
        if lot.scores:
            latest_score = max(lot.scores, key=lambda s: s.created_at)

        # Convert bungalow analyses to detailed view
        bungalow_analyses_detailed = []
        for analysis in lot.bungalow_analyses:
            bungalow_analyses_detailed.append(
                BungalowCourtWithDetails(
                    **analysis.dict(),
                    va_loan_eligibility=list(analysis.va_loan_eligibility),
                    lender_matches=[
                        LenderMatchRead(**lm.dict(), lender=lm.lender)
                        for lm in analysis.lender_matches
                    ],
                    application_trackers=[
                        ApplicationTrackerRead(**at.dict(), lender=at.lender)
                        for at in analysis.application_trackers
                    ],
                )
            )

        return LotWithBungalowAnalysis(
            **lot.dict(),
            latest_score=latest_score,
            zoning_data=list(lot.zoning_data),
            bungalow_analyses=bungalow_analyses_detailed,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error getting enhanced lot view for {lot_id}: {e}",
            extra={"correlation_id": correlation_id},
        )
        raise HTTPException(
            status_code=500, detail="Failed to retrieve enhanced lot view"
        )
