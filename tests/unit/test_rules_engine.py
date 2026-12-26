"""
Unit tests for the VA loan and tiny house rules engine

Tests cover:
- VA loan eligibility validation
- Tiny house requirement validation  
- Individual rule evaluation
- Scoring accuracy
- Edge cases and boundary conditions
"""

import pytest
import asyncio
from unittest.mock import Mock, patch, AsyncMock
from app.services.rules_engine import (
    TinyHouseRulesEngine,
    RuleResult,
    ScoringResult,
    ScoreStatus,
)
from app.models import Lot, ZoningData, LotStatus, ZoningType
from app.core.config import settings
from tests.fixtures.test_data import (
    sample_lot_data,
    valid_tiny_house_lot,
    overpriced_lot,
    tiny_lot,
    problematic_zoning_lot,
    rs60_zoning_data,
    commercial_zoning_data,
    flood_zone_overlay_data,
    small_lot_zoning_data,
    edge_case_scenarios,
)


class TestTinyHouseRulesEngine:
    """Test suite for the TinyHouseRulesEngine"""

    @pytest.fixture
    def rules_engine(self):
        """Create a rules engine instance for testing"""
        return TinyHouseRulesEngine()

    @pytest.mark.asyncio
    async def test_valid_lot_passes_all_requirements(
        self, rules_engine, valid_tiny_house_lot, rs60_zoning_data
    ):
        """Test that a valid lot passes all VA loan and tiny house requirements"""
        result = await rules_engine.evaluate_lot(valid_tiny_house_lot, rs60_zoning_data)

        assert result.status == ScoreStatus.PASSED
        assert result.va_loan_eligible is True
        assert result.tiny_house_eligible is True
        assert result.total_score >= 70
        assert len(result.failed_checks) == 0
        assert (
            "Zoning RS-60 allows single-family detached homes" in result.passed_checks
        )
        assert result.estimated_total_cost <= settings.va_max_eligibility

    @pytest.mark.asyncio
    async def test_overpriced_lot_fails_va_budget(
        self, rules_engine, overpriced_lot, rs60_zoning_data
    ):
        """Test that an overpriced lot fails VA budget requirements"""
        result = await rules_engine.evaluate_lot(overpriced_lot, rs60_zoning_data)

        assert result.va_loan_eligible is False
        assert result.status in [ScoreStatus.FAILED, ScoreStatus.PENDING]
        assert result.estimated_total_cost > settings.va_max_eligibility
        assert any("exceeds VA limit" in check for check in result.failed_checks)

    @pytest.mark.asyncio
    async def test_tiny_lot_fails_size_requirements(
        self, rules_engine, tiny_lot, small_lot_zoning_data
    ):
        """Test that a lot below minimum size fails requirements"""
        result = await rules_engine.evaluate_lot(tiny_lot, small_lot_zoning_data)

        assert result.status == ScoreStatus.FAILED
        assert result.tiny_house_eligible is False
        assert any("below minimum" in check for check in result.failed_checks)

    @pytest.mark.asyncio
    async def test_commercial_zoning_fails(
        self, rules_engine, problematic_zoning_lot, commercial_zoning_data
    ):
        """Test that commercial zoning fails residential requirements"""
        result = await rules_engine.evaluate_lot(
            problematic_zoning_lot, commercial_zoning_data
        )

        assert result.status == ScoreStatus.FAILED
        assert result.tiny_house_eligible is False
        assert any("not in allowed zones" in check for check in result.failed_checks)

    @pytest.mark.asyncio
    async def test_flood_zone_overlay_fails(
        self, rules_engine, valid_tiny_house_lot, flood_zone_overlay_data
    ):
        """Test that flood zone overlay fails requirements"""
        result = await rules_engine.evaluate_lot(
            valid_tiny_house_lot, flood_zone_overlay_data
        )

        assert any("Problematic overlay" in check for check in result.failed_checks)

    @pytest.mark.asyncio
    async def test_no_zoning_data_handling(self, rules_engine, valid_tiny_house_lot):
        """Test handling when no zoning data is available"""
        result = await rules_engine.evaluate_lot(valid_tiny_house_lot, None)

        assert result.status in [ScoreStatus.FAILED, ScoreStatus.PENDING]
        assert any(
            "No zoning data available" in check for check in result.failed_checks
        )

    @pytest.mark.asyncio
    async def test_boundary_conditions(self, rules_engine, edge_case_scenarios):
        """Test boundary conditions for lot sizing and pricing"""
        boundary_tests = edge_case_scenarios["boundary_conditions"]

        for test_name, test_data in boundary_tests.items():
            # Create test lot with boundary conditions
            lot_data = {
                "address": f"Test {test_name}",
                "price": test_data["price"],
                "acres": test_data["acres"],
                "lat": 33.8659,
                "lon": -84.3370,
                "source_url": "https://test.com",
                "source_platform": "test",
            }

            test_lot = Lot(**lot_data)

            # Create appropriate zoning data
            lot_area_sqft = test_data["acres"] * 43560
            zoning_data = ZoningData(
                lot_id=1, zoning_district="RS-60", lot_area_sqft=lot_area_sqft
            )

            result = await rules_engine.evaluate_lot(test_lot, zoning_data)

            if test_data["expected_pass"]:
                assert (
                    result.status == ScoreStatus.PASSED
                ), f"Test {test_name} should pass but failed"
            else:
                assert (
                    result.status == ScoreStatus.FAILED
                ), f"Test {test_name} should fail but passed"


