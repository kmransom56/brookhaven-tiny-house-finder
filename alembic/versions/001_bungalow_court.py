"""Add bungalow court analysis and lender matching tables

Revision ID: 001_bungalow_court
Revises: 
Create Date: 2025-01-20 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
import sqlmodel
from sqlalchemy.dialects import sqlite

# revision identifiers, used by Alembic.
revision = '001_bungalow_court'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Create BungalowCourtAnalysis table
    op.create_table('bungalowcourtanalysis',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('lot_id', sa.Integer(), nullable=False),
        sa.Column('development_type', sa.String(), nullable=False),
        sa.Column('unit_count', sa.Integer(), nullable=False),
        sa.Column('unit_size_sqft', sa.Integer(), nullable=False),
        sa.Column('total_development_sqft', sa.Integer(), nullable=False),
        sa.Column('estimated_rental_income', sa.Integer(), nullable=True),
        sa.Column('debt_service_coverage_ratio', sa.Float(), nullable=True),
        sa.Column('cash_flow_projection', sa.JSON(), nullable=False),
        sa.Column('development_cost_breakdown', sa.JSON(), nullable=False),
        sa.Column('zoning_compliance', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['lot_id'], ['lot.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create VALoanEligibility table
    op.create_table('valoaneligibility',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('bungalow_analysis_id', sa.Integer(), nullable=False),
        sa.Column('loan_type', sa.String(), nullable=False),
        sa.Column('loan_amount', sa.Integer(), nullable=False),
        sa.Column('down_payment_required', sa.Integer(), nullable=False, default=0),
        sa.Column('occupancy_requirement', sa.String(), nullable=False),
        sa.Column('rental_income_offset', sa.Integer(), nullable=True),
        sa.Column('debt_to_income_ratio', sa.Float(), nullable=False),
        sa.Column('loan_to_value_ratio', sa.Float(), nullable=False),
        sa.Column('property_tax_annual', sa.Integer(), nullable=True),
        sa.Column('insurance_annual', sa.Integer(), nullable=True),
        sa.Column('hoa_monthly', sa.Integer(), nullable=True),
        sa.Column('eligible', sa.Boolean(), nullable=False, default=False),
        sa.Column('eligibility_factors', sa.JSON(), nullable=False),
        sa.Column('restrictions', sa.JSON(), nullable=False),
        sa.Column('calculated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['bungalow_analysis_id'], ['bungalowcourtanalysis.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create Lender table
    op.create_table('lender',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('lender_type', sa.String(), nullable=False),
        sa.Column('va_approved', sa.Boolean(), nullable=False, default=False),
        sa.Column('specializes_multi_unit', sa.Boolean(), nullable=False, default=False),
        sa.Column('specializes_tiny_homes', sa.Boolean(), nullable=False, default=False),
        sa.Column('specializes_construction', sa.Boolean(), nullable=False, default=False),
        sa.Column('min_loan_amount', sa.Integer(), nullable=True),
        sa.Column('max_loan_amount', sa.Integer(), nullable=True),
        sa.Column('interest_rate_range_low', sa.Float(), nullable=True),
        sa.Column('interest_rate_range_high', sa.Float(), nullable=True),
        sa.Column('points_typical', sa.Float(), nullable=True),
        sa.Column('closing_cost_estimate', sa.Integer(), nullable=True),
        sa.Column('service_areas', sa.JSON(), nullable=False),
        sa.Column('contact_info', sa.JSON(), nullable=False),
        sa.Column('requirements', sa.JSON(), nullable=False),
        sa.Column('loan_programs', sa.JSON(), nullable=False),
        sa.Column('processing_time_days', sa.Integer(), nullable=True),
        sa.Column('customer_rating', sa.Float(), nullable=True),
        sa.Column('notes', sa.String(), nullable=True),
        sa.Column('active', sa.Boolean(), nullable=False, default=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('last_verified', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_lender_name'), 'lender', ['name'], unique=False)
    
    # Create LenderMatch table
    op.create_table('lendermatch',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('bungalow_analysis_id', sa.Integer(), nullable=False),
        sa.Column('lender_id', sa.Integer(), nullable=False),
        sa.Column('match_score', sa.Float(), nullable=False),
        sa.Column('match_reasons', sa.JSON(), nullable=False),
        sa.Column('disqualifying_factors', sa.JSON(), nullable=False),
        sa.Column('estimated_rate', sa.Float(), nullable=True),
        sa.Column('estimated_points', sa.Float(), nullable=True),
        sa.Column('estimated_closing_costs', sa.Integer(), nullable=True),
        sa.Column('pre_qualification_likelihood', sa.String(), nullable=False),
        sa.Column('recommended', sa.Boolean(), nullable=False, default=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['bungalow_analysis_id'], ['bungalowcourtanalysis.id'], ),
        sa.ForeignKeyConstraint(['lender_id'], ['lender.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Create ApplicationTracker table
    op.create_table('applicationtracker',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('bungalow_analysis_id', sa.Integer(), nullable=False),
        sa.Column('lender_id', sa.Integer(), nullable=False),
        sa.Column('application_status', sa.String(), nullable=False),
        sa.Column('submitted_at', sa.DateTime(), nullable=True),
        sa.Column('status_updated_at', sa.DateTime(), nullable=False),
        sa.Column('estimated_closing_date', sa.DateTime(), nullable=True),
        sa.Column('application_number', sa.String(), nullable=True),
        sa.Column('loan_officer_contact', sa.String(), nullable=True),
        sa.Column('required_documents', sa.JSON(), nullable=False),
        sa.Column('submitted_documents', sa.JSON(), nullable=False),
        sa.Column('conditions', sa.JSON(), nullable=False),
        sa.Column('timeline_milestones', sa.JSON(), nullable=False),
        sa.Column('notes', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['bungalow_analysis_id'], ['bungalowcourtanalysis.id'], ),
        sa.ForeignKeyConstraint(['lender_id'], ['lender.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    
    # Add indexes for performance
    op.create_index('ix_bungalow_analysis_lot_id', 'bungalowcourtanalysis', ['lot_id'])
    op.create_index('ix_bungalow_analysis_created_at', 'bungalowcourtanalysis', ['created_at'])
    op.create_index('ix_va_eligibility_bungalow_id', 'valoанeligibility', ['bungalow_analysis_id'])
    op.create_index('ix_lender_match_score', 'lendermatch', ['match_score'])
    op.create_index('ix_lender_specializations', 'lender', ['va_approved', 'specializes_multi_unit', 'specializes_tiny_homes'])
    op.create_index('ix_application_status', 'applicationtracker', ['application_status'])


def downgrade():
    # Drop all tables in reverse order
    op.drop_table('applicationtracker')
    op.drop_table('lendermatch')
    op.drop_table('lender')
    op.drop_table('valoaneligibility')
    op.drop_table('bungalowcourtanalysis')