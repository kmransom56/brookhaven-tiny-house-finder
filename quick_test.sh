#!/bin/bash
# Quick test script for Enhanced Bungalow Analyzer

echo "🧪 Quick Test - Enhanced Bungalow Analyzer"
echo "========================================="

cd "$(dirname "$0")"

# Test 1: Validate startup
echo "1️⃣ Running startup validation..."
python validate_startup.py
if [ $? -eq 0 ]; then
    echo "✅ Startup validation passed"
else
    echo "❌ Startup validation failed"
    exit 1
fi

echo

# Test 2: Test local Python app
echo "2️⃣ Testing local application startup..."
timeout 10s python bungalow_enhanced.py --port 11099 &
APP_PID=$!
sleep 3

if kill -0 $APP_PID 2>/dev/null; then
    echo "✅ Local application starts successfully"
    kill $APP_PID 2>/dev/null
else
    echo "❌ Local application failed to start"
fi

echo

# Test 3: Test Docker build
echo "3️⃣ Testing Docker build..."
if docker-compose -f docker-compose.enhanced.yml build --no-cache >/dev/null 2>&1; then
    echo "✅ Docker build successful"
else
    echo "❌ Docker build failed"
    echo "   Run: docker-compose -f docker-compose.enhanced.yml build --no-cache"
    exit 1
fi

echo
echo "🎉 All tests passed! Ready to start with Docker."
echo "   Run: docker-compose -f docker-compose.enhanced.yml up"
