"""
VA Loan Calculation and Validation Tests

This test suite validates:
- VA loan eligibility calculations for various scenarios
- Multi-unit property VA loan rules
- Debt-to-income calculations with rental income offset
- VA loan limits and restrictions
- Complex bungalow court financing scenarios
"""

import pytest
import pytest_asyncio
import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock, patch
from sqlmodel import Session

from app.services.lender_service import LenderMatchingService
from app.models import (
    BungalowCourtAnalysis,
    VALoanEligibility,
    VALoanType,
    DevelopmentType,
    Lender,
    LenderType,
    ApplicationTracker,
    ApplicationStatus,
)
from app.models.bungalow_court import (
    FinancialAnalysisRequest,
    FinancialAnalysisResponse,
    BungalowCourtAnalysisCreate,
    VALoanEligibilityCreate,
)
from app.core.config import settings


@pytest.fixture
def lender_service():
    """Get lender matching service instance"""
    return LenderMatchingService()


@pytest_asyncio.fixture
async def sample_bungalow_analysis(async_test_session, sample_lots):
    """Create sample bungalow court analysis"""
    lot = sample_lots[0]
    async_test_session.add(lot)
    await async_test_session.commit()
    await async_test_session.refresh(lot)

    analysis = BungalowCourtAnalysis(
        lot_id=lot.id,
        development_type=DevelopmentType.BUNGALOW_COURT,
        unit_count=4,
        unit_size_sqft=650,
        total_development_sqft=2600,
        estimated_rental_income=6000,  # $1500 per unit
        debt_service_coverage_ratio=1.25,
        cash_flow_projection={
            "monthly_income": 6000,
            "monthly_expenses": 1200,
            "net_cash_flow": 4800,
        },
        development_cost_breakdown={
            "land_cost": 150000,
            "construction_cost": 520000,  # $200 per sq ft
            "infrastructure": 100000,
            "permits_fees": 30000,
            "contingency": 120000,
        },
        zoning_compliance={
            "compliant": True,
            "variances_needed": [],
            "restrictions": ["Owner occupancy required"],
        },
    )

    async_test_session.add(analysis)
    await async_test_session.commit()
    await async_test_session.refresh(analysis)

    return analysis


@pytest.fixture
def sample_financial_analysis():
    """Create sample financial analysis response"""
    return FinancialAnalysisResponse(
        total_development_cost=920000,
        cost_breakdown={
            "land": 150000,
            "construction": 520000,
            "infrastructure": 100000,
            "permits": 30000,
            "contingency": 120000,
        },
        monthly_gross_rental_income=6000,
        monthly_net_operating_income=4800,  # After expenses
        annual_net_operating_income=57600,
        debt_service_coverage_ratio=1.25,
        cash_on_cash_return=0.12,
        loan_to_value_ratio=0.75,
        recommended_loan_amount=690000,
        estimated_monthly_payment=4608,  # Principal + interest + insurance + taxes
        break_even_analysis={
            "break_even_rent": 4800,
            "vacancy_threshold": 0.20,
            "expense_ratio": 0.20,
        },
        risk_factors=[
            "High construction costs",
            "Market rental rate dependency",
            "Owner occupancy requirement",
        ],
        va_loan_compatible=True,
        conventional_loan_options=[
            {"type": "conventional", "rate": "7.25%", "max_ltv": 0.80},
            {"type": "portfolio", "rate": "8.50%", "max_ltv": 0.75},
        ],
    )


@pytest_asyncio.fixture
async def sample_single_unit_analysis(async_test_session, sample_lots):
    """Create sample single tiny house analysis"""
    lot = sample_lots[1]
    async_test_session.add(lot)
    await async_test_session.commit()
    await async_test_session.refresh(lot)

    analysis = BungalowCourtAnalysis(
        lot_id=lot.id,
        development_type=DevelopmentType.TINY_HOUSE,
        unit_count=1,
        unit_size_sqft=700,
        total_development_sqft=700,
        estimated_rental_income=0,  # Owner occupied
        debt_service_coverage_ratio=None,
        cash_flow_projection={},
        development_cost_breakdown={
            "land_cost": 175000,
            "construction_cost": 140000,
            "infrastructure": 25000,
            "permits_fees": 15000,
            "contingency": 35500,
        },
        zoning_compliance={
            "compliant": True,
            "variances_needed": [],
            "restrictions": [],
        },
    )

    async_test_session.add(analysis)
    await async_test_session.commit()
    await async_test_session.refresh(analysis)

    return analysis


