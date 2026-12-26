"""
Rules engine for VA loan and tiny house requirements
"""

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional

from app.core.config import settings
from app.models import Lot, ScoreStatus, ZoningData

logger = logging.getLogger(__name__)


@dataclass
class RuleResult:
    """Result of a single rule evaluation"""

    passed: bool
    score: float
    message: str
    category: str


@dataclass
class ScoringResult:
    """Complete scoring result for a lot"""

    total_score: float
    status: ScoreStatus
    va_loan_eligible: bool
    tiny_house_eligible: bool
    passed_checks: List[str]
    failed_checks: List[str]
    warnings: List[str]
    estimated_total_cost: Optional[int]
    estimated_build_cost: Optional[int]
    individual_scores: Dict[str, float]


class TinyHouseRulesEngine:
    """Rules engine for evaluating lots against VA loan and tiny house criteria"""

    def __init__(self):
        self.rules = []
        self._initialize_rules()

    def _initialize_rules(self):
        """Initialize all evaluation rules"""
        self.rules = [
            self._check_zoning_district,
            self._check_minimum_lot_size,
            self._check_va_budget_compliance,
            self._check_tiny_house_size_requirements,
            self._check_foundation_requirements,
            self._check_utilities_access,
            self._check_setback_compliance,
            self._check_coverage_limits,
            self._check_overlay_restrictions,
            self._check_building_moratorium,
        ]

    async def evaluate_lot(
        self, lot: Lot, zoning_data: Optional[ZoningData] = None
    ) -> ScoringResult:
        """
        Evaluate a lot against all rules

        Args:
            lot: Lot to evaluate
            zoning_data: Associated zoning data (if available)

        Returns:
            Complete scoring result
        """
        passed_checks = []
        failed_checks = []
        warnings = []
        individual_scores = {}

        # Calculate estimated costs
        estimated_build_cost = (
            settings.target_house_size_sqft * settings.estimated_build_cost_per_sqft
        )
        estimated_total_cost = lot.price + estimated_build_cost

        # Run all rules
        total_score = 0.0
        rule_count = 0

        for rule in self.rules:
            try:
                result = await rule(lot, zoning_data)
                rule_count += 1

                individual_scores[result.category] = result.score
                total_score += result.score

                if result.passed:
                    passed_checks.append(result.message)
                else:
                    failed_checks.append(result.message)

                # Add warnings for borderline cases
                if result.score < 50 and result.passed:
                    warnings.append(f"Borderline: {result.message}")

            except Exception as e:
                logger.error(f"Error running rule {rule.__name__}: {e}")
                failed_checks.append(f"Rule evaluation error: {rule.__name__}")

        # Calculate final score
        if rule_count > 0:
            total_score = total_score / rule_count
        else:
            total_score = 0.0

        # Determine status
        status = ScoreStatus.FAILED
        va_loan_eligible = False
        tiny_house_eligible = False

        # Zoning is a hard gate: wrong zone or no zoning data = auto-fail
        zoning_score = individual_scores.get("zoning", 0)
        has_valid_zoning = zoning_score > 0

        if has_valid_zoning and total_score >= 70 and len(failed_checks) == 0:
            status = ScoreStatus.PASSED
            va_loan_eligible = self._check_va_eligibility(
                individual_scores, estimated_total_cost
            )
            tiny_house_eligible = self._check_tiny_house_eligibility(
                individual_scores, zoning_data
            )
        elif has_valid_zoning and total_score >= 50 and len(failed_checks) == 0:
            status = ScoreStatus.PENDING

        return ScoringResult(
            total_score=total_score,
            status=status,
            va_loan_eligible=va_loan_eligible,
            tiny_house_eligible=tiny_house_eligible,
            passed_checks=passed_checks,
            failed_checks=failed_checks,
            warnings=warnings,
            estimated_total_cost=estimated_total_cost,
            estimated_build_cost=estimated_build_cost,
            individual_scores=individual_scores,
        )

    async def _check_zoning_district(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check if the zoning district allows single-family detached homes"""
        if not zoning_data:
            return RuleResult(
                passed=False,
                score=0.0,
                message="No zoning data available",
                category="zoning",
            )

        zoning = zoning_data.zoning_district.upper()
        allowed_zones = [z.upper() for z in settings.allowed_zoning]

        if zoning in allowed_zones:
            score = 100.0
            if zoning in ["RS-50", "RS-60"]:  # Smaller lots, slightly preferred
                score = 90.0

            return RuleResult(
                passed=True,
                score=score,
                message=f"Zoning {zoning} allows single-family detached homes",
                category="zoning",
            )
        else:
            return RuleResult(
                passed=False,
                score=0.0,
                message=f"Zoning {zoning} not in allowed zones: {allowed_zones}",
                category="zoning",
            )

    async def _check_minimum_lot_size(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check minimum lot size requirements"""
        if not zoning_data or not zoning_data.lot_area_sqft:
            # Use lot acreage if available
            if lot.acres:
                lot_area_sqft = lot.acres * 43560  # Convert acres to sq ft
            else:
                return RuleResult(
                    passed=False,
                    score=0.0,
                    message="No lot size data available",
                    category="size",
                )
        else:
            lot_area_sqft = zoning_data.lot_area_sqft

        min_size = settings.minimum_lot_size_sqft

        # A zoning district's own minimum lot size (when ArcGIS returns one)
        # is more authoritative than the app-wide default and can be
        # stricter -- e.g. a lot that meets the generic minimum but is
        # still smaller than what its specific district requires.
        if zoning_data and zoning_data.minimum_lot_size:
            min_size = max(min_size, zoning_data.minimum_lot_size)

        if lot_area_sqft >= min_size:
            # Better score for appropriately sized lots (not too big, not too small)
            if lot_area_sqft <= min_size * 2:
                score = 100.0
            else:
                score = 80.0  # Very large lots might have other issues

            return RuleResult(
                passed=True,
                score=score,
                message=f"Lot size {lot_area_sqft:,.0f} sq ft meets minimum {min_size:,} sq ft",
                category="size",
            )
        else:
            return RuleResult(
                passed=False,
                score=0.0,
                message=f"Lot size {lot_area_sqft:,.0f} sq ft below minimum {min_size:,} sq ft",
                category="size",
            )

    async def _check_va_budget_compliance(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check if total project cost fits within VA loan limits"""
        if lot.price <= 0:
            return RuleResult(
                passed=False,
                score=0.0,
                message=f"Lot price ${lot.price:,} is not a valid positive price",
                category="budget",
            )

        estimated_build_cost = (
            settings.target_house_size_sqft * settings.estimated_build_cost_per_sqft
        )
        estimated_total_cost = lot.price + estimated_build_cost
        va_max = settings.va_max_eligibility

        if estimated_total_cost <= va_max:
            # Better score for lots that leave more room in the budget
            budget_utilization = estimated_total_cost / va_max
            if budget_utilization <= 0.8:
                score = 100.0
            elif budget_utilization <= 0.9:
                score = 80.0
            else:
                score = 60.0

            return RuleResult(
                passed=True,
                score=score,
                message=f"Total cost ${estimated_total_cost:,} within VA limit ${va_max:,}",
                category="budget",
            )
        else:
            return RuleResult(
                passed=False,
                score=0.0,
                message=f"Total cost ${estimated_total_cost:,} exceeds VA limit ${va_max:,}",
                category="budget",
            )

    async def _check_tiny_house_size_requirements(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check tiny house size requirements (≤800 sq ft with permanent foundation)"""
        target_size = settings.target_house_size_sqft

        if target_size <= 800:
            if target_size >= 400:  # VA minimum
                return RuleResult(
                    passed=True,
                    score=100.0,
                    message=(
                        f"Target size {target_size} sq ft meets tiny house criteria "
                        f"(≤800 sq ft, ≥400 sq ft VA minimum)"
                    ),
                    category="house_size",
                )
            else:
                return RuleResult(
                    passed=False,
                    score=0.0,
                    message=f"Target size {target_size} sq ft below VA minimum 400 sq ft",
                    category="house_size",
                )
        else:
            return RuleResult(
                passed=False,
                score=0.0,
                message=f"Target size {target_size} sq ft exceeds tiny house limit 800 sq ft",
                category="house_size",
            )

    async def _check_foundation_requirements(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check permanent foundation requirements"""
        # This is mostly a policy check - we always require permanent foundations for VA loans
        return RuleResult(
            passed=True,
            score=100.0,
            message="Permanent foundation required and planned (meets VA requirements)",
            category="foundation",
        )

    async def _check_utilities_access(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check utilities access (simplified check)"""
        # In a real implementation, this would check utility maps or require user input
        # For now, assume lots in established neighborhoods have utilities
        if "brookhaven" in lot.address.lower():
            return RuleResult(
                passed=True,
                score=90.0,
                message="Assumed utilities available in established Brookhaven area",
                category="utilities",
            )
        else:
            return RuleResult(
                passed=True,
                score=70.0,
                message="Utilities access needs verification",
                category="utilities",
            )

    async def _check_setback_compliance(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check setback requirements"""
        if not zoning_data:
            return RuleResult(
                passed=True,
                score=70.0,
                message="Setbacks need verification (no zoning data)",
                category="setbacks",
            )

        # Simplified check - in reality, would need to verify building envelope
        return RuleResult(
            passed=True,
            score=90.0,
            message="Setback compliance assumed for small structure",
            category="setbacks",
        )

    async def _check_coverage_limits(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check lot coverage limits"""
        if not zoning_data or not zoning_data.lot_area_sqft:
            return RuleResult(
                passed=True,
                score=70.0,
                message="Coverage limits need verification (no lot area data)",
                category="coverage",
            )

        # Assume typical 30% coverage limit
        max_coverage = zoning_data.maximum_coverage or 0.3
        house_footprint = settings.target_house_size_sqft  # Assuming single story
        coverage_ratio = house_footprint / zoning_data.lot_area_sqft

        if coverage_ratio <= max_coverage:
            return RuleResult(
                passed=True,
                score=100.0,
                message=f"Coverage {coverage_ratio:.1%} within limit {max_coverage:.1%}",
                category="coverage",
            )
        else:
            return RuleResult(
                passed=False,
                score=0.0,
                message=f"Coverage {coverage_ratio:.1%} exceeds limit {max_coverage:.1%}",
                category="coverage",
            )

    async def _check_overlay_restrictions(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check zoning overlay restrictions"""
        if not zoning_data or not zoning_data.overlay_district:
            return RuleResult(
                passed=True,
                score=100.0,
                message="No overlay restrictions",
                category="overlay",
            )

        overlay = zoning_data.overlay_district.upper()

        # Check for problematic overlays
        problematic_overlays = ["FLOOD", "WETLAND", "MORATORIUM"]

        for problem in problematic_overlays:
            if problem in overlay:
                return RuleResult(
                    passed=False,
                    score=0.0,
                    message=f"Problematic overlay: {overlay}",
                    category="overlay",
                )

        return RuleResult(
            passed=True,
            score=90.0,
            message=f"Overlay {overlay} appears compatible",
            category="overlay",
        )

    async def _check_building_moratorium(
        self, lot: Lot, zoning_data: Optional[ZoningData]
    ) -> RuleResult:
        """Check for building moratoriums"""
        # In a real implementation, would check current city restrictions
        return RuleResult(
            passed=True,
            score=100.0,
            message="No known building moratoriums",
            category="moratorium",
        )

    def _check_va_eligibility(self, scores: Dict[str, float], total_cost: int) -> bool:
        """Determine VA loan eligibility based on scores"""
        required_categories = ["zoning", "size", "budget", "foundation"]

        for category in required_categories:
            if scores.get(category, 0) < 60:
                return False

        return total_cost <= settings.va_max_eligibility

    def _check_tiny_house_eligibility(
        self, scores: Dict[str, float], zoning_data: Optional[ZoningData]
    ) -> bool:
        """Determine tiny house eligibility based on scores"""
        required_categories = ["zoning", "house_size", "foundation"]

        for category in required_categories:
            if scores.get(category, 0) < 80:
                return False

        return True


# Global rules engine instance
rules_engine = TinyHouseRulesEngine()