class TestIndividualRules:
    """Test individual rule components"""

    @pytest.fixture
    def rules_engine(self):
        return TinyHouseRulesEngine()

    @pytest.mark.asyncio
    async def test_zoning_district_rule(self, rules_engine):
        """Test the zoning district validation rule"""

        # Test valid zoning
        valid_zoning = ZoningData(lot_id=1, zoning_district="RS-60")
        result = await rules_engine._check_zoning_district(Mock(), valid_zoning)

        assert result.passed is True
        assert result.score > 0
        assert "allows single-family detached homes" in result.message

        # Test invalid zoning
        invalid_zoning = ZoningData(lot_id=1, zoning_district="C-1")
        result = await rules_engine._check_zoning_district(Mock(), invalid_zoning)

        assert result.passed is False
        assert result.score == 0
        assert "not in allowed zones" in result.message

    @pytest.mark.asyncio
    async def test_minimum_lot_size_rule(self, rules_engine):
        """Test the minimum lot size validation rule"""

        # Test adequate size
        adequate_zoning = ZoningData(
            lot_id=1, zoning_district="RS-60", lot_area_sqft=8000
        )
        result = await rules_engine._check_minimum_lot_size(Mock(), adequate_zoning)

        assert result.passed is True
        assert result.score > 0
        assert "meets minimum" in result.message

        # Test inadequate size
        small_zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=4000)
        result = await rules_engine._check_minimum_lot_size(Mock(), small_zoning)

        assert result.passed is False
        assert result.score == 0
        assert "below minimum" in result.message

    @pytest.mark.asyncio
    async def test_va_budget_compliance_rule(self, rules_engine):
        """Test VA budget compliance rule"""

        # Test affordable lot
        affordable_lot = Mock()
        affordable_lot.price = 200000

        result = await rules_engine._check_va_budget_compliance(affordable_lot, Mock())

        assert result.passed is True
        assert result.score > 0
        assert "within VA limit" in result.message

        # Test expensive lot
        expensive_lot = Mock()
        expensive_lot.price = 500000  # Will exceed VA limit with build costs

        result = await rules_engine._check_va_budget_compliance(expensive_lot, Mock())

        assert result.passed is False
        assert result.score == 0
        assert "exceeds VA limit" in result.message

    @pytest.mark.asyncio
    async def test_tiny_house_size_requirements(self, rules_engine):
        """Test tiny house size requirements rule"""

        # Test with valid tiny house size (should use settings)
        result = await rules_engine._check_tiny_house_size_requirements(Mock(), Mock())

        # Assuming default settings.target_house_size_sqft = 700
        if settings.target_house_size_sqft <= 800:
            assert result.passed is True
            assert result.score > 0
            assert "meets tiny house criteria" in result.message

    @pytest.mark.asyncio
    async def test_foundation_requirements(self, rules_engine):
        """Test permanent foundation requirements"""

        # This rule should always pass for our system
        result = await rules_engine._check_foundation_requirements(Mock(), Mock())

        assert result.passed is True
        assert result.score == 100.0
        assert "Permanent foundation required and planned" in result.message

    @pytest.mark.asyncio
    async def test_utilities_access(self, rules_engine):
        """Test utilities access rule"""

        # Test Brookhaven address
        brookhaven_lot = Mock()
        brookhaven_lot.address = "123 Main St, Brookhaven, GA"

        result = await rules_engine._check_utilities_access(brookhaven_lot, Mock())

        assert result.passed is True
        assert result.score >= 70
        assert "Brookhaven" in result.message

        # Test non-Brookhaven address
        other_lot = Mock()
        other_lot.address = "456 Oak St, Atlanta, GA"

        result = await rules_engine._check_utilities_access(other_lot, Mock())

        assert result.passed is True
        assert result.score >= 70
        assert "needs verification" in result.message

    @pytest.mark.asyncio
    async def test_coverage_limits_rule(self, rules_engine):
        """Test lot coverage limits rule"""

        # Test lot with adequate coverage
        adequate_zoning = ZoningData(
            lot_id=1, zoning_district="RS-60", lot_area_sqft=10000, maximum_coverage=0.3
        )

        result = await rules_engine._check_coverage_limits(Mock(), adequate_zoning)

        # With default 700 sq ft house on 10000 sq ft lot = 7% coverage
        assert result.passed is True
        assert result.score > 0

        # Test lot with inadequate coverage
        small_zoning = ZoningData(
            lot_id=1,
            zoning_district="RS-60",
            lot_area_sqft=2000,  # 700 sq ft house would be 35% coverage
            maximum_coverage=0.3,  # 30% limit
        )

        result = await rules_engine._check_coverage_limits(Mock(), small_zoning)

        assert result.passed is False
        assert result.score == 0
        assert "exceeds limit" in result.message

    @pytest.mark.asyncio
    async def test_overlay_restrictions_rule(self, rules_engine):
        """Test zoning overlay restrictions rule"""

        # Test no overlay
        no_overlay = ZoningData(
            lot_id=1, zoning_district="RS-60", overlay_district=None
        )
        result = await rules_engine._check_overlay_restrictions(Mock(), no_overlay)

        assert result.passed is True
        assert result.score == 100.0
        assert "No overlay restrictions" in result.message

        # Test compatible overlay
        compatible_overlay = ZoningData(
            lot_id=1, zoning_district="RS-60", overlay_district="HISTORIC"
        )
        result = await rules_engine._check_overlay_restrictions(
            Mock(), compatible_overlay
        )

        assert result.passed is True
        assert result.score >= 70
        assert "appears compatible" in result.message

        # Test problematic overlay
        flood_overlay = ZoningData(
            lot_id=1, zoning_district="RS-60", overlay_district="FLOOD-ZONE"
        )
        result = await rules_engine._check_overlay_restrictions(Mock(), flood_overlay)

        assert result.passed is False
        assert result.score == 0
        assert "Problematic overlay" in result.message


