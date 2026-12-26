"""
Enhanced models for Bungalow Court analysis and lender matching functionality
"""

from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from pydantic import field_validator
from sqlalchemy import JSON, Column
from sqlmodel import Field, Relationship, SQLModel

if TYPE_CHECKING:
    # app.models imports from this module, so only import Lot for type
    # checking to avoid a circular import at runtime.
    from app.models import Lot


class DevelopmentType(str, Enum):
    TINY_HOUSE = "tiny_house"
    BUNGALOW_COURT = "bungalow_court"


class ApplicationStatus(str, Enum):
    INQUIRY = "inquiry"
    PRE_QUALIFIED = "pre_qualified"
    APPLICATION_SUBMITTED = "application_submitted"
    UNDERWRITING = "underwriting"
    APPROVED = "approved"
    DENIED = "denied"
    FUNDED = "funded"
    CLOSED = "closed"


class LenderType(str, Enum):
    VA_APPROVED = "va_approved"
    CONVENTIONAL = "conventional"
    PORTFOLIO = "portfolio"
    HARD_MONEY = "hard_money"
    COMMUNITY_BANK = "community_bank"
    CREDIT_UNION = "credit_union"


class VALoanType(str, Enum):
    PURCHASE = "purchase"
    CONSTRUCTION_PERM = "construction_perm"
    RENOVATION = "renovation"
    CASH_OUT_REFI = "cash_out_refi"
    IRRRL = "irrrl"


# Base models for API requests/responses
class BungalowCourtAnalysisBase(SQLModel):
    lot_id: int = Field(foreign_key="lot.id")
    development_type: DevelopmentType
    unit_count: int = Field(ge=1, le=10)  # 1 for tiny house, 4-10 for bungalow court
    unit_size_sqft: int = Field(ge=350, le=800)
    total_development_sqft: int
    estimated_rental_income: Optional[int] = None  # Monthly rental income
    debt_service_coverage_ratio: Optional[float] = None
    cash_flow_projection: Dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON)
    )
    development_cost_breakdown: Dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON)
    )
    zoning_compliance: Dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON)
    )


class BungalowCourtAnalysisCreate(BungalowCourtAnalysisBase):
    pass


class BungalowCourtAnalysis(BungalowCourtAnalysisBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationships
    lot: Optional["Lot"] = Relationship(back_populates="bungalow_analyses")
    va_loan_eligibility: List["VALoanEligibility"] = Relationship(
        back_populates="bungalow_analysis"
    )
    lender_matches: List["LenderMatch"] = Relationship(
        back_populates="bungalow_analysis"
    )
    application_trackers: List["ApplicationTracker"] = Relationship(
        back_populates="bungalow_analysis"
    )


# VA Loan Eligibility with multi-unit support
class VALoanEligibilityBase(SQLModel):
    bungalow_analysis_id: int = Field(foreign_key="bungalowcourtanalysis.id")
    loan_type: VALoanType
    loan_amount: int
    down_payment_required: int = Field(default=0)
    occupancy_requirement: str = "primary_residence"
    rental_income_offset: Optional[
        int
    ] = None  # Monthly rental income from additional units
    debt_to_income_ratio: float
    loan_to_value_ratio: float
    property_tax_annual: Optional[int] = None
    insurance_annual: Optional[int] = None
    hoa_monthly: Optional[int] = None
    eligible: bool = Field(default=False)
    eligibility_factors: Dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON)
    )
    restrictions: List[str] = Field(default_factory=list, sa_column=Column(JSON))


class VALoanEligibilityCreate(VALoanEligibilityBase):
    pass


