import asyncio
import sys
from pathlib import Path
from sqlmodel import select
from sqlalchemy.orm import selectinload

# Add app directory to path
sys.path.append(str(Path(__file__).parent / "app"))

from app.core.database import get_async_session, engine
from app.models import (
    Lot,
    ZoningData,
    BungalowCourtAnalysis,
    VALoanEligibility,
    LenderMatch,
)
from app.models.bungalow_court import FinancialAnalysisRequest, DevelopmentType
from app.services.bungalow_rules_engine import enhanced_rules_engine
from app.services.lender_service import lender_service


async def run_analyses():
    async with get_async_session() as session:
        # Get all lots
        result = await session.execute(select(Lot))
        lots = result.scalars().all()
        print(f"Loaded {len(lots)} lots from database.")

        for lot in lots:
            print(f"\nAnalyzing Lot: {lot.id} - {lot.address}")

            # Check if analysis already exists
            existing = await session.execute(
                select(BungalowCourtAnalysis).where(
                    BungalowCourtAnalysis.lot_id == lot.id
                )
            )
            if existing.scalars().first():
                print(f"  Analysis already exists for Lot {lot.id}, skipping.")
                continue

            # Get latest zoning
            zoning_result = await session.execute(
                select(ZoningData).where(ZoningData.lot_id == lot.id)
            )
            zoning_data = zoning_result.scalars().first()
            if zoning_data:
                print(f"  Zoning: {zoning_data.zoning_district}")
            else:
                print("  No zoning data found, the engine will query ArcGIS.")

            # Create a FinancialAnalysisRequest
            request = FinancialAnalysisRequest(
                lot_id=lot.id,
                development_type=DevelopmentType.BUNGALOW_COURT,
                unit_count=4,
                unit_size_sqft=600,
                construction_cost_per_sqft=220,
                expected_monthly_rent_per_unit=1500,
                land_prep_costs=50000,
                infrastructure_costs=100000,
                permit_costs=25000,
            )

            # Run bungalow court analysis
            scoring_result = (
                await enhanced_rules_engine.evaluate_bungalow_court_development(
                    lot, zoning_data, request
                )
            )
            print(
                f"  Scoring result: compliance_score={scoring_result.total_score:.1f}, zoning_compliant={scoring_result.zoning_compliant}"
            )

            # Create bungalow court analysis record
            monthly_gross_rent = (
                request.unit_count * request.expected_monthly_rent_per_unit
            )
            noi = scoring_result.financial_metrics.get("net_operating_income", 0)

            bungalow_analysis = BungalowCourtAnalysis(
                lot_id=lot.id,
                development_type=request.development_type,
                unit_count=request.unit_count,
                unit_size_sqft=request.unit_size_sqft,
                total_development_sqft=request.unit_count * request.unit_size_sqft,
                estimated_rental_income=monthly_gross_rent,
                debt_service_coverage_ratio=scoring_result.financial_metrics.get(
                    "debt_service_coverage_ratio", 0
                ),
                cash_flow_projection={
                    "monthly_noi": int(noi / 12),
                    "annual_noi": int(noi),
                    "cash_on_cash_return": scoring_result.financial_metrics.get(
                        "cash_on_cash_return", 0
                    ),
                },
                development_cost_breakdown=scoring_result.development_cost_breakdown,
                zoning_compliance={
                    "compliant": scoring_result.zoning_compliant,
                    "score": scoring_result.total_score,
                    "passed_checks": list(scoring_result.passed_checks),
                    "failed_checks": list(scoring_result.failed_checks),
                },
            )

            session.add(bungalow_analysis)
            await session.commit()
            await session.refresh(bungalow_analysis)
            print(f"  Saved BungalowCourtAnalysis with ID: {bungalow_analysis.id}")

            # Helper class for calculating VA eligibility
            from app.models.bungalow_court import FinancialAnalysisResponse

            financial_analysis = FinancialAnalysisResponse(
                total_development_cost=scoring_result.estimated_total_cost,
                cost_breakdown=scoring_result.development_cost_breakdown,
                monthly_gross_rental_income=monthly_gross_rent,
                monthly_net_operating_income=int(noi / 12),
                annual_net_operating_income=int(noi),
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
                    "months_to_break_even": 24,
                    "total_cash_required": int(
                        scoring_result.financial_metrics.get("cash_investment", 0)
                    ),
                },
                risk_factors=list(
                    scoring_result.failed_checks + scoring_result.warnings
                ),
                va_loan_compatible=scoring_result.va_loan_eligible,
                conventional_loan_options=[],
            )

            # Calculate VA loan eligibility
            va_eligibility = None
            if scoring_result.va_loan_eligible:
                try:
                    va_eligibility = await lender_service.calculate_va_loan_eligibility(
                        session, bungalow_analysis, financial_analysis
                    )
                    print(
                        f"  VA Eligible! Monthly payment: {va_eligibility.est_monthly_payment}"
                    )
                except Exception as e:
                    print(f"  Error calculating VA eligibility: {e}")
            else:
                print("  Not eligible for VA loan.")

            # Find matching lenders
            try:
                lender_matches = await lender_service.find_matching_lenders(
                    session, bungalow_analysis, financial_analysis, max_results=5
                )
                print(f"  Matched {len(lender_matches)} lenders.")
            except Exception as e:
                print(f"  Error finding lenders: {e}")


if __name__ == "__main__":
    asyncio.run(run_analyses())