class TestScoringAccuracy:
    """Test scoring calculation accuracy and consistency"""

    @pytest.fixture
    def rules_engine(self):
        return TinyHouseRulesEngine()

    @pytest.mark.asyncio
    async def test_score_calculation_accuracy(self, rules_engine):
        """Test that scores are calculated accurately"""

        # Create a lot that should get specific scores
        test_lot = Lot(
            address="123 Test St, Brookhaven, GA",
            price=200000,  # Should score well on budget
            acres=0.2,  # Should score well on size
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com",
            source_platform="test",
        )

        test_zoning = ZoningData(
            lot_id=1,
            zoning_district="RS-60",  # Should score perfectly on zoning
            lot_area_sqft=8712,  # 0.2 acres
            maximum_coverage=0.3,
        )

        result = await rules_engine.evaluate_lot(test_lot, test_zoning)

        # Verify score components are reasonable
        assert 0 <= result.total_score <= 100
        assert result.individual_scores["zoning"] > 80  # Good zoning should score high
        assert (
            result.individual_scores["budget"] > 60
        )  # Reasonable price should score well
        assert result.individual_scores["size"] > 80  # Good size should score high

    @pytest.mark.asyncio
    async def test_score_consistency(self, rules_engine):
        """Test that identical lots get identical scores"""

        lot1 = Lot(
            address="123 Test St, Brookhaven, GA",
            price=150000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com",
            source_platform="test",
        )

        lot2 = Lot(
            address="456 Other St, Brookhaven, GA",  # Different address
            price=150000,  # Same price
            acres=0.25,  # Same size
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test2.com",
            source_platform="test",
        )

        zoning1 = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=10890)
        zoning2 = ZoningData(lot_id=2, zoning_district="RS-60", lot_area_sqft=10890)

        result1 = await rules_engine.evaluate_lot(lot1, zoning1)
        result2 = await rules_engine.evaluate_lot(lot2, zoning2)

        # Scores should be identical for identical characteristics
        assert abs(result1.total_score - result2.total_score) < 0.1
        assert result1.va_loan_eligible == result2.va_loan_eligible
        assert result1.tiny_house_eligible == result2.tiny_house_eligible

    @pytest.mark.asyncio
    async def test_progressive_scoring(self, rules_engine):
        """Test that better lots get progressively better scores"""

        # Create lots with progressively better characteristics
        cheap_lot = Lot(
            address="100 Cheap St",
            price=100000,
            acres=0.15,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com",
            source_platform="test",
        )

        medium_lot = Lot(
            address="200 Medium St",
            price=150000,
            acres=0.20,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com",
            source_platform="test",
        )

        expensive_lot = Lot(
            address="300 Expensive St",
            price=250000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com",
            source_platform="test",
        )

        good_zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=8712)

        cheap_result = await rules_engine.evaluate_lot(cheap_lot, good_zoning)
        medium_result = await rules_engine.evaluate_lot(medium_lot, good_zoning)
        expensive_result = await rules_engine.evaluate_lot(expensive_lot, good_zoning)

        # Cheaper lot should generally score better (assuming still within VA limits)
        if all(r.va_loan_eligible for r in [cheap_result, medium_result]):
            assert (
                cheap_result.individual_scores["budget"]
                >= medium_result.individual_scores["budget"]
            )

        # Larger lot should score better on size (within reason)
        assert (
            medium_result.individual_scores["size"]
            >= cheap_result.individual_scores["size"]
        )


