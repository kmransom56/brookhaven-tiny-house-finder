"""
SQLModel data models for lots, zoning data, and scores
"""

from datetime import datetime
from enum import Enum
from typing import List, Optional

from sqlalchemy import JSON, Column
from sqlmodel import Field, Relationship, SQLModel


class LotStatus(str, Enum):
    ACTIVE = "active"
    SOLD = "sold"
    PENDING = "pending"
    WITHDRAWN = "withdrawn"


class ScoreStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    PENDING = "pending"


class ZoningType(str, Enum):
    RS_50 = "RS-50"
    RS_60 = "RS-60"
    RS_75 = "RS-75"
    RSA = "RSA"
    RM = "RM"
    OTHER = "OTHER"


# Base models for API requests/responses
class LotBase(SQLModel):
    address: str = Field(index=True)
    price: int = Field(ge=0)
    acres: float = Field(ge=0)
    lat: Optional[float] = None
    lon: Optional[float] = None
    source_url: str
    source_platform: str = Field(default="unknown")  # realtor.com, zillow, etc.
    source_urls: List[dict] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, server_default="[]"),
    )
    description: Optional[str] = None
    mls_id: Optional[str] = None
    parcel_id: Optional[str] = Field(default=None, index=True)
    city: Optional[str] = None
    county: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    is_tax_sale: bool = Field(default=False)
    is_county_owned: bool = Field(default=False)
    status: LotStatus = Field(default=LotStatus.ACTIVE)


class LotCreate(LotBase):
    pass


class LotUpdate(SQLModel):
    price: Optional[int] = None
    status: Optional[LotStatus] = None
    description: Optional[str] = None


# Database model
class Lot(LotBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    last_seen: datetime = Field(default_factory=datetime.utcnow)

    # Relationships
    zoning_data: List["ZoningData"] = Relationship(back_populates="lot")
    scores: List["LotScore"] = Relationship(back_populates="lot")
    bungalow_analyses: List["BungalowCourtAnalysis"] = Relationship(
        back_populates="lot"
    )


# Zoning data models
class ZoningDataBase(SQLModel):
    lot_id: int = Field(foreign_key="lot.id")
    zoning_district: str
    overlay_district: Optional[str] = None
    lot_area_sqft: Optional[float] = None
    parcel_id: Optional[str] = None
    minimum_lot_size: Optional[int] = None
    maximum_coverage: Optional[float] = None
    setback_front: Optional[float] = None
    setback_rear: Optional[float] = None
    setback_side: Optional[float] = None
    height_limit: Optional[float] = None
    raw_response: str = Field(default="{}")  # Store raw ArcGIS response


class ZoningDataCreate(ZoningDataBase):
    pass


class ZoningData(ZoningDataBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationships
    lot: Optional[Lot] = Relationship(back_populates="zoning_data")


# Scoring models
class LotScoreBase(SQLModel):
    lot_id: int = Field(foreign_key="lot.id")
    total_score: float = Field(ge=0, le=100)
    status: ScoreStatus = Field(default=ScoreStatus.PENDING)

    # Individual score components
    zoning_score: float = Field(ge=0, le=100)
    price_score: float = Field(ge=0, le=100)
    size_score: float = Field(ge=0, le=100)
    location_score: float = Field(ge=0, le=100)
    va_loan_eligible: bool = Field(default=False)
    tiny_house_eligible: bool = Field(default=False)

    # Score reasoning
    passed_checks: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    failed_checks: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    warnings: List[str] = Field(default_factory=list, sa_column=Column(JSON))

    # Estimated costs
    estimated_total_cost: Optional[int] = None
    estimated_build_cost: Optional[int] = None


class LotScoreCreate(LotScoreBase):
    pass


class LotScore(LotScoreBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # Relationships
    lot: Optional[Lot] = Relationship(back_populates="scores")


# API response models
class LotRead(LotBase):
    id: int
    created_at: datetime
    updated_at: datetime
    last_seen: datetime


class LotWithZoning(LotRead):
    zoning_data: List[ZoningData] = []


class LotWithScore(LotRead):
    latest_score: Optional[LotScore] = None
    zoning_data: List[ZoningData] = []


class ScoreReport(SQLModel):
    """Summary report for scoring results"""

    total_lots: int
    passed_lots: int
    failed_lots: int
    pending_lots: int
    average_score: float
    top_lots: List[LotWithScore]


# Import enhanced bungalow court models
# Re-exported here as the public app.models facade; many modules import
# these via `from app.models import ...` rather than from bungalow_court
# directly, so pyflakes' "unused import" check doesn't apply.
from app.models.bungalow_court import (  # noqa: E402, F401
    ApplicationStatus,
    ApplicationTracker,
    ApplicationTrackerCreate,
    ApplicationTrackerRead,
    ApplicationTrackerUpdate,
    BungalowCourtAnalysis,
    BungalowCourtAnalysisCreate,
    BungalowCourtAnalysisRead,
    BungalowCourtWithDetails,
    DevelopmentType,
    FinancialAnalysisRequest,
    FinancialAnalysisResponse,
    Lender,
    LenderCreate,
    LenderMatch,
    LenderMatchCreate,
    LenderMatchRead,
    LenderRead,
    LenderSearchFilters,
    LenderType,
    LenderUpdate,
    VALoanEligibility,
    VALoanEligibilityCreate,
    VALoanType,
    ZoningComplianceRequest,
    ZoningComplianceResponse,
)


# Add enhanced lot model for API responses
class LotWithBungalowAnalysis(LotRead):
    """Lot with associated bungalow court analyses"""

    latest_score: Optional[LotScore] = None
    zoning_data: List[ZoningData] = []
    bungalow_analyses: List[BungalowCourtWithDetails] = []
