"""
Lender matching and application tracking service for bungalow court development
"""

import logging
from datetime import datetime
from typing import Dict, List

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import and_, desc, or_, select

from app.core.config import settings
from app.models import (
    ApplicationTracker,
    ApplicationTrackerCreate,
    ApplicationTrackerUpdate,
    BungalowCourtAnalysis,
    DevelopmentType,
    Lender,
    LenderCreate,
    LenderMatch,
    LenderUpdate,
    VALoanEligibility,
    VALoanEligibilityCreate,
    VALoanType,
)
from app.models.bungalow_court import (
    FinancialAnalysisResponse,
    LenderMatchRead,
    LenderSearchFilters,
)

logger = logging.getLogger(__name__)

# VA/FHA multi-unit conforming loan limit multipliers, applied to
# settings.va_max_eligibility (the 1-unit limit) for 2-4 unit properties.
VA_UNIT_LOAN_LIMIT_MULTIPLIERS = {1: 1.0, 2: 1.2875, 3: 1.5556, 4: 1.9327}


class LenderMatchingService:
    """Service for matching borrowers with appropriate lenders"""

    def __init__(self):
        self.matching_weights = {
            "loan_amount_fit": 0.25,
            "specialization_match": 0.30,
            "geographic_coverage": 0.15,
            "customer_rating": 0.15,
            "processing_speed": 0.10,
            "rate_competitiveness": 0.05,
        }

    async def find_matching_lenders(
        self,
        session: AsyncSession,
        bungalow_analysis: BungalowCourtAnalysis,
        financial_analysis: FinancialAnalysisResponse,
        max_results: int = 10,
    ) -> List[LenderMatchRead]:
        """
        Find and rank lenders for a bungalow court development

        Args:
            session: Database session
            bungalow_analysis: Development analysis
            financial_analysis: Financial metrics
            max_results: Maximum number of results

        Returns:
            List of ranked lender matches
        """
        try:
            # Get loan requirements
            loan_requirements = await self._extract_loan_requirements(
                bungalow_analysis, financial_analysis
            )

            # Query potential lenders
            candidate_lenders = await self._get_candidate_lenders(
                session, loan_requirements
            )

            # Score and rank lenders
            lender_matches = []
            for lender in candidate_lenders:
                match_result = await self._score_lender_match(
                    lender, loan_requirements, financial_analysis
                )

                if match_result["score"] > 30:  # Minimum threshold
                    lender_match = await self._create_lender_match(
                        session, bungalow_analysis.id, lender, match_result
                    )
                    lender_matches.append(lender_match)

            # Sort by score and return top results
            lender_matches.sort(key=lambda x: x.match_score, reverse=True)
            return lender_matches[:max_results]

        except Exception as e:
            logger.error(f"Error finding matching lenders: {e}")
            raise

    async def calculate_va_loan_eligibility(
        self,
        session: AsyncSession,
        bungalow_analysis: BungalowCourtAnalysis,
        financial_analysis: FinancialAnalysisResponse,
    ) -> VALoanEligibility:
        """
        Calculate detailed VA loan eligibility for multi-unit development

        Args:
            session: Database session
            bungalow_analysis: Development analysis
            financial_analysis: Financial metrics

        Returns:
            VA loan eligibility assessment
        """
        try:
            # Determine loan type
            unit_count = bungalow_analysis.unit_count
            if unit_count == 1:
                loan_type = VALoanType.PURCHASE
            else:
                loan_type = VALoanType.PURCHASE  # Multi-unit purchase

            # Calculate loan parameters
            total_cost = financial_analysis.total_development_cost
            unit_multiplier = VA_UNIT_LOAN_LIMIT_MULTIPLIERS.get(
                unit_count, VA_UNIT_LOAN_LIMIT_MULTIPLIERS[4]
            )
            max_va_amount = settings.va_max_eligibility * unit_multiplier

            # VA loan eligibility factors
            eligibility_factors = {}
            restrictions = []
            eligible = True

            # Check unit count (VA allows up to 4 units)
            if unit_count > 4:
                eligible = False
                restrictions.append("VA loans limited to 4 units maximum")
            else:
                eligibility_factors[
                    "unit_count"
                ] = f"{unit_count} units within VA limit"

            # Check loan amount
            if total_cost > max_va_amount:
                eligible = False
                restrictions.append(
                    f"Total cost ${total_cost:,} exceeds VA limit ${max_va_amount:,}"
                )
            else:
                eligibility_factors["loan_amount"] = f"${total_cost:,} within VA limit"

            # Check occupancy requirement
            if unit_count > 1:
                eligibility_factors[
                    "occupancy"
                ] = "Primary residence occupancy required"
                restrictions.append("Must occupy one unit as primary residence")

            # Calculate rental income offset for multi-unit
            rental_income_offset = 0
            if unit_count > 1:
                monthly_rent = (
                    financial_analysis.monthly_gross_rental_income / unit_count
                )
                # VA allows 75% of rental income from additional units
                rental_income_offset = int((unit_count - 1) * monthly_rent * 0.75)
                eligibility_factors[
                    "rental_income_offset"
                ] = f"${rental_income_offset}/month from {unit_count-1} rental units"

            # Calculate debt-to-income impact
            estimated_payment = financial_analysis.estimated_monthly_payment
            effective_payment = estimated_payment - rental_income_offset

            # Estimate DTI (would need borrower income in real implementation)
            assumed_income = 8000  # Placeholder - would come from borrower
            dti_ratio = (
                effective_payment / assumed_income if assumed_income > 0 else 1.0
            )

            if dti_ratio > 0.41:  # VA DTI guideline
                restrictions.append(
                    f"DTI ratio {dti_ratio:.1%} may exceed VA guidelines"
                )

            # Calculate LTV. A property within the (unit-scaled) VA limit can
            # use its recommended loan amount as-is; one that exceeds it falls
            # back to the base single-unit VA limit as the most it could still
            # borrow under VA financing.
            loan_cap = (
                max_va_amount
                if total_cost <= max_va_amount
                else settings.va_max_eligibility
            )
            loan_amount = min(financial_analysis.recommended_loan_amount, loan_cap)
            ltv_ratio = loan_amount / total_cost if total_cost > 0 else 0

            # Property tax and insurance estimates
            annual_property_tax = int(total_cost * 0.012)  # 1.2% of value
            annual_insurance = int(total_cost * 0.004)  # 0.4% of value

            # Create VA eligibility record
            va_eligibility = VALoanEligibilityCreate(
                bungalow_analysis_id=bungalow_analysis.id,
                loan_type=loan_type,
                loan_amount=loan_amount,
                down_payment_required=0,  # VA loans typically no down payment
                occupancy_requirement=(
                    "primary_residence" if unit_count > 1 else "primary_residence"
                ),
                rental_income_offset=(
                    rental_income_offset if rental_income_offset > 0 else None
                ),
                debt_to_income_ratio=dti_ratio,
                loan_to_value_ratio=ltv_ratio,
                property_tax_annual=annual_property_tax,
                insurance_annual=annual_insurance,
                hoa_monthly=None,
                eligible=eligible,
                eligibility_factors=eligibility_factors,
                restrictions=restrictions,
            )

            # Save to database
            va_eligibility_record = VALoanEligibility(**va_eligibility.dict())
            session.add(va_eligibility_record)
            await session.commit()
            await session.refresh(va_eligibility_record)

            return va_eligibility_record

        except Exception as e:
            logger.error(f"Error calculating VA loan eligibility: {e}")
            raise

    async def track_application(
        self,
        session: AsyncSession,
        bungalow_analysis_id: int,
        lender_id: int,
        application_data: ApplicationTrackerCreate,
    ) -> ApplicationTracker:
        """
        Create and track a loan application

        Args:
            session: Database session
            bungalow_analysis_id: Analysis ID
            lender_id: Lender ID
            application_data: Application tracking data

        Returns:
            Application tracker record
        """
        try:
            # The SQLite engine doesn't enforce foreign keys by default, so
            # a bad bungalow_analysis_id/lender_id would otherwise be saved
            # silently and the application would never show up under its
            # intended analysis. Validate both references exist first.
            analysis_result = await session.execute(
                select(BungalowCourtAnalysis.id).where(
                    BungalowCourtAnalysis.id == bungalow_analysis_id
                )
            )
            if analysis_result.scalar_one_or_none() is None:
                raise ValueError(
                    f"Bungalow court analysis {bungalow_analysis_id} not found"
                )

            lender_result = await session.execute(
                select(Lender.id).where(Lender.id == lender_id)
            )
            if lender_result.scalar_one_or_none() is None:
                raise ValueError(f"Lender {lender_id} not found")

            # Create application tracker. bungalow_analysis_id/lender_id are
            # the authoritative identifiers for this call, so they override
            # any same-named fields already present on application_data.
            application_fields = application_data.dict()
            application_fields.pop("bungalow_analysis_id", None)
            application_fields.pop("lender_id", None)
            application_tracker = ApplicationTracker(
                bungalow_analysis_id=bungalow_analysis_id,
                lender_id=lender_id,
                **application_fields,
            )

            session.add(application_tracker)
            await session.commit()
            await session.refresh(application_tracker)

            logger.info(
                f"Created application tracker {application_tracker.id} for lender {lender_id}"
            )
            return application_tracker

        except Exception as e:
            logger.error(f"Error tracking application: {e}")
            raise

    async def update_application_status(
        self,
        session: AsyncSession,
        application_id: int,
        status_update: ApplicationTrackerUpdate,
    ) -> ApplicationTracker:
        """
        Update application status and timeline

        Args:
            session: Database session
            application_id: Application tracker ID
            status_update: Status update data

        Returns:
            Updated application tracker
        """
        try:
            # Get existing application
            query = select(ApplicationTracker).where(
                ApplicationTracker.id == application_id
            )
            result = await session.execute(query)
            application = result.scalar_one_or_none()

            if not application:
                raise ValueError(f"Application {application_id} not found")

            # Update fields
            update_data = status_update.dict(exclude_unset=True)
            for field, value in update_data.items():
                setattr(application, field, value)

            application.updated_at = datetime.utcnow()

            # Update status timestamp if status changed
            if "application_status" in update_data:
                application.status_updated_at = datetime.utcnow()

            await session.commit()
            await session.refresh(application)

            logger.info(
                f"Updated application {application_id} status to {application.application_status}"
            )
            return application

        except Exception as e:
            logger.error(f"Error updating application status: {e}")
            raise

    async def get_applications_by_analysis(
        self, session: AsyncSession, bungalow_analysis_id: int
    ) -> List[ApplicationTracker]:
        """Get all applications for a bungalow analysis"""
        try:
            query = (
                select(ApplicationTracker)
                .options(selectinload(ApplicationTracker.lender))
                .where(ApplicationTracker.bungalow_analysis_id == bungalow_analysis_id)
                .order_by(desc(ApplicationTracker.created_at))
            )

            result = await session.execute(query)
            return list(result.scalars().all())

        except Exception as e:
            logger.error(f"Error getting applications: {e}")
            raise

    async def search_lenders(
        self,
        session: AsyncSession,
        filters: LenderSearchFilters,
        offset: int = 0,
        limit: int = 20,
    ) -> List[Lender]:
        """
        Search lenders with filters

        Args:
            session: Database session
            filters: Search filters
            offset: Result offset
            limit: Result limit

        Returns:
            List of matching lenders
        """
        try:
            query = select(Lender)

            # Apply filters
            filter_conditions = []

            if filters.active_only:
                filter_conditions.append(
                    Lender.active == True  # noqa: E712 (SQLAlchemy expr)
                )

            if filters.lender_type:
                filter_conditions.append(Lender.lender_type == filters.lender_type)

            if filters.va_approved is not None:
                filter_conditions.append(Lender.va_approved == filters.va_approved)

            if filters.specializes_multi_unit is not None:
                filter_conditions.append(
                    Lender.specializes_multi_unit == filters.specializes_multi_unit
                )

            if filters.specializes_tiny_homes is not None:
                filter_conditions.append(
                    Lender.specializes_tiny_homes == filters.specializes_tiny_homes
                )

            if filters.specializes_construction is not None:
                filter_conditions.append(
                    Lender.specializes_construction == filters.specializes_construction
                )

            if filters.min_loan_amount:
                filter_conditions.append(
                    or_(
                        Lender.min_loan_amount.is_(None),
                        Lender.min_loan_amount <= filters.min_loan_amount,
                    )
                )

            if filters.max_loan_amount:
                filter_conditions.append(
                    or_(
                        Lender.max_loan_amount.is_(None),
                        Lender.max_loan_amount >= filters.max_loan_amount,
                    )
                )

            if filters.service_area:
                # This would be more sophisticated in reality - checking service_areas JSON field
                filter_conditions.append(
                    Lender.service_areas.contains(filters.service_area)
                )

            if filters.min_rating:
                filter_conditions.append(
                    and_(
                        Lender.customer_rating.is_not(None),
                        Lender.customer_rating >= filters.min_rating,
                    )
                )

            if filter_conditions:
                query = query.where(and_(*filter_conditions))

            # Order by rating and verification date
            query = query.order_by(
                desc(Lender.customer_rating), desc(Lender.last_verified), Lender.name
            )

            # Apply pagination
            query = query.offset(offset).limit(limit)

            result = await session.execute(query)
            return list(result.scalars().all())

        except Exception as e:
            logger.error(f"Error searching lenders: {e}")
            raise

    async def add_lender(
        self, session: AsyncSession, lender_data: LenderCreate
    ) -> Lender:
        """Add a new lender to the database"""
        try:
            lender = Lender(**lender_data.dict())
            session.add(lender)
            await session.commit()
            await session.refresh(lender)

            logger.info(f"Added new lender: {lender.name}")
            return lender

        except Exception as e:
            logger.error(f"Error adding lender: {e}")
            raise

    async def update_lender(
        self, session: AsyncSession, lender_id: int, lender_update: LenderUpdate
    ) -> Lender:
        """Update an existing lender"""
        try:
            # Get existing lender
            query = select(Lender).where(Lender.id == lender_id)
            result = await session.execute(query)
            lender = result.scalar_one_or_none()

            if not lender:
                raise ValueError(f"Lender {lender_id} not found")

            # Update fields
            update_data = lender_update.dict(exclude_unset=True)
            for field, value in update_data.items():
                setattr(lender, field, value)

            lender.updated_at = datetime.utcnow()

            await session.commit()
            await session.refresh(lender)

            logger.info(f"Updated lender {lender_id}")
            return lender

        except Exception as e:
            logger.error(f"Error updating lender: {e}")
            raise

    # Private helper methods

    async def _extract_loan_requirements(
        self,
        bungalow_analysis: BungalowCourtAnalysis,
        financial_analysis: FinancialAnalysisResponse,
    ) -> Dict:
        """Extract loan requirements from analysis"""
        return {
            "loan_amount": financial_analysis.recommended_loan_amount,
            "development_type": bungalow_analysis.development_type,
            "unit_count": bungalow_analysis.unit_count,
            "total_cost": financial_analysis.total_development_cost,
            "dscr": financial_analysis.debt_service_coverage_ratio,
            "ltv": financial_analysis.loan_to_value_ratio,
            "is_multi_unit": bungalow_analysis.unit_count > 1,
            "is_construction": True,  # Assume new construction
            "va_eligible": financial_analysis.va_loan_compatible,
            "location": "Brookhaven, GA",
        }

    async def _get_candidate_lenders(
        self, session: AsyncSession, requirements: Dict
    ) -> List[Lender]:
        """Get candidate lenders based on basic requirements"""
        query = select(Lender).where(
            Lender.active == True  # noqa: E712 (SQLAlchemy expr)
        )

        # Filter by loan amount if specified
        if requirements.get("loan_amount"):
            loan_amount = requirements["loan_amount"]
            query = query.where(
                and_(
                    or_(
                        Lender.min_loan_amount.is_(None),
                        Lender.min_loan_amount <= loan_amount,
                    ),
                    or_(
                        Lender.max_loan_amount.is_(None),
                        Lender.max_loan_amount >= loan_amount,
                    ),
                )
            )

        # Filter by specialization
        specialization_filters = []

        if requirements.get("is_multi_unit"):
            specialization_filters.append(
                Lender.specializes_multi_unit == True  # noqa: E712 (SQLAlchemy expr)
            )

        if requirements.get("is_construction"):
            specialization_filters.append(
                Lender.specializes_construction == True  # noqa: E712 (SQLAlchemy expr)
            )

        if requirements.get("development_type") == DevelopmentType.TINY_HOUSE:
            specialization_filters.append(
                Lender.specializes_tiny_homes == True  # noqa: E712 (SQLAlchemy expr)
            )

        if requirements.get("va_eligible"):
            specialization_filters.append(
                Lender.va_approved == True  # noqa: E712 (SQLAlchemy expr)
            )

        # Use OR logic for specializations (any relevant specialization is good)
        if specialization_filters:
            query = query.where(or_(*specialization_filters))

        result = await session.execute(query)
        return list(result.scalars().all())

    async def _score_lender_match(
        self,
        lender: Lender,
        requirements: Dict,
        financial_analysis: FinancialAnalysisResponse,
    ) -> Dict:
        """Score how well a lender matches the requirements"""
        scores = {}
        total_score = 0.0
        reasons = []
        disqualifying_factors = []

        # Loan amount fit
        loan_amount = requirements.get("loan_amount", 0)
        if lender.min_loan_amount and loan_amount < lender.min_loan_amount:
            scores["loan_amount"] = 0
            disqualifying_factors.append(
                f"Loan amount ${loan_amount:,} below minimum ${lender.min_loan_amount:,}"
            )
        elif lender.max_loan_amount and loan_amount > lender.max_loan_amount:
            scores["loan_amount"] = 0
            disqualifying_factors.append(
                f"Loan amount ${loan_amount:,} above maximum ${lender.max_loan_amount:,}"
            )
        else:
            scores["loan_amount"] = 100
            reasons.append(f"Loan amount ${loan_amount:,} within lender range")

        # Specialization match
        specialization_score = 0
        if requirements.get("va_eligible") and lender.va_approved:
            specialization_score += 30
            reasons.append("VA approved lender")

        if requirements.get("is_multi_unit") and lender.specializes_multi_unit:
            specialization_score += 25
            reasons.append("Multi-unit specialist")

        if requirements.get("is_construction") and lender.specializes_construction:
            specialization_score += 25
            reasons.append("Construction loan specialist")

        if (
            requirements.get("development_type") == DevelopmentType.TINY_HOUSE
            and lender.specializes_tiny_homes
        ):
            specialization_score += 20
            reasons.append("Tiny home specialist")

        scores["specialization"] = min(specialization_score, 100)

        # Geographic coverage (simplified - assume all serve GA)
        scores["geographic"] = 90
        reasons.append("Serves Georgia market")

        # Customer rating
        if lender.customer_rating:
            scores["rating"] = (lender.customer_rating / 5.0) * 100
            if lender.customer_rating >= 4.0:
                reasons.append(f"Excellent rating: {lender.customer_rating}/5")
            elif lender.customer_rating >= 3.5:
                reasons.append(f"Good rating: {lender.customer_rating}/5")
        else:
            scores["rating"] = 60  # Neutral if no rating

        # Processing speed
        if lender.processing_time_days:
            if lender.processing_time_days <= 30:
                scores["speed"] = 100
                reasons.append(f"Fast processing: {lender.processing_time_days} days")
            elif lender.processing_time_days <= 45:
                scores["speed"] = 80
                reasons.append(f"Good processing: {lender.processing_time_days} days")
            else:
                scores["speed"] = 60
                reasons.append(
                    f"Standard processing: {lender.processing_time_days} days"
                )
        else:
            scores["speed"] = 70  # Neutral if unknown

        # Rate competitiveness (simplified)
        if lender.interest_rate_range_low and lender.interest_rate_range_high:
            avg_rate = (
                lender.interest_rate_range_low + lender.interest_rate_range_high
            ) / 2
            if avg_rate <= 6.5:
                scores["rates"] = 100
                reasons.append(f"Competitive rates: {avg_rate:.2f}%")
            elif avg_rate <= 7.5:
                scores["rates"] = 80
                reasons.append(f"Good rates: {avg_rate:.2f}%")
            else:
                scores["rates"] = 60
                reasons.append(f"Standard rates: {avg_rate:.2f}%")
        else:
            scores["rates"] = 70  # Neutral if unknown

        # Calculate weighted total score
        for category, weight in self.matching_weights.items():
            category_key = {
                "loan_amount_fit": "loan_amount",
                "specialization_match": "specialization",
                "geographic_coverage": "geographic",
                "customer_rating": "rating",
                "processing_speed": "speed",
                "rate_competitiveness": "rates",
            }.get(category, category)

            total_score += scores.get(category_key, 0) * weight

        # Determine recommendation
        recommended = (
            total_score >= 75
            and len(disqualifying_factors) == 0
            and scores.get("loan_amount", 0) > 0
        )

        # Estimate rate and costs
        estimated_rate = None
        estimated_points = None
        estimated_closing_costs = None

        if lender.interest_rate_range_low and lender.interest_rate_range_high:
            estimated_rate = (
                lender.interest_rate_range_low + lender.interest_rate_range_high
            ) / 2

        if lender.points_typical:
            estimated_points = lender.points_typical

        if lender.closing_cost_estimate:
            estimated_closing_costs = lender.closing_cost_estimate

        # Pre-qualification likelihood
        if total_score >= 80:
            likelihood = "high"
        elif total_score >= 60:
            likelihood = "medium"
        elif total_score >= 40:
            likelihood = "low"
        else:
            likelihood = "unlikely"

        return {
            "score": total_score,
            "reasons": reasons,
            "disqualifying_factors": disqualifying_factors,
            "estimated_rate": estimated_rate,
            "estimated_points": estimated_points,
            "estimated_closing_costs": estimated_closing_costs,
            "recommended": recommended,
            "likelihood": likelihood,
        }

    async def _create_lender_match(
        self,
        session: AsyncSession,
        bungalow_analysis_id: int,
        lender: Lender,
        match_result: Dict,
    ) -> LenderMatchRead:
        """Create a lender match record"""
        lender_match = LenderMatch(
            bungalow_analysis_id=bungalow_analysis_id,
            lender_id=lender.id,
            match_score=match_result["score"],
            match_reasons=match_result["reasons"],
            disqualifying_factors=match_result["disqualifying_factors"],
            estimated_rate=match_result["estimated_rate"],
            estimated_points=match_result["estimated_points"],
            estimated_closing_costs=match_result["estimated_closing_costs"],
            pre_qualification_likelihood=match_result["likelihood"],
            recommended=match_result["recommended"],
        )

        session.add(lender_match)
        await session.commit()
        await session.refresh(lender_match)

        # Convert to read model with lender details
        return LenderMatchRead(**lender_match.dict(), lender=lender)


# Global service instance
lender_service = LenderMatchingService()
