#!/bin/bash

# Enhanced Brookhaven Bungalow Court System Deployment Script
# This script deploys the complete integrated system

set -e  # Exit on any error

echo "🏠 Deploying Enhanced Brookhaven Bungalow Court System..."

# Check if we're in the right directory
if [ ! -f "main.py" ]; then
    echo "❌ Error: Please run this script from the tiny_house_lot_finder directory"
    exit 1
fi

# Check if Python virtual environment exists
if [ ! -d ".venv" ] && [ ! -d "venv" ] && [ -z "$VIRTUAL_ENV" ]; then
    echo "⚠️  No virtual environment detected. Creating one..."
    python3 -m venv .venv
    source .venv/bin/activate
fi

# Install/upgrade dependencies
echo "📦 Installing dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Run database migrations
echo "🗃️  Running database migrations..."
if [ ! -f "alembic.ini" ]; then
    echo "❌ Error: alembic.ini not found. Please check your installation."
    exit 1
fi

# Initialize Alembic if not already initialized
if [ ! -d "alembic/versions" ] || [ -z "$(ls -A alembic/versions)" ]; then
    echo "🔧 Initializing database migration..."
    alembic upgrade head
else
    echo "🔄 Updating database schema..."
    alembic upgrade head
fi

# Populate sample lender data
echo "🏦 Populating sample lender data..."
python app/scripts/populate_lenders.py

# Validate critical fixes
echo "🛡️  Validating security and performance fixes..."
if [ -f "validate_critical_fixes.py" ]; then
    python validate_critical_fixes.py
else
    echo "ℹ️  Validation script not found, skipping..."
fi

# Test the installation
echo "🧪 Testing installation..."
python -c "
import asyncio
from app.core.database import create_db_and_tables
from app.services.arcgis_client import gis_client
from app.services.lender_service import lender_service
from app.models import Lender, BungalowCourtAnalysis
from sqlmodel import select

async def test_installation():
    try:
        # Test database creation
        await create_db_and_tables()
        print('✅ Database tables created/verified')
        
        # Test ArcGIS connection
        result = await gis_client.test_connection()
        print(f'✅ ArcGIS connection: {\"OK\" if result else \"Warning - could not connect\"}')
        
        # Test lender data
        from app.core.database import get_async_session
        async with get_async_session() as session:
            lender_query = select(Lender)
            result = await session.exec(lender_query)
            lenders = result.all()
            print(f'✅ Lender database: {len(lenders)} lenders loaded')
        
        print('✅ Installation test completed successfully')
        
    except Exception as e:
        print(f'❌ Installation test failed: {e}')
        exit(1)

asyncio.run(test_installation())
"

# Create systemd service file (optional)
echo "📋 Creating systemd service file (optional)..."
cat > tiny-house-finder.service << EOF
[Unit]
Description=Enhanced Brookhaven Bungalow Court System
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=$(pwd)
Environment="PATH=$(pwd)/.venv/bin"
ExecStart=$(pwd)/.venv/bin/python main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

echo "📄 Service file created at: $(pwd)/tiny-house-finder.service"
echo "   To install: sudo cp tiny-house-finder.service /etc/systemd/system/"
echo "   To enable: sudo systemctl enable tiny-house-finder"
echo "   To start: sudo systemctl start tiny-house-finder"

# Create sample environment file if it doesn't exist
if [ ! -f ".env" ]; then
    echo "🔧 Creating sample environment file..."
    cat > .env << EOF
# Enhanced Brookhaven Bungalow Court System Configuration

# Application Settings
DEBUG=true
APP_NAME="Enhanced Brookhaven Bungalow Court Analyzer"
APP_VERSION="2.0.0"

# Database Configuration
DATABASE_URL="sqlite+aiosqlite:///./brookhaven_enhanced.db"

# Email Configuration (Gmail example)
SMTP_HOST="smtp.gmail.com"
SMTP_PORT=587
SMTP_USER="your-email@gmail.com"
SMTP_PASSWORD="your-app-password"
NOTIFY_EMAIL="your-email@gmail.com"

# ArcGIS Configuration
BROOKHAVEN_ARCGIS_BASE="https://maps.brookhavenga.gov/arcgis/rest/services"

# VA Loan Configuration
VA_MAX_ELIGIBILITY=766550
TARGET_HOUSE_SIZE_SQFT=700
ESTIMATED_BUILD_COST_PER_SQFT=220

# Security Configuration
ALLOWED_ORIGINS="http://localhost:3000,http://localhost:8000"
ALLOWED_HOSTS="localhost,127.0.0.1"

# Rate Limiting
RATE_LIMIT_PER_MINUTE=60
RATE_LIMIT_PER_HOUR=1000

# Feature Flags
ENABLE_NOTIFICATIONS=true
ENABLE_WEEKLY_REPORTS=true
ENABLE_ARCGIS_QUERIES=true
ENABLE_WEB_SCRAPING=true
ENABLE_BACKGROUND_JOBS=true

# Logging
LOG_LEVEL="INFO"
LOG_FILE="enhanced_bungalow_system.log"
EOF

    echo "📝 Sample .env file created. Please update with your actual configuration."
fi

# Display deployment summary
echo ""
echo "🎉 Enhanced Brookhaven Bungalow Court System Deployment Complete!"
echo ""
echo "📊 System Features:"
echo "   ✅ Tiny House Analysis (≤800 sq ft)"
echo "   ✅ Bungalow Court Analysis (4-10 units)"
echo "   ✅ Multi-unit VA Loan Eligibility"
echo "   ✅ Lender Matching & Application Tracking"
echo "   ✅ Financial Cash Flow Analysis"
echo "   ✅ Enhanced Email Notifications"
echo "   ✅ Security Hardened & Performance Optimized"
echo ""
echo "🔗 API Endpoints:"
echo "   • Health Check: http://localhost:8000/api/v1/health"
echo "   • API Docs: http://localhost:8000/docs"
echo "   • Lot Analysis: POST /api/v1/lots/score-address"
echo "   • Bungalow Analysis: POST /api/v1/bungalow/analyze_lot"
echo "   • Lender Search: GET /api/v1/bungalow/lenders"
echo "   • Enhanced Lot View: GET /api/v1/bungalow/lots/{id}/enhanced"
echo ""
echo "🚀 To start the system:"
echo "   python main.py"
echo ""
echo "📖 For more information, see:"
echo "   • README.md - Basic usage and configuration"
echo "   • ENHANCED_BUNGALOW_INTEGRATION_SUMMARY.md - Complete feature overview"
echo "   • CRITICAL_FIXES_REPORT.md - Security and performance details"
echo ""
echo "💡 Next Steps:"
echo "   1. Update .env with your email configuration"
echo "   2. Test the system with: curl http://localhost:8000/api/v1/health"
echo "   3. Access API documentation at http://localhost:8000/docs"
echo "   4. Try the enhanced analysis endpoints"
echo ""
echo "✨ Happy developing!"