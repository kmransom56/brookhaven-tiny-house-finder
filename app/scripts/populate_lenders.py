"""
Sample lender data for Enhanced Brookhaven Bungalow Court system
"""

import asyncio
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from app.core.database import get_async_session
from app.models import Lender, LenderType
import logging

logger = logging.getLogger(__name__)

# Sample lender data focused on Georgia/Atlanta market
SAMPLE_LENDERS = [
    {
        "name": "Veterans United Home Loans",
        "lender_type": LenderType.VA_APPROVED,
        "va_approved": True,
        "specializes_multi_unit": True,
        "specializes_tiny_homes": False,
        "specializes_construction": True,
        "min_loan_amount": 50000,
        "max_loan_amount": 800000,
        "interest_rate_range_low": 6.0,
        "interest_rate_range_high": 7.5,
        "points_typical": 0.0,
        "closing_cost_estimate": 5000,
        "service_areas": ["Georgia", "Atlanta Metro", "DeKalb County"],
        "contact_info": {
            "phone": "800-814-1103",
            "website": "www.veteransunited.com",
            "email": "info@veteransunited.com",
        },
        "requirements": {
            "min_credit_score": 580,
            "max_dti": 0.41,
            "certificate_of_eligibility": True,
            "occupancy": "primary_residence",
        },
        "loan_programs": [
            "VA Purchase",
            "VA Construction-to-Perm",
            "VA Multi-Unit (up to 4 units)",
        ],
        "processing_time_days": 30,
        "customer_rating": 4.5,
        "notes": "Specializes in VA loans nationwide, experienced with multi-unit properties",
    },
    {
        "name": "Navy Federal Credit Union",
        "lender_type": LenderType.VA_APPROVED,
        "va_approved": True,
        "specializes_multi_unit": True,
        "specializes_tiny_homes": True,
        "specializes_construction": True,
        "min_loan_amount": 25000,
        "max_loan_amount": 750000,
        "interest_rate_range_low": 5.75,
        "interest_rate_range_high": 7.25,
        "points_typical": 0.0,
        "closing_cost_estimate": 3500,
        "service_areas": ["Nationwide", "Georgia", "Military Communities"],
        "contact_info": {
            "phone": "888-842-6328",
            "website": "www.navyfederal.org",
            "email": "mortgages@navyfederal.org",
        },
        "requirements": {
            "min_credit_score": 620,
            "max_dti": 0.43,
            "membership_required": True,
            "military_affiliation": True,
        },
        "loan_programs": [
            "VA Purchase",
            "VA Renovation",
            "VA Multi-Unit",
            "Construction-to-Perm",
        ],
        "processing_time_days": 25,
        "customer_rating": 4.8,
        "notes": "Excellent rates for military members, innovative loan products",
    },
    {
        "name": "Synovus Bank",
        "lender_type": LenderType.COMMUNITY_BANK,
        "va_approved": True,
        "specializes_multi_unit": True,
        "specializes_tiny_homes": False,
        "specializes_construction": True,
        "min_loan_amount": 75000,
        "max_loan_amount": 2000000,
        "interest_rate_range_low": 6.5,
        "interest_rate_range_high": 8.5,
        "points_typical": 1.0,
        "closing_cost_estimate": 7500,
        "service_areas": ["Georgia", "Atlanta Metro", "Southeast"],
        "contact_info": {
            "phone": "888-796-6887",
            "website": "www.synovus.com",
            "email": "mortgage@synovus.com",
        },
        "requirements": {
            "min_credit_score": 640,
            "max_dti": 0.45,
            "relationship_banking": True,
            "local_market_knowledge": True,
        },
        "loan_programs": [
            "Conventional",
            "VA",
            "Portfolio",
            "Construction",
            "Multi-Family",
        ],
        "processing_time_days": 35,
        "customer_rating": 4.2,
        "notes": "Strong local presence in Georgia, flexible underwriting for unique properties",
    },
    {
        "name": "Movement Mortgage",
        "lender_type": LenderType.CONVENTIONAL,
        "va_approved": True,
        "specializes_multi_unit": True,
        "specializes_tiny_homes": True,
        "specializes_construction": True,
        "min_loan_amount": 50000,
        "max_loan_amount": 1000000,
        "interest_rate_range_low": 6.0,
        "interest_rate_range_high": 7.8,
        "points_typical": 0.75,
        "closing_cost_estimate": 5500,
        "service_areas": ["Georgia", "Atlanta Metro", "Southeast"],
        "contact_info": {
            "phone": "877-595-9844",
            "website": "www.movement.com",
            "email": "info@movement.com",
        },
        "requirements": {
            "min_credit_score": 600,
            "max_dti": 0.45,
            "innovative_programs": True,
        },
        "loan_programs": [
            "VA",
            "Conventional",
            "Construction-to-Perm",
            "Non-QM",
            "Alternative Housing",
        ],
        "processing_time_days": 25,
        "customer_rating": 4.3,
        "notes": "Innovative lender, open to tiny homes and alternative housing, strong in GA",
    },
    {
        "name": "Georgia's Own Credit Union",
        "lender_type": LenderType.CREDIT_UNION,
        "va_approved": True,
        "specializes_multi_unit": True,
        "specializes_tiny_homes": False,
        "specializes_construction": True,
        "min_loan_amount": 50000,
        "max_loan_amount": 1500000,
        "interest_rate_range_low": 6.25,
        "interest_rate_range_high": 7.5,
        "points_typical": 0.5,
        "closing_cost_estimate": 4500,
        "service_areas": ["Georgia", "Atlanta Metro", "DeKalb County"],
        "contact_info": {
            "phone": "800-533-2062",
            "website": "www.georgiasown.org",
            "email": "mortgage@georgiasown.org",
        },
        "requirements": {
            "min_credit_score": 620,
            "max_dti": 0.43,
            "georgia_resident": True,
            "membership_required": True,
        },
        "loan_programs": [
            "VA",
            "Conventional",
            "Construction",
            "Multi-Family",
            "Investment Property",
        ],
        "processing_time_days": 30,
        "customer_rating": 4.6,
        "notes": "Local Georgia credit union, excellent service, competitive rates",
    },
]


async def populate_sample_lenders():
    """Populate database with sample lender data"""
    try:
        async with get_async_session() as session:
            logger.info("Starting lender data population")

            for lender_data in SAMPLE_LENDERS:
                # Check if lender already exists
                existing_query = select(Lender).where(
                    Lender.name == lender_data["name"]
                )
                result = await session.execute(existing_query)
                existing_lender = result.first()

                if existing_lender:
                    logger.info(
                        f"Lender {lender_data['name']} already exists, skipping"
                    )
                    continue

                # Create new lender
                lender = Lender(**lender_data)
                session.add(lender)
                logger.info(f"Added lender: {lender_data['name']}")

            await session.commit()
            logger.info(f"Successfully populated {len(SAMPLE_LENDERS)} lenders")

    except Exception as e:
        logger.error(f"Error populating lender data: {e}")
        raise


if __name__ == "__main__":
    # Run the population script
    import sys
    import os

    sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    logging.basicConfig(level=logging.INFO)
    asyncio.run(populate_sample_lenders())