class VALoanEligibility(VALoanEligibilityBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    calculated_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationships
    bungalow_analysis: Optional[BungalowCourtAnalysis] = Relationship(
        back_populates="va_loan_eligibility"
    )


# Lender database and matching system
class LenderBase(SQLModel):
    name: str = Field(index=True)
    lender_type: LenderType
    va_approved: bool = Field(default=False)
    specializes_multi_unit: bool = Field(default=False)
    specializes_tiny_homes: bool = Field(default=False)
    specializes_construction: bool = Field(default=False)
    min_loan_amount: Optional[int] = None
    max_loan_amount: Optional[int] = None
    interest_rate_range_low: Optional[float] = None
    interest_rate_range_high: Optional[float] = None
    points_typical: Optional[float] = None
    closing_cost_estimate: Optional[int] = None
    service_areas: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    contact_info: Dict[str, str] = Field(default_factory=dict, sa_column=Column(JSON))
    requirements: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    loan_programs: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    processing_time_days: Optional[int] = None
    customer_rating: Optional[float] = Field(default=None, ge=0, le=5)
    notes: Optional[str] = None
    active: bool = Field(default=True)


class LenderCreate(LenderBase):
    pass


class LenderUpdate(SQLModel):
    name: Optional[str] = None
    lender_type: Optional[LenderType] = None
    va_approved: Optional[bool] = None
    specializes_multi_unit: Optional[bool] = None
    specializes_tiny_homes: Optional[bool] = None
    specializes_construction: Optional[bool] = None
    min_loan_amount: Optional[int] = None
    max_loan_amount: Optional[int] = None
    interest_rate_range_low: Optional[float] = None
    interest_rate_range_high: Optional[float] = None
    points_typical: Optional[float] = None
    closing_cost_estimate: Optional[int] = None
    service_areas: Optional[List[str]] = None
    contact_info: Optional[Dict[str, str]] = None
    requirements: Optional[Dict[str, Any]] = None
    loan_programs: Optional[List[str]] = None
    processing_time_days: Optional[int] = None
    customer_rating: Optional[float] = Field(default=None, ge=0, le=5)
    notes: Optional[str] = None
    active: Optional[bool] = None

    @field_validator(
        "service_areas",
        "contact_info",
        "requirements",
        "loan_programs",
        mode="before",
    )
    @classmethod
    def _reject_explicit_null(cls, v, info):
        """
        LenderBase/LenderRead declare these fields as non-nullable
        collections. update_lender() applies this model with
        exclude_unset=True, so omitting a field leaves the stored value
        unchanged -- but an explicit `null` in the request body still
        counts as "set" and would otherwise be written straight into the
        DB, producing a Lender row that later fails LenderRead validation
        (HTTP 500 on any search that includes it). Reject explicit null
        here; send an empty list/object to clear the field instead.
        """
        if v is None:
            raise ValueError(
                f"{info.field_name} cannot be explicitly set to null; "
                "omit it to leave unchanged, or send an empty list/object to clear it"
            )
        return v


class Lender(LenderBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    last_verified: Optional[datetime] = None

    # Relationships
    lender_matches: List["LenderMatch"] = Relationship(back_populates="lender")
    application_trackers: List["ApplicationTracker"] = Relationship(
        back_populates="lender"
    )


# Lender matching results
class LenderMatchBase(SQLModel):
    bungalow_analysis_id: int = Field(foreign_key="bungalowcourtanalysis.id")
    lender_id: int = Field(foreign_key="lender.id")
    match_score: float = Field(ge=0, le=100)
    match_reasons: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    disqualifying_factors: List[str] = Field(
        default_factory=list, sa_column=Column(JSON)
    )
    estimated_rate: Optional[float] = None
    estimated_points: Optional[float] = None
    estimated_closing_costs: Optional[int] = None
    pre_qualification_likelihood: str = "unknown"  # high, medium, low, unknown
    recommended: bool = Field(default=False)


class LenderMatchCreate(LenderMatchBase):
    pass


class LenderMatch(LenderMatchBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationships
    bungalow_analysis: Optional[BungalowCourtAnalysis] = Relationship(
        back_populates="lender_matches"
    )
    lender: Optional[Lender] = Relationship(back_populates="lender_matches")


# Application tracking workflow
class ApplicationTrackerBase(SQLModel):
    bungalow_analysis_id: int = Field(foreign_key="bungalowcourtanalysis.id")
    lender_id: int = Field(foreign_key="lender.id")
    application_status: ApplicationStatus = Field(default=ApplicationStatus.INQUIRY)
    submitted_at: Optional[datetime] = None
    status_updated_at: datetime = Field(default_factory=datetime.utcnow)
    estimated_closing_date: Optional[datetime] = None
    application_number: Optional[str] = None
    loan_officer_contact: Optional[str] = None
    required_documents: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    submitted_documents: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    conditions: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    timeline_milestones: Dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSON)
    )
    notes: Optional[str] = None


class ApplicationTrackerCreate(ApplicationTrackerBase):
    pass


class ApplicationTrackerUpdate(SQLModel):
    application_status: Optional[ApplicationStatus] = None
    estimated_closing_date: Optional[datetime] = None
    application_number: Optional[str] = None
    loan_officer_contact: Optional[str] = None
    required_documents: Optional[List[str]] = None
    submitted_documents: Optional[List[str]] = None
    conditions: Optional[List[str]] = None
    notes: Optional[str] = None


class ApplicationTracker(ApplicationTrackerBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationships
    bungalow_analysis: Optional[BungalowCourtAnalysis] = Relationship(
        back_populates="application_trackers"
    )
    lender: Optional[Lender] = Relationship(back_populates="application_trackers")


# Update relationships in existing models
# This will be added to the main models/__init__.py to extend the Lot model
class LotEnhanced(SQLModel):
    """Extension to add bungalow court relationships to existing Lot model"""

    bungalow_analyses: List[BungalowCourtAnalysis] = Relationship(back_populates="lot")


# API response models for enhanced functionality
class BungalowCourtAnalysisRead(BungalowCourtAnalysisBase):
    id: int
    created_at: datetime
    updated_at: datetime


class BungalowCourtWithDetails(BungalowCourtAnalysisRead):
    va_loan_eligibility: List[VALoanEligibility] = []
    lender_matches: List[LenderMatch] = []
    application_trackers: List[ApplicationTracker] = []


class LenderRead(LenderBase):
    id: int
    created_at: datetime
    updated_at: datetime
    last_verified: Optional[datetime] = None


class LenderMatchRead(LenderMatchBase):
    id: int
    created_at: datetime
    lender: Optional[LenderRead] = None


class ApplicationTrackerRead(ApplicationTrackerBase):
    id: int
    created_at: datetime
    updated_at: datetime
    lender: Optional[LenderRead] = None


class LenderSearchFilters(SQLModel):
    """Filters for lender search API"""

    lender_type: Optional[LenderType] = None
    va_approved: Optional[bool] = None
    specializes_multi_unit: Optional[bool] = None
    specializes_tiny_homes: Optional[bool] = None
    specializes_construction: Optional[bool] = None
    min_loan_amount: Optional[int] = None
    max_loan_amount: Optional[int] = None
    service_area: Optional[str] = None
    min_rating: Optional[float] = None
    active_only: bool = True


class FinancialAnalysisRequest(SQLModel):
    """Request for financial analysis of a bungalow court development"""

    lot_id: int
    development_type: DevelopmentType
    unit_count: int = Field(ge=1, le=10)
    unit_size_sqft: int = Field(ge=350, le=800)
    construction_cost_per_sqft: int = Field(default=200, ge=100, le=500)
    land_prep_costs: int = Field(default=50000, ge=0)
    infrastructure_costs: int = Field(default=100000, ge=0)
    permit_costs: int = Field(default=25000, ge=0)
    contingency_percentage: float = Field(default=0.15, ge=0.05, le=0.3)
    expected_monthly_rent_per_unit: int = Field(ge=500)
    vacancy_rate: float = Field(default=0.05, ge=0, le=0.3)
    management_fee_percentage: float = Field(default=0.08, ge=0, le=0.2)
    annual_maintenance_percentage: float = Field(default=0.02, ge=0, le=0.1)


class FinancialAnalysisResponse(SQLModel):
    """Response with comprehensive financial analysis"""

    total_development_cost: int
    cost_breakdown: Dict[str, int]
    monthly_gross_rental_income: int
    monthly_net_operating_income: int
    annual_net_operating_income: int
    debt_service_coverage_ratio: float
    cash_on_cash_return: float
    loan_to_value_ratio: float
    recommended_loan_amount: int
    estimated_monthly_payment: int
    break_even_analysis: Dict[str, Any]
    risk_factors: List[str]
    va_loan_compatible: bool
    conventional_loan_options: List[Dict[str, Any]]


class ZoningComplianceRequest(SQLModel):
    """Request for zoning compliance analysis"""

    lot_id: int
    development_type: DevelopmentType
    unit_count: int
    unit_size_sqft: int
    total_footprint_sqft: int
    parking_spaces_planned: int
    common_area_sqft: int


class ZoningComplianceResponse(SQLModel):
    """Response with zoning compliance analysis"""

    compliant: bool
    compliance_details: Dict[str, Any]
    required_variances: List[str]
    approval_likelihood: str  # high, medium, low
    estimated_approval_timeline: str
    estimated_costs: Dict[str, int]
    recommendations: List[str]
    next_steps: List[str]
