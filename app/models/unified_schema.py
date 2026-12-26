"""
unified_schema.py
Consolidated SQLite / SQLAlchemy Schema for the Unified REI Platform.
Combines parcel GIS data, 4-unit cottage court zoning rules, dual-use microgrid
underwriting, and CRM sync.
"""

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

Base = declarative_base()


class UnifiedLot(Base):
    __tablename__ = "lots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    parcel_id = Column(String(64), unique=True, index=True, nullable=True)
    address = Column(String(255), nullable=False)
    city = Column(String(64), default="Brookhaven")
    county = Column(String(64), default="DeKalb")
    state = Column(String(2), default="GA")
    zip_code = Column(String(10), default="30319")
    price = Column(Float, nullable=False)
    acres = Column(Float, nullable=False)
    lat = Column(Float, nullable=True)
    lon = Column(Float, nullable=True)
    zoning_class = Column(String(32), default="R-75")
    source_platform = Column(String(64), default="county_tax_sale")
    source_url = Column(Text, nullable=True)
    is_tax_sale = Column(Boolean, default=False)
    is_county_owned = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    score = relationship(
        "UnifiedLotScore",
        back_populates="lot",
        uselist=False,
        cascade="all, delete-orphan",
    )
    bungalow_analysis = relationship(
        "UnifiedBungalowAnalysis",
        back_populates="lot",
        uselist=False,
        cascade="all, delete-orphan",
    )
    lender_matches = relationship(
        "UnifiedLenderMatch", back_populates="lot", cascade="all, delete-orphan"
    )
    crm_lead = relationship(
        "UnifiedCRMLead",
        back_populates="lot",
        uselist=False,
        cascade="all, delete-orphan",
    )


class UnifiedLotScore(Base):
    __tablename__ = "lot_scores"

    id = Column(Integer, primary_key=True, autoincrement=True)
    lot_id = Column(
        Integer, ForeignKey("lots.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    total_score = Column(Float, nullable=False, index=True)
    zoning_score = Column(Float, default=0.0)
    price_score = Column(Float, default=0.0)
    size_score = Column(Float, default=0.0)
    location_score = Column(Float, default=0.0)
    tiny_house_eligible = Column(Boolean, default=True)
    va_loan_eligible = Column(Boolean, default=True)
    passed_checks = Column(JSON, default=list)
    failed_checks = Column(JSON, default=list)
    warnings = Column(JSON, default=list)
    estimated_total_cost = Column(Float, default=0.0)
    estimated_build_cost = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    lot = relationship("UnifiedLot", back_populates="score")


class UnifiedBungalowAnalysis(Base):
    __tablename__ = "bungalow_analyses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    lot_id = Column(
        Integer, ForeignKey("lots.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    development_type = Column(String(32), default="4_unit_bungalow_court")
    unit_count = Column(Integer, default=4)
    unit_size_sqft = Column(Integer, default=650)
    total_development_sqft = Column(Integer, default=2600)
    estimated_residential_rent = Column(Float, default=6000.0)
    microgrid_capacity_kw = Column(Float, default=50.0)
    microgrid_monthly_revenue = Column(Float, default=3500.0)
    combined_gross_monthly = Column(Float, default=9500.0)
    debt_service_coverage_ratio = Column(Float, default=1.35)
    development_cost_breakdown = Column(JSON, default=dict)
    zoning_compliance = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    lot = relationship("UnifiedLot", back_populates="bungalow_analysis")


class UnifiedLenderMatch(Base):
    __tablename__ = "lender_matches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    lot_id = Column(Integer, ForeignKey("lots.id", ondelete="CASCADE"), nullable=False)
    lender_name = Column(String(128), nullable=False)
    loan_type = Column(String(64), default="Construction_to_Perm_DSCR")
    match_score = Column(Float, default=90.0)
    estimated_rate = Column(Float, default=7.25)
    estimated_points = Column(Float, default=1.5)
    max_ltc = Column(Float, default=0.75)
    pre_qualification_likelihood = Column(String(32), default="HIGH")
    recommended = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    lot = relationship("UnifiedLot", back_populates="lender_matches")


class UnifiedCRMLead(Base):
    __tablename__ = "crm_leads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    lot_id = Column(
        Integer, ForeignKey("lots.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    ghl_contact_id = Column(String(64), nullable=True)
    pipeline_stage = Column(String(64), default="Qualified_4Unit_Development")
    tags = Column(JSON, default=list)
    last_pushed_at = Column(DateTime, nullable=True)
    sync_status = Column(String(32), default="PENDING")

    lot = relationship("UnifiedLot", back_populates="crm_lead")


def init_unified_db(
    db_path: str = "/media/keith/NVMe/brookhaven-tiny-house-finder/brookhaven_unified.db",
):
    engine = create_engine(f"sqlite:///{db_path}", echo=False)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)