class TestErrorHandling:
    """Test error handling and edge cases in rules engine"""

    @pytest.fixture
    def rules_engine(self):
        return TinyHouseRulesEngine()

    @pytest.mark.asyncio
    async def test_missing_lot_data_handling(self, rules_engine):
        """Test handling of lots with missing data"""

        # Lot with missing price
        incomplete_lot = Lot(
            address="Test St",
            price=0,  # Missing/invalid price
            acres=0.25,
            lat=None,  # Missing coordinates
            lon=None,
            source_url="https://test.com",
            source_platform="test",
        )

        result = await rules_engine.evaluate_lot(incomplete_lot, None)

        # Should handle gracefully and provide meaningful feedback
        assert isinstance(result, ScoringResult)
        assert len(result.failed_checks) > 0 or len(result.warnings) > 0

    @pytest.mark.asyncio
    async def test_invalid_zoning_data_handling(self, rules_engine):
        """Test handling of invalid or corrupted zoning data"""

        test_lot = Lot(
            address="123 Test St",
            price=150000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com",
            source_platform="test",
        )

        # Zoning data with invalid values
        invalid_zoning = ZoningData(
            lot_id=1,
            zoning_district="",  # Empty zoning
            lot_area_sqft=-1000,  # Negative area
            maximum_coverage=1.5,  # Invalid coverage ratio
        )

        result = await rules_engine.evaluate_lot(test_lot, invalid_zoning)

        # Should handle gracefully
        assert isinstance(result, ScoringResult)
        assert result.status in [ScoreStatus.FAILED, ScoreStatus.PENDING]

    @pytest.mark.asyncio
    async def test_rule_evaluation_exception_handling(self, rules_engine):
        """Test that rule evaluation exceptions are handled properly"""

        # Mock a rule that raises an exception
        original_rule = rules_engine._check_zoning_district

        async def failing_rule(lot, zoning_data):
            raise ValueError("Test exception")

        rules_engine._check_zoning_district = failing_rule
        rules_engine._initialize_rules()  # rebuild self.rules to pick up the patch

        try:
            test_lot = Lot(
                address="123 Test St",
                price=150000,
                acres=0.25,
                lat=33.8659,
                lon=-84.3370,
                source_url="https://test.com",
                source_platform="test",
            )

            result = await rules_engine.evaluate_lot(test_lot, None)

            # Should handle the exception gracefully
            assert isinstance(result, ScoringResult)
            assert any(
                "Rule evaluation error" in check for check in result.failed_checks
            )

        finally:
            # Restore original rule
            rules_engine._check_zoning_district = original_rule
            rules_engine._initialize_rules()

    @pytest.mark.asyncio
    async def test_extreme_values_handling(self, rules_engine):
        """Test handling of extreme values"""

        extreme_lot = Lot(
            address="Extreme Test",
            price=999999999,  # Extremely high price
            acres=1000.0,  # Extremely large lot
            lat=90.0,  # Edge of valid latitude
            lon=180.0,  # Edge of valid longitude
            source_url="https://test.com",
            source_platform="test",
        )

        extreme_zoning = ZoningData(
            lot_id=1,
            zoning_district="RS-60",
            lot_area_sqft=43560000,  # 1000 acres in sq ft
            maximum_coverage=0.001,  # Very low coverage limit
        )

        result = await rules_engine.evaluate_lot(extreme_lot, extreme_zoning)

        # Should handle extreme values without crashing
        assert isinstance(result, ScoringResult)
        assert 0 <= result.total_score <= 100


