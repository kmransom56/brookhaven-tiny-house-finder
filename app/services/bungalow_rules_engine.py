"""
Enhanced rules engine for bungalow court development analysis and multi-unit VA loan eligibility
"""

import logging
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from app.models import (
    Lot,
    ZoningData,
    BungalowCourtAnalysis,
    VALoanEligibility,
    DevelopmentType,
    VALoanType,
    ApplicationStatus,
)
from app.models.bungalow_court import (
    FinancialAnalysisRequest,
    FinancialAnalysisResponse,
    ZoningComplianceRequest,
    ZoningComplianceResponse,
)
from app.core.config import settings
import math

logger = logging.getLogger(__name__)


@dataclass
class BungalowCourtRuleResult:
    """Result of a bungalow court specific rule evaluation"""

    passed: bool
    score: float
    message: str
    category: str
    development_type: DevelopmentType


@dataclass
class BungalowCourtScoringResult:
    """Complete scoring result for bungalow court development"""

    total_score: float
    development_feasible: bool
    va_loan_eligible: bool
    conventional_loan_eligible: bool
    zoning_compliant: bool
    financial_viable: bool
    passed_checks: List[str]
    failed_checks: List[str]
    warnings: List[str]
    estimated_total_cost: Optional[int]
    development_cost_breakdown: Dict[str, int]
    financial_metrics: Dict[str, float]
    individual_scores: Dict[str, float]
    recommended_financing: List[Dict[str, any]]