@pytest.fixture
def sample_single_unit_financial():
    """Create sample single unit financial analysis"""
    return FinancialAnalysisResponse(
        total_development_cost=390500,
        cost_breakdown={
            "land": 175000,
            "construction": 140000,
            "infrastructure": 25000,
            "permits": 15000,
            "contingency": 35500,
        },
        monthly_gross_rental_income=0,
        monthly_net_operating_income=0,
        annual_net_operating_income=0,
        debt_service_coverage_ratio=0,
        cash_on_cash_return=0,
        loan_to_value_ratio=0.80,
        recommended_loan_amount=312400,
        estimated_monthly_payment=2150,
        break_even_analysis={},
        risk_factors=["Construction cost overruns"],
        va_loan_compatible=True,
        conventional_loan_options=[
            {"type": "conventional", "rate": "7.00%", "max_ltv": 0.80}
        ],
    )


@pytest.mark.unit
class TestVALoanEligibilityCalculations:
    """Test VA loan eligibility calculations"""

    @pytest.mark.asyncio
    async def test_single_unit_va_eligibility(
        self,
        lender_service,
        async_test_session,
        sample_single_unit_analysis,
        sample_single_unit_financial,
    ):
        """Test VA eligibility for single tiny house"""
        va_eligibility = await lender_service.calculate_va_loan_eligibility(
            async_test_session, sample_single_unit_analysis, sample_single_unit_financial
        )

        assert va_eligibility.eligible == True
        assert va_eligibility.loan_type == VALoanType.PURCHASE
        assert va_eligibility.loan_amount == 312400
        assert va_eligibility.down_payment_required == 0
        assert va_eligibility.occupancy_requirement == "primary_residence"
        assert va_eligibility.rental_income_offset is None  # Single unit

        # Check eligibility factors
        assert "within VA limit" in str(va_eligibility.eligibility_factors)
        assert "1 units within VA limit" in str(va_eligibility.eligibility_factors)

        # Should have minimal restrictions for single unit
        assert len(va_eligibility.restrictions) <= 1

    @pytest.mark.asyncio
    async def test_multi_unit_va_eligibility_within_limits(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test VA eligibility for 4-unit bungalow court (within VA limits)"""
        va_eligibility = await lender_service.calculate_va_loan_eligibility(
            async_test_session, sample_bungalow_analysis, sample_financial_analysis
        )

        assert va_eligibility.eligible == True
        assert va_eligibility.loan_type == VALoanType.PURCHASE
        assert va_eligibility.loan_amount == 690000
        assert va_eligibility.down_payment_required == 0
        assert va_eligibility.occupancy_requirement == "primary_residence"

        # Should have rental income offset for 3 additional units
        expected_offset = int(
            3 * (6000 / 4) * 0.75
        )  # 75% of rental income from 3 units
        assert va_eligibility.rental_income_offset == expected_offset

        # Check restrictions for multi-unit
        restrictions_text = str(va_eligibility.restrictions)
        assert "primary residence" in restrictions_text.lower()

        # Check eligibility factors
        factors_text = str(va_eligibility.eligibility_factors)
        assert "4 units within VA limit" in factors_text
        assert "rental units" in factors_text.lower()

    @pytest.mark.asyncio
    async def test_va_eligibility_exceeds_loan_limit(
        self, lender_service, async_test_session, sample_bungalow_analysis
    ):
        """Test VA eligibility when cost exceeds VA loan limit"""
        # Create expensive financial analysis that exceeds VA limits
        expensive_analysis = FinancialAnalysisResponse(
            total_development_cost=1500000,  # Exceeds typical VA limit
            cost_breakdown={
                "land": 300000,
                "construction": 800000,
                "infrastructure": 200000,
                "permits": 50000,
                "contingency": 150000,
            },
            monthly_gross_rental_income=8000,
            monthly_net_operating_income=6400,
            annual_net_operating_income=76800,
            debt_service_coverage_ratio=1.35,
            cash_on_cash_return=0.15,
            loan_to_value_ratio=0.75,
            recommended_loan_amount=1125000,  # 75% LTV
            estimated_monthly_payment=7500,
            break_even_analysis={},
            risk_factors=["High cost development"],
            va_loan_compatible=False,
            conventional_loan_options=[],
        )

        va_eligibility = await lender_service.calculate_va_loan_eligibility(
            async_test_session, sample_bungalow_analysis, expensive_analysis
        )

        assert va_eligibility.eligible == False

        # Should list reason for ineligibility
        restrictions_text = str(va_eligibility.restrictions)
        assert "exceeds VA limit" in restrictions_text

        # Loan amount should be capped at VA limit
        assert va_eligibility.loan_amount <= settings.va_max_eligibility

    @pytest.mark.asyncio
    async def test_va_eligibility_too_many_units(
        self, lender_service, async_test_session, sample_lots
    ):
        """Test VA eligibility rejection for too many units (>4)"""
        # Create 5-unit development
        lot = sample_lots[0]
        async_test_session.add(lot)
        await async_test_session.commit()
        await async_test_session.refresh(lot)

        analysis_5_units = BungalowCourtAnalysis(
            lot_id=lot.id,
            development_type=DevelopmentType.BUNGALOW_COURT,
            unit_count=5,  # Exceeds VA limit
            unit_size_sqft=600,
            total_development_sqft=3000,
            estimated_rental_income=7500,
            debt_service_coverage_ratio=1.30,
            cash_flow_projection={},
            development_cost_breakdown={
                "land_cost": 200000,
                "construction_cost": 600000,
                "infrastructure": 120000,
                "permits_fees": 40000,
                "contingency": 96000,
            },
            zoning_compliance={"compliant": True},
        )
        async_test_session.add(analysis_5_units)
        await async_test_session.commit()
        await async_test_session.refresh(analysis_5_units)

        financial_5_units = FinancialAnalysisResponse(
            total_development_cost=1056000,
            cost_breakdown={},
            monthly_gross_rental_income=7500,
            monthly_net_operating_income=6000,
            annual_net_operating_income=72000,
            debt_service_coverage_ratio=1.30,
            cash_on_cash_return=0.14,
            loan_to_value_ratio=0.75,
            recommended_loan_amount=792000,
            estimated_monthly_payment=5280,
            break_even_analysis={},
            risk_factors=[],
            va_loan_compatible=False,
            conventional_loan_options=[],
        )

        va_eligibility = await lender_service.calculate_va_loan_eligibility(
            async_test_session, analysis_5_units, financial_5_units
        )

        assert va_eligibility.eligible == False

        # Should specifically mention unit limit
        restrictions_text = str(va_eligibility.restrictions)
        assert "4 units maximum" in restrictions_text

    @pytest.mark.asyncio
    async def test_dti_calculation_with_rental_offset(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test debt-to-income calculation with rental income offset"""
        va_eligibility = await lender_service.calculate_va_loan_eligibility(
            async_test_session, sample_bungalow_analysis, sample_financial_analysis
        )

        # Calculate expected values
        monthly_payment = sample_financial_analysis.estimated_monthly_payment  # 4608
        rental_offset = va_eligibility.rental_income_offset  # 3375 (3 * 1500 * 0.75)
        effective_payment = monthly_payment - rental_offset  # 1233

        assumed_income = 8000  # From service implementation
        expected_dti = effective_payment / assumed_income  # 0.154

        assert va_eligibility.debt_to_income_ratio == pytest.approx(
            expected_dti, abs=0.01
        )
        assert va_eligibility.debt_to_income_ratio < 0.41  # Within VA guidelines

        # Should not have DTI warning if within limits
        restrictions_text = str(va_eligibility.restrictions)
        if va_eligibility.debt_to_income_ratio <= 0.41:
            assert "DTI ratio" not in restrictions_text

    @pytest.mark.asyncio
    async def test_property_tax_and_insurance_estimates(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test property tax and insurance calculations"""
        va_eligibility = await lender_service.calculate_va_loan_eligibility(
            async_test_session, sample_bungalow_analysis, sample_financial_analysis
        )

        total_cost = sample_financial_analysis.total_development_cost  # 920000

        # Property tax: 1.2% annually
        expected_annual_tax = int(total_cost * 0.012)  # 11040
        assert va_eligibility.property_tax_annual == expected_annual_tax

        # Insurance: 0.4% annually
        expected_annual_insurance = int(total_cost * 0.004)  # 3680
        assert va_eligibility.insurance_annual == expected_annual_insurance

        # Verify reasonable ranges
        assert va_eligibility.property_tax_annual > 0
        assert va_eligibility.insurance_annual > 0
        assert va_eligibility.property_tax_annual > va_eligibility.insurance_annual

    @pytest.mark.asyncio
    async def test_loan_to_value_calculation(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test loan-to-value ratio calculation"""
        va_eligibility = await lender_service.calculate_va_loan_eligibility(
            async_test_session, sample_bungalow_analysis, sample_financial_analysis
        )

        loan_amount = va_eligibility.loan_amount  # 690000
        total_cost = sample_financial_analysis.total_development_cost  # 920000
        expected_ltv = loan_amount / total_cost  # 0.75

        assert va_eligibility.loan_to_value_ratio == pytest.approx(
            expected_ltv, abs=0.01
        )
        assert va_eligibility.loan_to_value_ratio <= 1.0  # Should never exceed 100%


@pytest.mark.unit
class TestLenderMatchingAlgorithms:
    """Test lender matching and scoring algorithms"""

    async def setup_test_lenders(self, async_test_session):
        """Set up diverse test lenders"""
        lenders = [
            # VA specialist with good rates
            Lender(
                name="Veterans First Lending",
                lender_type=LenderType.VA_APPROVED,
                va_approved=True,
                specializes_multi_unit=True,
                specializes_construction=True,
                min_loan_amount=100000,
                max_loan_amount=800000,
                interest_rate_range_low=6.25,
                interest_rate_range_high=7.00,
                points_typical=1.0,
                closing_cost_estimate=8000,
                service_areas=["GA", "AL", "FL"],
                processing_time_days=35,
                customer_rating=4.7,
                active=True,
            ),
            # Multi-unit specialist but not VA
            Lender(
                name="Multi-Family Capital",
                lender_type=LenderType.PORTFOLIO,
                va_approved=False,
                specializes_multi_unit=True,
                specializes_construction=True,
                min_loan_amount=200000,
                max_loan_amount=2000000,
                interest_rate_range_low=7.50,
                interest_rate_range_high=9.00,
                points_typical=2.0,
                closing_cost_estimate=12000,
                service_areas=["GA", "SC", "NC"],
                processing_time_days=28,
                customer_rating=4.2,
                active=True,
            ),
            # Construction specialist
            Lender(
                name="Build Right Loans",
                lender_type=LenderType.CONVENTIONAL,
                va_approved=True,
                specializes_multi_unit=False,
                specializes_construction=True,
                specializes_tiny_homes=True,
                min_loan_amount=50000,
                max_loan_amount=600000,
                interest_rate_range_low=6.75,
                interest_rate_range_high=8.25,
                points_typical=1.5,
                closing_cost_estimate=6500,
                service_areas=["GA"],
                processing_time_days=42,
                customer_rating=4.4,
                active=True,
            ),
            # High loan amounts but poor fit
            Lender(
                name="Premium Lending Corp",
                lender_type=LenderType.CONVENTIONAL,
                va_approved=False,
                specializes_multi_unit=False,
                specializes_construction=False,
                min_loan_amount=500000,
                max_loan_amount=5000000,
                interest_rate_range_low=8.00,
                interest_rate_range_high=10.00,
                points_typical=3.0,
                closing_cost_estimate=15000,
                service_areas=["GA", "FL"],
                processing_time_days=60,
                customer_rating=3.8,
                active=True,
            ),
            # Good fit but loan amount too low
            Lender(
                name="Small Loan Specialists",
                lender_type=LenderType.COMMUNITY_BANK,
                va_approved=True,
                specializes_multi_unit=True,
                specializes_construction=True,
                min_loan_amount=25000,
                max_loan_amount=300000,  # Too low for our test case
                interest_rate_range_low=6.00,
                interest_rate_range_high=7.50,
                points_typical=0.5,
                closing_cost_estimate=4000,
                service_areas=["GA"],
                processing_time_days=21,
                customer_rating=4.9,
                active=True,
            ),
        ]

        for lender in lenders:
            async_test_session.add(lender)
        await async_test_session.commit()

        return lenders

    @pytest.mark.asyncio
    async def test_lender_matching_scoring(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test lender matching and scoring algorithm"""
        test_lenders = await self.setup_test_lenders(async_test_session)

        matches = await lender_service.find_matching_lenders(
            async_test_session,
            sample_bungalow_analysis,
            sample_financial_analysis,
            max_results=5,
        )

        assert len(matches) > 0
        assert len(matches) <= 5

        # Should be sorted by match score descending
        scores = [match.match_score for match in matches]
        assert scores == sorted(scores, reverse=True)

        # Top match should be the VA specialist (Veterans First Lending)
        top_match = matches[0]
        assert top_match.lender.name == "Veterans First Lending"
        assert top_match.recommended == True
        assert top_match.match_score >= 75  # High score threshold

        # Should have proper scoring reasons
        assert len(top_match.match_reasons) > 0
        reasons_text = " ".join(top_match.match_reasons)
        assert "VA approved" in reasons_text
        assert "Multi-unit specialist" in reasons_text

        # Should exclude lenders with loan amount too low
        lender_names = [match.lender.name for match in matches]
        assert "Small Loan Specialists" not in lender_names

    @pytest.mark.asyncio
    async def test_lender_disqualifying_factors(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test that disqualifying factors are properly identified"""
        test_lenders = await self.setup_test_lenders(async_test_session)

        matches = await lender_service.find_matching_lenders(
            async_test_session,
            sample_bungalow_analysis,
            sample_financial_analysis,
            max_results=10,
        )

        # Find the match for "Small Loan Specialists" (should be disqualified)
        small_loan_match = None
        for match in matches:
            if match.lender.name == "Small Loan Specialists":
                small_loan_match = match
                break

        # Should either be excluded entirely or have low score with disqualifying factors
        if small_loan_match:
            assert small_loan_match.match_score < 50
            assert len(small_loan_match.disqualifying_factors) > 0
            factors_text = " ".join(small_loan_match.disqualifying_factors)
            assert "above maximum" in factors_text

    @pytest.mark.asyncio
    async def test_estimated_costs_and_rates(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test estimated rates and costs in matches"""
        test_lenders = await self.setup_test_lenders(async_test_session)

        matches = await lender_service.find_matching_lenders(
            async_test_session,
            sample_bungalow_analysis,
            sample_financial_analysis,
            max_results=5,
        )

        for match in matches:
            # Should have estimated rate if lender provides range
            if (
                match.lender.interest_rate_range_low
                and match.lender.interest_rate_range_high
            ):
                assert match.estimated_rate is not None
                assert (
                    match.lender.interest_rate_range_low
                    <= match.estimated_rate
                    <= match.lender.interest_rate_range_high
                )

            # Should have estimated points if available
            if match.lender.points_typical:
                assert match.estimated_points == match.lender.points_typical

            # Should have estimated closing costs if available
            if match.lender.closing_cost_estimate:
                assert (
                    match.estimated_closing_costs == match.lender.closing_cost_estimate
                )

    @pytest.mark.asyncio
    async def test_pre_qualification_likelihood(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test pre-qualification likelihood assessment"""
        test_lenders = await self.setup_test_lenders(async_test_session)

        matches = await lender_service.find_matching_lenders(
            async_test_session,
            sample_bungalow_analysis,
            sample_financial_analysis,
            max_results=5,
        )

        likelihood_values = ["high", "medium", "low", "unlikely"]

        for match in matches:
            assert match.pre_qualification_likelihood in likelihood_values

            # High scoring matches should have higher likelihood
            if match.match_score >= 80:
                assert match.pre_qualification_likelihood == "high"
            elif match.match_score >= 60:
                assert match.pre_qualification_likelihood in ["high", "medium"]


@pytest.mark.unit
class TestApplicationTracking:
    """Test loan application tracking functionality"""

    @pytest.mark.asyncio
    async def test_create_application_tracker(
        self, lender_service, async_test_session, sample_bungalow_analysis
    ):
        """Test creating application tracker"""
        # Create a test lender
        lender = Lender(
            name="Test Lender",
            lender_type=LenderType.VA_APPROVED,
            va_approved=True,
            active=True,
        )
        async_test_session.add(lender)
        await async_test_session.commit()
        await async_test_session.refresh(lender)

        # Create application tracker
        from app.models.bungalow_court import ApplicationTrackerCreate

        tracker_data = ApplicationTrackerCreate(
            bungalow_analysis_id=sample_bungalow_analysis.id,
            lender_id=lender.id,
            application_status=ApplicationStatus.PRE_QUALIFIED,
            loan_officer_contact="John Smith - john@testlender.com",
            required_documents=[
                "Income verification",
                "Construction plans",
                "Property appraisal",
            ],
            notes="Initial pre-qualification completed",
        )

        tracker = await lender_service.track_application(
            async_test_session, sample_bungalow_analysis.id, lender.id, tracker_data
        )

        assert tracker.id is not None
        assert tracker.application_status == ApplicationStatus.PRE_QUALIFIED
        assert tracker.loan_officer_contact == "John Smith - john@testlender.com"
        assert len(tracker.required_documents) == 3
        assert tracker.notes == "Initial pre-qualification completed"

    @pytest.mark.asyncio
    async def test_update_application_status(
        self, lender_service, async_test_session, sample_bungalow_analysis
    ):
        """Test updating application status"""
        # Create lender and initial tracker
        lender = Lender(
            name="Test Update Lender", lender_type=LenderType.CONVENTIONAL, active=True
        )
        async_test_session.add(lender)
        await async_test_session.commit()
        await async_test_session.refresh(lender)

        from app.models.bungalow_court import (
            ApplicationTrackerCreate,
            ApplicationTrackerUpdate,
        )

        initial_data = ApplicationTrackerCreate(
            bungalow_analysis_id=sample_bungalow_analysis.id,
            lender_id=lender.id,
            application_status=ApplicationStatus.INQUIRY,
        )

        tracker = await lender_service.track_application(
            async_test_session, sample_bungalow_analysis.id, lender.id, initial_data
        )

        # Update status
        update_data = ApplicationTrackerUpdate(
            application_status=ApplicationStatus.APPLICATION_SUBMITTED,
            application_number="APP-123456",
            submitted_documents=["Income docs", "Plans"],
            notes="Application submitted successfully",
        )

        updated_tracker = await lender_service.update_application_status(
            async_test_session, tracker.id, update_data
        )

        assert (
            updated_tracker.application_status
            == ApplicationStatus.APPLICATION_SUBMITTED
        )
        assert updated_tracker.application_number == "APP-123456"
        assert len(updated_tracker.submitted_documents) == 2
        assert updated_tracker.notes == "Application submitted successfully"
        assert updated_tracker.status_updated_at is not None


@pytest.mark.unit
class TestLenderDatabaseOperations:
    """Test lender database CRUD operations"""

    @pytest.mark.asyncio
    async def test_search_lenders_with_filters(self, lender_service, async_test_session):
        """Test lender search with various filters"""
        # Create diverse lenders for filtering tests
        lenders = [
            Lender(
                name="VA Bank",
                lender_type=LenderType.VA_APPROVED,
                va_approved=True,
                specializes_multi_unit=True,
                customer_rating=4.5,
                active=True,
            ),
            Lender(
                name="Credit Union",
                lender_type=LenderType.CREDIT_UNION,
                va_approved=False,
                specializes_tiny_homes=True,
                customer_rating=4.0,
                active=True,
            ),
            Lender(
                name="Inactive Lender",
                lender_type=LenderType.CONVENTIONAL,
                va_approved=True,
                customer_rating=3.5,
                active=False,
            ),
        ]

        for lender in lenders:
            async_test_session.add(lender)
        await async_test_session.commit()

        from app.models.bungalow_court import LenderSearchFilters

        # Test VA approved filter
        filters = LenderSearchFilters(va_approved=True, active_only=True)
        results = await lender_service.search_lenders(async_test_session, filters)

        assert (
            len(results) == 1
        )  # Only "VA Bank" matches (Inactive Lender filtered out)
        assert results[0].name == "VA Bank"

        # Test specialization filter
        filters = LenderSearchFilters(specializes_tiny_homes=True)
        results = await lender_service.search_lenders(async_test_session, filters)

        assert len(results) == 1
        assert results[0].name == "Credit Union"

        # Test rating filter
        filters = LenderSearchFilters(min_rating=4.2)
        results = await lender_service.search_lenders(async_test_session, filters)

        assert len(results) == 1
        assert results[0].name == "VA Bank"
        assert results[0].customer_rating >= 4.2

    @pytest.mark.asyncio
    async def test_add_and_update_lender(self, lender_service, async_test_session):
        """Test adding and updating lenders"""
        from app.models.bungalow_court import LenderCreate, LenderUpdate

        # Add new lender
        new_lender_data = LenderCreate(
            name="New Test Lender",
            lender_type=LenderType.PORTFOLIO,
            va_approved=True,
            specializes_multi_unit=True,
            min_loan_amount=150000,
            max_loan_amount=1000000,
            customer_rating=4.3,
        )

        lender = await lender_service.add_lender(async_test_session, new_lender_data)

        assert lender.id is not None
        assert lender.name == "New Test Lender"
        assert lender.customer_rating == 4.3

        # Update lender
        update_data = LenderUpdate(customer_rating=4.6, max_loan_amount=1200000)

        updated_lender = await lender_service.update_lender(
            async_test_session, lender.id, update_data
        )

        assert updated_lender.customer_rating == 4.6
        assert updated_lender.max_loan_amount == 1200000
        assert updated_lender.name == "New Test Lender"  # Unchanged


@pytest.mark.integration
class TestComplexVALoanScenarios:
    """Test complex VA loan scenarios and edge cases"""

    @pytest.mark.asyncio
    async def test_va_loan_with_existing_entitlement(
        self,
        lender_service,
        async_test_session,
        sample_bungalow_analysis,
        sample_financial_analysis,
    ):
        """Test VA loan calculation with partial remaining entitlement"""
        # Simulate borrower with partial entitlement used
        modified_settings = Mock()
        modified_settings.va_max_eligibility = 300000  # Reduced available entitlement

        with patch("app.services.lender_service.settings", modified_settings):
            va_eligibility = await lender_service.calculate_va_loan_eligibility(
                async_test_session, sample_bungalow_analysis, sample_financial_analysis
            )

        # Should be ineligible due to insufficient remaining entitlement
        assert va_eligibility.eligible == False
        assert va_eligibility.loan_amount <= 300000

        restrictions_text = str(va_eligibility.restrictions)
        assert "exceeds VA limit" in restrictions_text

    @pytest.mark.asyncio
    async def test_va_loan_high_dti_scenario(
        self, lender_service, async_test_session, sample_bungalow_analysis
    ):
        """Test VA loan with high debt-to-income ratio"""
        # Create financial scenario with high payment relative to income
        high_payment_analysis = FinancialAnalysisResponse(
            total_development_cost=920000,
            cost_breakdown={},
            monthly_gross_rental_income=6000,
            monthly_net_operating_income=4800,
            annual_net_operating_income=57600,
            debt_service_coverage_ratio=1.25,
            cash_on_cash_return=0.12,
            loan_to_value_ratio=0.85,  # Higher LTV
            recommended_loan_amount=782000,  # Higher loan amount
            estimated_monthly_payment=6200,  # Higher payment
            break_even_analysis={},
            risk_factors=["High DTI risk"],
            va_loan_compatible=True,
            conventional_loan_options=[],
        )

        va_eligibility = await lender_service.calculate_va_loan_eligibility(
            async_test_session, sample_bungalow_analysis, high_payment_analysis
        )

        # Calculate effective payment after rental offset
        rental_offset = va_eligibility.rental_income_offset
        effective_payment = 6200 - rental_offset
        assumed_income = 8000
        dti_ratio = effective_payment / assumed_income

        # Should flag high DTI if over 41%
        if dti_ratio > 0.41:
            restrictions_text = str(va_eligibility.restrictions)
            assert "DTI ratio" in restrictions_text


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
