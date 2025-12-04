#!/bin/bash

# Brookhaven Bungalow Court Lot & Lender Analyzer
# Custom Port Startup Script
# This script starts the application on a custom port in the 11000-12000 range

set -e

# Configuration
APP_PORT=${1:-11001}  # Default to 11001 if no port provided
APP_HOST="0.0.0.0"
APP_NAME="Brookhaven Bungalow Court Analyzer"

echo "=================================================="
echo "🏘️  $APP_NAME"
echo "=================================================="
echo "Starting application on port $APP_PORT"
echo "Access URL: http://localhost:$APP_PORT"
echo "API Documentation: http://localhost:$APP_PORT/docs"
echo "Status Check: http://localhost:$APP_PORT/status"
echo "=================================================="

# Check if port is available
if command -v netstat >/dev/null 2>&1; then
    if netstat -tuln 2>/dev/null | grep -q ":$APP_PORT "; then
        echo "⚠️  WARNING: Port $APP_PORT appears to be in use"
        echo "   Try a different port: ./start_on_custom_port.sh 11002"
        exit 1
    fi
elif command -v ss >/dev/null 2>&1; then
    if ss -tuln 2>/dev/null | grep -q ":$APP_PORT "; then
        echo "⚠️  WARNING: Port $APP_PORT appears to be in use"
        echo "   Try a different port: ./start_on_custom_port.sh 11002"
        exit 1
    fi
fi

# Check if we're in the right directory
if [ ! -f "main.py" ]; then
    echo "❌ Error: main.py not found. Please run this script from the tiny_house_lot_finder directory"
    exit 1
fi

# Check for virtual environment
if [ ! -d "../.venv" ] && [ ! -d "venv" ] && [ -z "$VIRTUAL_ENV" ]; then
    echo "⚠️  WARNING: No virtual environment detected"
    echo "   Consider creating one: python -m venv venv && source venv/bin/activate"
fi

# Start the application
echo "🚀 Starting Brookhaven Bungalow Court Analyzer..."
echo "   Port: $APP_PORT"
echo "   Host: $APP_HOST"
echo ""
echo "Press Ctrl+C to stop the application"
echo ""

# Start with uvicorn
if command -v uvicorn >/dev/null 2>&1; then
    uvicorn main:app --host "$APP_HOST" --port "$APP_PORT" --reload
else
    # Fallback to python module
    python -m uvicorn main:app --host "$APP_HOST" --port "$APP_PORT" --reload
fi