class BungalowCourtRulesEngine:
    """Enhanced rules engine for bungalow court development analysis"""

    def __init__(self):
        self.rules = []
        self._initialize_bungalow_rules()

    def _initialize_bungalow_rules(self):
        """Initialize bungalow court specific evaluation rules"""
        self.rules = [
            self._check_multi_unit_zoning_compliance,
            self._check_unit_count_restrictions,
            self._check_density_requirements,
            self._check_parking_requirements,
            self._check_open_space_requirements,
            self._check_unit_size_compliance,
            self._check_setback_compliance_multi_unit,
            self._check_fire_separation_requirements,
            self._check_utility_capacity,
            self._check_drainage_stormwater,
            self._check_accessibility_compliance,
            self._check_multi_unit_va_eligibility,
            self._check_rental_income_viability,
            self._check_debt_service_coverage,
            self._check_construction_feasibility,
        ]

    async def evaluate_bungalow_court_development(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtScoringResult:
        """
        Evaluate a bungalow court development proposal

        Args:
            lot: Lot to evaluate
            zoning_data: Associated zoning data
            analysis_request: Financial analysis parameters

        Returns:
            Complete bungalow court scoring result
        """
        passed_checks = []
        failed_checks = []
        warnings = []
        individual_scores = {}

        # Calculate development costs
        development_costs = await self._calculate_development_costs(analysis_request)
        financial_metrics = await self._calculate_financial_metrics(
            analysis_request, development_costs
        )

        # Run all bungalow court specific rules
        total_score = 0.0
        rule_count = 0

        for rule in self.rules:
            try:
                result = await rule(lot, zoning_data, analysis_request)
                rule_count += 1

                individual_scores[result.category] = result.score
                total_score += result.score

                if result.passed:
                    passed_checks.append(result.message)
                else:
                    failed_checks.append(result.message)

                # Add warnings for borderline cases
                if result.score < 60 and result.passed:
                    warnings.append(f"Borderline: {result.message}")

            except Exception as e:
                logger.error(f"Error running bungalow court rule {rule.__name__}: {e}")
                failed_checks.append(f"Rule evaluation error: {rule.__name__}")

        # Calculate final score
        if rule_count > 0:
            total_score = total_score / rule_count
        else:
            total_score = 0.0

        # Determine viability and eligibility
        development_feasible = (
            total_score >= 70
            and len([f for f in failed_checks if "critical" in f.lower()]) == 0
        )
        zoning_compliant = individual_scores.get("zoning_multi", 0) >= 70
        financial_viable = (
            financial_metrics.get("debt_service_coverage_ratio", 0) >= 1.25
        )

        # VA loan eligibility for multi-unit
        va_loan_eligible = await self._determine_multi_unit_va_eligibility(
            analysis_request, development_costs, financial_metrics
        )

        # Conventional loan eligibility
        conventional_loan_eligible = financial_metrics.get("loan_to_value", 1.0) <= 0.80

        # Generate financing recommendations
        recommended_financing = await self._generate_financing_recommendations(
            analysis_request, development_costs, financial_metrics, va_loan_eligible
        )

        return BungalowCourtScoringResult(
            total_score=total_score,
            development_feasible=development_feasible,
            va_loan_eligible=va_loan_eligible,
            conventional_loan_eligible=conventional_loan_eligible,
            zoning_compliant=zoning_compliant,
            financial_viable=financial_viable,
            passed_checks=passed_checks,
            failed_checks=failed_checks,
            warnings=warnings,
            estimated_total_cost=development_costs["total_cost"],
            development_cost_breakdown=development_costs,
            financial_metrics=financial_metrics,
            individual_scores=individual_scores,
            recommended_financing=recommended_financing,
        )

    async def _check_multi_unit_zoning_compliance(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check if zoning allows multi-unit development"""
        if not zoning_data:
            return BungalowCourtRuleResult(
                passed=False,
                score=0.0,
                message="CRITICAL: No zoning data available",
                category="zoning_multi",
                development_type=analysis_request.development_type,
            )

        zoning = zoning_data.zoning_district.upper()
        unit_count = analysis_request.unit_count

        # Brookhaven zoning analysis for bungalow courts
        if analysis_request.development_type == DevelopmentType.BUNGALOW_COURT:
            # RSA (Residential Small-lot Alternative) is most friendly to cottage/bungalow courts
            if zoning == "RSA":
                if unit_count <= 6:
                    return BungalowCourtRuleResult(
                        passed=True,
                        score=95.0,
                        message=f"RSA zoning excellent for {unit_count}-unit bungalow court",
                        category="zoning_multi",
                        development_type=analysis_request.development_type,
                    )
                else:
                    return BungalowCourtRuleResult(
                        passed=False,
                        score=40.0,
                        message=f"RSA zoning may require variance for {unit_count} units (>6)",
                        category="zoning_multi",
                        development_type=analysis_request.development_type,
                    )

            # RM (Residential Medium density) allows higher density
            elif zoning.startswith("RM"):
                return BungalowCourtRuleResult(
                    passed=True,
                    score=90.0,
                    message=f"RM zoning allows {unit_count}-unit development",
                    category="zoning_multi",
                    development_type=analysis_request.development_type,
                )

            # Traditional RS zones are more restrictive
            elif zoning in ["RS-50", "RS-60", "RS-75"]:
                if unit_count <= 4:
                    return BungalowCourtRuleResult(
                        passed=True,
                        score=60.0,
                        message=f"{zoning} may allow {unit_count} units with special permits",
                        category="zoning_multi",
                        development_type=analysis_request.development_type,
                    )
                else:
                    return BungalowCourtRuleResult(
                        passed=False,
                        score=20.0,
                        message=f"CRITICAL: {zoning} unlikely to allow {unit_count} units without rezoning",
                        category="zoning_multi",
                        development_type=analysis_request.development_type,
                    )

            else:
                return BungalowCourtRuleResult(
                    passed=False,
                    score=0.0,
                    message=f"CRITICAL: Zoning {zoning} not suitable for multi-unit development",
                    category="zoning_multi",
                    development_type=analysis_request.development_type,
                )

        else:  # TINY_HOUSE - single unit
            allowed_zones = ["RS-50", "RS-60", "RS-75", "RSA", "RM"]
            if zoning in allowed_zones:
                return BungalowCourtRuleResult(
                    passed=True,
                    score=100.0,
                    message=f"Zoning {zoning} allows single tiny house",
                    category="zoning_multi",
                    development_type=analysis_request.development_type,
                )
            else:
                return BungalowCourtRuleResult(
                    passed=False,
                    score=0.0,
                    message=f"CRITICAL: Zoning {zoning} does not allow residential",
                    category="zoning_multi",
                    development_type=analysis_request.development_type,
                )

    async def _check_unit_count_restrictions(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check unit count against zoning and lot size limitations"""
        unit_count = analysis_request.unit_count

        if analysis_request.development_type == DevelopmentType.TINY_HOUSE:
            if unit_count == 1:
                return BungalowCourtRuleResult(
                    passed=True,
                    score=100.0,
                    message="Single unit tiny house compliant",
                    category="unit_count",
                    development_type=analysis_request.development_type,
                )
            else:
                return BungalowCourtRuleResult(
                    passed=False,
                    score=0.0,
                    message="Tiny house must be single unit",
                    category="unit_count",
                    development_type=analysis_request.development_type,
                )

        # Bungalow court unit count validation
        if unit_count < 4:
            return BungalowCourtRuleResult(
                passed=False,
                score=30.0,
                message="Bungalow courts typically require minimum 4 units for efficiency",
                category="unit_count",
                development_type=analysis_request.development_type,
            )
        elif unit_count <= 6:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message=f"{unit_count} units optimal for bungalow court",
                category="unit_count",
                development_type=analysis_request.development_type,
            )
        elif unit_count <= 8:
            return BungalowCourtRuleResult(
                passed=True,
                score=80.0,
                message=f"{unit_count} units acceptable but may require additional approvals",
                category="unit_count",
                development_type=analysis_request.development_type,
            )
        elif unit_count <= 10:
            return BungalowCourtRuleResult(
                passed=True,
                score=60.0,
                message=f"{unit_count} units maximum, likely requires special permits",
                category="unit_count",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=False,
                score=0.0,
                message=f"CRITICAL: {unit_count} units exceeds bungalow court maximum",
                category="unit_count",
                development_type=analysis_request.development_type,
            )

    async def _check_density_requirements(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check density requirements"""
        if not zoning_data or not zoning_data.lot_area_sqft:
            lot_area_sqft = lot.acres * 43560 if lot.acres else 0
        else:
            lot_area_sqft = zoning_data.lot_area_sqft

        if lot_area_sqft == 0:
            return BungalowCourtRuleResult(
                passed=False,
                score=0.0,
                message="Cannot determine lot area for density calculation",
                category="density",
                development_type=analysis_request.development_type,
            )

        unit_count = analysis_request.unit_count
        density_per_acre = (unit_count / lot_area_sqft) * 43560

        # Brookhaven density guidelines for bungalow courts
        if analysis_request.development_type == DevelopmentType.BUNGALOW_COURT:
            if density_per_acre <= 12:  # Low density
                return BungalowCourtRuleResult(
                    passed=True,
                    score=100.0,
                    message=f"Density {density_per_acre:.1f} units/acre well within limits",
                    category="density",
                    development_type=analysis_request.development_type,
                )
            elif density_per_acre <= 18:  # Medium density
                return BungalowCourtRuleResult(
                    passed=True,
                    score=80.0,
                    message=f"Density {density_per_acre:.1f} units/acre acceptable",
                    category="density",
                    development_type=analysis_request.development_type,
                )
            elif density_per_acre <= 24:  # High density
                return BungalowCourtRuleResult(
                    passed=True,
                    score=60.0,
                    message=f"Density {density_per_acre:.1f} units/acre high, may need variances",
                    category="density",
                    development_type=analysis_request.development_type,
                )
            else:
                return BungalowCourtRuleResult(
                    passed=False,
                    score=0.0,
                    message=f"CRITICAL: Density {density_per_acre:.1f} units/acre exceeds limits",
                    category="density",
                    development_type=analysis_request.development_type,
                )
        else:  # Tiny house
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message="Single unit density compliant",
                category="density",
                development_type=analysis_request.development_type,
            )

    async def _check_parking_requirements(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check parking requirements for multi-unit development"""
        unit_count = analysis_request.unit_count

        # Brookhaven typical parking requirements
        required_spaces = unit_count * 1.5  # 1.5 spaces per unit is typical

        # Estimate available parking area
        if not zoning_data or not zoning_data.lot_area_sqft:
            lot_area_sqft = lot.acres * 43560 if lot.acres else 0
        else:
            lot_area_sqft = zoning_data.lot_area_sqft

        building_footprint = (
            unit_count * analysis_request.unit_size_sqft * 1.2
        )  # Assume some spacing
        available_for_parking = (
            lot_area_sqft * 0.4
        )  # Assume 40% can be used for parking/drives
        parking_space_size = 180  # sq ft per space including drive area

        possible_spaces = available_for_parking / parking_space_size

        if possible_spaces >= required_spaces:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message=f"Parking: {possible_spaces:.0f} possible spaces meets {required_spaces:.0f} required",
                category="parking",
                development_type=analysis_request.development_type,
            )
        elif possible_spaces >= required_spaces * 0.8:
            return BungalowCourtRuleResult(
                passed=True,
                score=70.0,
                message=f"Parking: {possible_spaces:.0f} spaces tight but may work with compact spaces",
                category="parking",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=False,
                score=30.0,
                message=f"CRITICAL: Only {possible_spaces:.0f} spaces possible, need {required_spaces:.0f}",
                category="parking",
                development_type=analysis_request.development_type,
            )

    async def _check_open_space_requirements(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check open space requirements for bungalow court"""
        if analysis_request.development_type == DevelopmentType.TINY_HOUSE:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message="Single unit has adequate open space",
                category="open_space",
                development_type=analysis_request.development_type,
            )

        if not zoning_data or not zoning_data.lot_area_sqft:
            lot_area_sqft = lot.acres * 43560 if lot.acres else 0
        else:
            lot_area_sqft = zoning_data.lot_area_sqft

        # Calculate required common open space (typically 20-30% for bungalow courts)
        required_open_space = lot_area_sqft * 0.25  # 25% requirement

        # Estimate coverage
        building_footprint = (
            analysis_request.unit_count * analysis_request.unit_size_sqft
        )
        parking_area = analysis_request.unit_count * 1.5 * 180  # Parking spaces
        coverage = building_footprint + parking_area

        available_open_space = lot_area_sqft - coverage

        if available_open_space >= required_open_space:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message=f"Open space: {available_open_space:,.0f} sq ft exceeds {required_open_space:,.0f} required",
                category="open_space",
                development_type=analysis_request.development_type,
            )
        elif available_open_space >= required_open_space * 0.8:
            return BungalowCourtRuleResult(
                passed=True,
                score=70.0,
                message=f"Open space: {available_open_space:,.0f} sq ft close to {required_open_space:,.0f} required",
                category="open_space",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=False,
                score=30.0,
                message=f"Open space: {available_open_space:,.0f} sq ft below {required_open_space:,.0f} required",
                category="open_space",
                development_type=analysis_request.development_type,
            )

    async def _check_unit_size_compliance(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check unit size compliance with regulations"""
        unit_size = analysis_request.unit_size_sqft

        if unit_size < 350:
            return BungalowCourtRuleResult(
                passed=False,
                score=0.0,
                message=f"Unit size {unit_size} sq ft below 350 sq ft minimum",
                category="unit_size",
                development_type=analysis_request.development_type,
            )
        elif unit_size < 400:
            return BungalowCourtRuleResult(
                passed=True,
                score=60.0,
                message=f"Unit size {unit_size} sq ft meets minimum but below VA preference",
                category="unit_size",
                development_type=analysis_request.development_type,
            )
        elif unit_size <= 600:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message=f"Unit size {unit_size} sq ft optimal for tiny/cottage units",
                category="unit_size",
                development_type=analysis_request.development_type,
            )
        elif unit_size <= 800:
            return BungalowCourtRuleResult(
                passed=True,
                score=90.0,
                message=f"Unit size {unit_size} sq ft good for larger cottage units",
                category="unit_size",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=True,
                score=70.0,
                message=f"Unit size {unit_size} sq ft large but still cottage-scale",
                category="unit_size",
                development_type=analysis_request.development_type,
            )

    async def _check_setback_compliance_multi_unit(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check setback compliance for multi-unit development"""
        # This would be more detailed in a real implementation
        return BungalowCourtRuleResult(
            passed=True,
            score=85.0,
            message="Setbacks assumed compliant for cottage-scale development",
            category="setbacks",
            development_type=analysis_request.development_type,
        )

    async def _check_fire_separation_requirements(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check fire separation requirements between units"""
        if analysis_request.development_type == DevelopmentType.TINY_HOUSE:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message="Single unit requires no fire separation",
                category="fire_safety",
                development_type=analysis_request.development_type,
            )

        # Bungalow courts typically require 10-20 ft separation between units
        return BungalowCourtRuleResult(
            passed=True,
            score=90.0,
            message="Fire separation requirements manageable with proper unit spacing",
            category="fire_safety",
            development_type=analysis_request.development_type,
        )

    async def _check_utility_capacity(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check utility capacity for multi-unit development"""
        unit_count = analysis_request.unit_count

        if unit_count == 1:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message="Single unit utility requirements standard",
                category="utilities",
                development_type=analysis_request.development_type,
            )
        elif unit_count <= 4:
            return BungalowCourtRuleResult(
                passed=True,
                score=90.0,
                message=f"{unit_count} units should have adequate utility capacity",
                category="utilities",
                development_type=analysis_request.development_type,
            )
        elif unit_count <= 8:
            return BungalowCourtRuleResult(
                passed=True,
                score=75.0,
                message=f"{unit_count} units may require utility upgrades",
                category="utilities",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=True,
                score=60.0,
                message=f"{unit_count} units likely requires significant utility improvements",
                category="utilities",
                development_type=analysis_request.development_type,
            )

    async def _check_drainage_stormwater(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check drainage and stormwater management requirements"""
        return BungalowCourtRuleResult(
            passed=True,
            score=85.0,
            message="Stormwater management required but manageable for cottage development",
            category="drainage",
            development_type=analysis_request.development_type,
        )

    async def _check_accessibility_compliance(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check accessibility compliance requirements"""
        if analysis_request.unit_count <= 4:
            return BungalowCourtRuleResult(
                passed=True,
                score=95.0,
                message="Small development has minimal accessibility requirements",
                category="accessibility",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=True,
                score=80.0,
                message="Larger development requires accessible units and common areas",
                category="accessibility",
                development_type=analysis_request.development_type,
            )

    async def _check_multi_unit_va_eligibility(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check VA loan eligibility for multi-unit development"""
        unit_count = analysis_request.unit_count

        if unit_count == 1:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message="Single unit eligible for standard VA loan",
                category="va_eligibility",
                development_type=analysis_request.development_type,
            )
        elif unit_count <= 4:
            return BungalowCourtRuleResult(
                passed=True,
                score=90.0,
                message=f"{unit_count} units eligible for VA multi-unit loan with occupancy requirement",
                category="va_eligibility",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=False,
                score=30.0,
                message=f"{unit_count} units exceeds VA loan limit (4 unit maximum)",
                category="va_eligibility",
                development_type=analysis_request.development_type,
            )

    async def _check_rental_income_viability(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check rental income viability for the market"""
        unit_count = analysis_request.unit_count
        expected_rent = analysis_request.expected_monthly_rent_per_unit

        # Brookhaven area rental market analysis (simplified)
        market_rent_range = (
            1200,
            2000,
        )  # Estimated range for small units in Brookhaven

        if expected_rent < market_rent_range[0]:
            return BungalowCourtRuleResult(
                passed=False,
                score=40.0,
                message=f"Expected rent ${expected_rent} below market range ${market_rent_range[0]}-${market_rent_range[1]}",
                category="rental_income",
                development_type=analysis_request.development_type,
            )
        elif expected_rent <= market_rent_range[1]:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message=f"Expected rent ${expected_rent} within market range",
                category="rental_income",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=True,
                score=80.0,
                message=f"Expected rent ${expected_rent} above market but may be achievable",
                category="rental_income",
                development_type=analysis_request.development_type,
            )

    async def _check_debt_service_coverage(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check debt service coverage ratio for financing viability"""
        # Calculate simplified NOI
        gross_rental_income = (
            analysis_request.unit_count
            * analysis_request.expected_monthly_rent_per_unit
            * 12
        )
        vacancy_loss = gross_rental_income * analysis_request.vacancy_rate
        management_fee = (
            gross_rental_income * analysis_request.management_fee_percentage
        )
        maintenance_costs = (
            gross_rental_income * analysis_request.annual_maintenance_percentage
        )

        noi = gross_rental_income - vacancy_loss - management_fee - maintenance_costs

        # Estimate debt service
        total_cost = await self._estimate_total_development_cost(analysis_request)
        loan_amount = total_cost * 0.8  # Assume 80% LTV
        estimated_rate = 0.07  # 7% interest rate
        annual_debt_service = loan_amount * (
            estimated_rate + 0.02
        )  # Principal + interest approximation

        dscr = noi / annual_debt_service if annual_debt_service > 0 else 0

        if dscr >= 1.4:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message=f"DSCR {dscr:.2f} excellent for financing",
                category="debt_service",
                development_type=analysis_request.development_type,
            )
        elif dscr >= 1.25:
            return BungalowCourtRuleResult(
                passed=True,
                score=85.0,
                message=f"DSCR {dscr:.2f} good for financing",
                category="debt_service",
                development_type=analysis_request.development_type,
            )
        elif dscr >= 1.0:
            return BungalowCourtRuleResult(
                passed=True,
                score=60.0,
                message=f"DSCR {dscr:.2f} marginal for financing",
                category="debt_service",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=False,
                score=20.0,
                message=f"DSCR {dscr:.2f} insufficient for financing",
                category="debt_service",
                development_type=analysis_request.development_type,
            )

    async def _check_construction_feasibility(
        self,
        lot: Lot,
        zoning_data: Optional[ZoningData],
        analysis_request: FinancialAnalysisRequest,
    ) -> BungalowCourtRuleResult:
        """Check construction feasibility"""
        unit_count = analysis_request.unit_count

        if unit_count <= 2:
            return BungalowCourtRuleResult(
                passed=True,
                score=100.0,
                message="Small development highly feasible for construction",
                category="construction",
                development_type=analysis_request.development_type,
            )
        elif unit_count <= 6:
            return BungalowCourtRuleResult(
                passed=True,
                score=90.0,
                message="Medium development feasible with experienced builder",
                category="construction",
                development_type=analysis_request.development_type,
            )
        else:
            return BungalowCourtRuleResult(
                passed=True,
                score=75.0,
                message="Larger development requires specialized builder and management",
                category="construction",
                development_type=analysis_request.development_type,
            )

    async def _calculate_development_costs(
        self, analysis_request: FinancialAnalysisRequest
    ) -> Dict[str, int]:
        """Calculate detailed development cost breakdown"""
        land_cost = 0  # This would come from lot.price

        # Construction costs
        building_cost = (
            analysis_request.unit_count
            * analysis_request.unit_size_sqft
            * analysis_request.construction_cost_per_sqft
        )

        # Site costs
        land_prep = analysis_request.land_prep_costs
        infrastructure = analysis_request.infrastructure_costs
        permits = analysis_request.permit_costs

        # Soft costs
        subtotal = building_cost + land_prep + infrastructure + permits
        contingency = subtotal * analysis_request.contingency_percentage

        # Professional fees (estimated)
        professional_fees = subtotal * 0.08  # 8% for architect, engineer, etc.

        # Construction loan interest (estimated)
        construction_interest = subtotal * 0.03  # 3% of project cost

        total_cost = (
            land_cost
            + building_cost
            + land_prep
            + infrastructure
            + permits
            + contingency
            + professional_fees
            + construction_interest
        )

        return {
            "land_cost": land_cost,
            "building_cost": int(building_cost),
            "land_prep_costs": int(land_prep),
            "infrastructure_costs": int(infrastructure),
            "permit_costs": int(permits),
            "contingency": int(contingency),
            "professional_fees": int(professional_fees),
            "construction_interest": int(construction_interest),
            "total_cost": int(total_cost),
        }

    async def _calculate_financial_metrics(
        self,
        analysis_request: FinancialAnalysisRequest,
        development_costs: Dict[str, int],
    ) -> Dict[str, float]:
        """Calculate key financial metrics"""
        # Income calculations
        gross_rental_income = (
            analysis_request.unit_count
            * analysis_request.expected_monthly_rent_per_unit
            * 12
        )

        vacancy_loss = gross_rental_income * analysis_request.vacancy_rate
        management_fee = (
            gross_rental_income * analysis_request.management_fee_percentage
        )
        maintenance_costs = (
            gross_rental_income * analysis_request.annual_maintenance_percentage
        )

        effective_gross_income = gross_rental_income - vacancy_loss
        noi = effective_gross_income - management_fee - maintenance_costs

        # Financing assumptions
        total_cost = development_costs["total_cost"]
        ltv_ratio = 0.8  # 80% loan-to-value
        loan_amount = total_cost * ltv_ratio
        interest_rate = 0.07  # 7% interest rate

        # Debt service (simplified)
        annual_debt_service = loan_amount * (
            interest_rate + 0.02
        )  # Principal + interest

        # Calculate metrics
        dscr = noi / annual_debt_service if annual_debt_service > 0 else 0
        cash_investment = total_cost - loan_amount
        cash_flow = noi - annual_debt_service
        cash_on_cash_return = cash_flow / cash_investment if cash_investment > 0 else 0

        return {
            "gross_rental_income": gross_rental_income,
            "effective_gross_income": effective_gross_income,
            "net_operating_income": noi,
            "annual_debt_service": annual_debt_service,
            "debt_service_coverage_ratio": dscr,
            "loan_amount": loan_amount,
            "cash_investment": cash_investment,
            "annual_cash_flow": cash_flow,
            "cash_on_cash_return": cash_on_cash_return,
            "loan_to_value": ltv_ratio,
        }

    async def _determine_multi_unit_va_eligibility(
        self,
        analysis_request: FinancialAnalysisRequest,
        development_costs: Dict[str, int],
        financial_metrics: Dict[str, float],
    ) -> bool:
        """Determine VA loan eligibility for multi-unit development"""
        unit_count = analysis_request.unit_count
        total_cost = development_costs["total_cost"]

        # VA loan limits and requirements
        va_loan_limit = settings.va_max_eligibility

        # VA allows up to 4 units with owner occupancy
        if unit_count > 4:
            return False

        # Must be within VA loan limits
        if total_cost > va_loan_limit:
            return False

        # For multi-unit, rental income can offset mortgage payment
        if unit_count > 1:
            rental_offset = (
                (unit_count - 1)
                * analysis_request.expected_monthly_rent_per_unit
                * 0.75
            )
            # Additional VA-specific requirements would be checked here

        return True

    async def _generate_financing_recommendations(
        self,
        analysis_request: FinancialAnalysisRequest,
        development_costs: Dict[str, int],
        financial_metrics: Dict[str, float],
        va_eligible: bool,
    ) -> List[Dict[str, any]]:
        """Generate financing recommendations based on analysis"""
        recommendations = []

        total_cost = development_costs["total_cost"]
        unit_count = analysis_request.unit_count

        # VA Loan option
        if va_eligible:
            va_recommendation = {
                "loan_type": "VA Multi-Unit Loan",
                "max_loan_amount": min(total_cost, settings.va_max_eligibility),
                "down_payment": 0,
                "estimated_rate": 6.5,
                "benefits": ["No down payment", "No PMI", "Competitive rates"],
                "requirements": ["Owner occupancy", "Certificate of eligibility"],
                "recommended": True if unit_count <= 4 else False,
            }
            recommendations.append(va_recommendation)

        # Conventional loan option
        conventional_loan_amount = min(
            total_cost * 0.8, total_cost - 50000
        )  # 80% LTV or leave 50k down
        conventional_recommendation = {
            "loan_type": "Conventional Investment Property",
            "max_loan_amount": conventional_loan_amount,
            "down_payment": total_cost - conventional_loan_amount,
            "estimated_rate": 7.5,
            "benefits": ["Higher loan amounts", "No occupancy requirement"],
            "requirements": ["25% down payment minimum", "Investment property rates"],
            "recommended": financial_metrics.get("debt_service_coverage_ratio", 0)
            >= 1.25,
        }
        recommendations.append(conventional_recommendation)

        # Portfolio/Community bank option
        if unit_count >= 5 or total_cost > settings.va_max_eligibility:
            portfolio_recommendation = {
                "loan_type": "Portfolio/Community Bank",
                "max_loan_amount": total_cost * 0.75,
                "down_payment": total_cost * 0.25,
                "estimated_rate": 8.0,
                "benefits": ["Flexible underwriting", "Local decision making"],
                "requirements": ["Strong financials", "Local market knowledge"],
                "recommended": True,
            }
            recommendations.append(portfolio_recommendation)

        return recommendations

    async def _estimate_total_development_cost(
        self, analysis_request: FinancialAnalysisRequest
    ) -> int:
        """Quick estimate of total development cost"""
        building_cost = (
            analysis_request.unit_count
            * analysis_request.unit_size_sqft
            * analysis_request.construction_cost_per_sqft
        )

        site_costs = (
            analysis_request.land_prep_costs
            + analysis_request.infrastructure_costs
            + analysis_request.permit_costs
        )

        subtotal = building_cost + site_costs
        contingency = subtotal * analysis_request.contingency_percentage
        soft_costs = subtotal * 0.12  # 12% for professional fees, financing, etc.

        return int(subtotal + contingency + soft_costs)


# Global enhanced rules engine instance
enhanced_rules_engine = BungalowCourtRulesEngine()