class TestConfigurationSensitivity:
    """Test how rules engine responds to configuration changes"""

    @pytest.fixture
    def rules_engine(self):
        return TinyHouseRulesEngine()

    @pytest.mark.asyncio
    async def test_va_limit_configuration_impact(self, rules_engine):
        """Test that changing VA limits affects scoring appropriately"""

        test_lot = Lot(
            address="123 Config Test St",
            price=300000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com",
            source_platform="test",
        )

        test_zoning = ZoningData(lot_id=1, zoning_district="RS-60", lot_area_sqft=10890)

        # Test with original settings
        original_limit = settings.va_max_eligibility
        result1 = await rules_engine.evaluate_lot(test_lot, test_zoning)

        # Temporarily modify settings (in a real test environment)
        # This would require proper configuration management
        # For this test, we'll verify the logic responds to different scenarios

        estimated_build_cost = (
            settings.target_house_size_sqft * settings.estimated_build_cost_per_sqft
        )
        total_cost = test_lot.price + estimated_build_cost

        # Verify that the VA eligibility is correctly determined
        expected_eligible = total_cost <= settings.va_max_eligibility
        assert result1.va_loan_eligible == expected_eligible

    @pytest.mark.asyncio
    async def test_house_size_configuration_impact(self, rules_engine):
        """Test that changing target house size affects scoring"""

        # This would test how different target sizes affect the scoring
        # Since the configuration is global, we verify that the current
        # settings produce expected behavior

        test_lot = Lot(
            address="123 Size Test St",
            price=150000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com",
            source_platform="test",
        )

        result = await rules_engine._check_tiny_house_size_requirements(test_lot, None)

        # Should pass for default 700 sq ft
        if (
            settings.target_house_size_sqft <= 800
            and settings.target_house_size_sqft >= 400
        ):
            assert result.passed is True
        else:
            assert result.passed is False
