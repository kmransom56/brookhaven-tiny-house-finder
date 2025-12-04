#!/bin/bash

# Brookhaven Bungalow Court - Frontend Integration Deployment Script
# This script deploys the integrated frontend-backend system

set -e

echo "🏠 Brookhaven Bungalow Court - Frontend Integration Deployment"
echo "============================================================="

# Check if we're in the right directory
if [ ! -f "tiny_house_lot_finder/main.py" ]; then
    echo "❌ Error: Please run this script from the root directory (where tiny_house_lot_finder/ is located)"
    exit 1
fi

cd tiny_house_lot_finder

echo "📋 1. Checking system requirements..."

# Check Python version
if command -v python3 &> /dev/null; then
    PYTHON_VERSION=$(python3 --version 2>&1 | cut -d' ' -f2)
    echo "✅ Python version: $PYTHON_VERSION"
else
    echo "❌ Python 3 is required but not installed"
    exit 1
fi

# Check if pip is available
if ! command -v pip3 &> /dev/null; then
    echo "❌ pip3 is required but not installed"
    exit 1
fi

echo "📦 2. Installing dependencies..."

# Install Python dependencies
pip3 install -r requirements.txt

echo "🗄️  3. Setting up database..."

# Initialize database with Alembic
if [ ! -d "alembic/versions" ] || [ -z "$(ls -A alembic/versions)" ]; then
    echo "   Creating initial migration..."
    alembic revision --autogenerate -m "Initial migration"
fi

echo "   Running database migrations..."
alembic upgrade head

echo "🌐 4. Configuring environment..."

# Create .env file if it doesn't exist
if [ ! -f ".env" ]; then
    echo "   Creating .env file from template..."
    cp .env.example .env
    echo "   ⚠️  Please edit .env file with your configuration"
fi

echo "🎨 5. Verifying frontend assets..."

# Check if static files exist
if [ ! -f "static/index.html" ]; then
    echo "❌ Frontend HTML file not found"
    exit 1
fi

if [ ! -f "static/css/style.css" ]; then
    echo "❌ Frontend CSS file not found"
    exit 1
fi

if [ ! -f "static/js/app.js" ]; then
    echo "❌ Frontend JavaScript file not found"
    exit 1
fi

echo "✅ Frontend assets verified"

echo "🧪 6. Running system tests..."

# Test basic imports
echo "   Testing Python imports..."
python3 -c "
try:
    from main import app
    from app.core.config import settings
    print('✅ Core imports successful')
except ImportError as e:
    print(f'❌ Import error: {e}')
    exit(1)
"

# Test database connection
echo "   Testing database connection..."
python3 -c "
try:
    import asyncio
    from app.core.database import create_db_and_tables
    
    async def test_db():
        await create_db_and_tables()
        print('✅ Database connection successful')
    
    asyncio.run(test_db())
except Exception as e:
    print(f'❌ Database error: {e}')
    exit(1)
"

echo "🚀 7. Starting the integrated application..."

# Function to cleanup on exit
cleanup() {
    echo ""
    echo "🛑 Shutting down application..."
    if [ ! -z "$UVICORN_PID" ]; then
        kill $UVICORN_PID 2>/dev/null
    fi
    exit 0
}

# Set trap for cleanup
trap cleanup INT TERM

# Start the FastAPI server
echo "   Starting FastAPI server on http://localhost:8000"
echo "   Frontend available at: http://localhost:8000"
echo "   API documentation at: http://localhost:8000/docs"
echo "   Press Ctrl+C to stop"

# Start uvicorn in background and capture PID
uvicorn main:app --host 0.0.0.0 --port 8000 --reload &
UVICORN_PID=$!

# Wait for the server to start
sleep 2

# Test if the server is running
echo "🔍 8. Testing application endpoints..."

# Test root endpoint (frontend)
echo "   Testing frontend..."
if curl -s -f "http://localhost:8000/" > /dev/null; then
    echo "✅ Frontend accessible"
else
    echo "❌ Frontend not accessible"
fi

# Test API health endpoint
echo "   Testing API health..."
if curl -s -f "http://localhost:8000/api/v1/health" > /dev/null; then
    echo "✅ API health check passed"
else
    echo "❌ API health check failed"
fi

# Test static files
echo "   Testing static file serving..."
if curl -s -f "http://localhost:8000/static/css/style.css" > /dev/null; then
    echo "✅ Static files served correctly"
else
    echo "❌ Static files not accessible"
fi

echo ""
echo "🎉 DEPLOYMENT COMPLETE!"
echo "============================================================="
echo "📱 Frontend Application: http://localhost:8000"
echo "📚 API Documentation: http://localhost:8000/docs"
echo "🔍 Health Check: http://localhost:8000/status"
echo ""
echo "✨ Features Available:"
echo "   • Dashboard with lot analytics and charts"
echo "   • Interactive map with lot visualization"
echo "   • Lot analysis forms (address and coordinates)"
echo "   • Bungalow court financial analysis"
echo "   • Lender database and matching"
echo "   • Administrative controls"
echo "   • Real-time system health monitoring"
echo ""
echo "📝 Next Steps:"
echo "   1. Configure your .env file with proper settings"
echo "   2. Set up email notifications (SMTP settings)"
echo "   3. Configure ArcGIS credentials for zoning data"
echo "   4. Populate lender database"
echo "   5. Schedule automated scraping jobs"
echo ""
echo "🔧 Troubleshooting:"
echo "   • Check logs in tiny_house_finder.log"
echo "   • Verify .env configuration"
echo "   • Ensure all dependencies are installed"
echo "   • Check database connectivity"
echo ""

# Keep the server running
wait $UVICORN_PID