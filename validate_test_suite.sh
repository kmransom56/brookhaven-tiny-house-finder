#!/bin/bash
# Test Suite Validation Script - Verify all test components are properly set up

echo "🔍 Validating Brookhaven Bungalow Court Test Suite Setup..."
echo "=============================================================="

# Check if we're in the right directory
if [ ! -f "main.py" ]; then
    echo "❌ Error: Run this script from the tiny_house_lot_finder directory"
    exit 1
fi

VALIDATION_PASSED=0
VALIDATION_TOTAL=0

validate_file() {
    local file_path="$1"
    local description="$2"
    
    VALIDATION_TOTAL=$((VALIDATION_TOTAL + 1))
    
    if [ -f "$file_path" ]; then
        echo "✅ $description"
        VALIDATION_PASSED=$((VALIDATION_PASSED + 1))
    else
        echo "❌ Missing: $description ($file_path)"
    fi
}

validate_directory() {
    local dir_path="$1"
    local description="$2"
    
    VALIDATION_TOTAL=$((VALIDATION_TOTAL + 1))
    
    if [ -d "$dir_path" ]; then
        echo "✅ $description"
        VALIDATION_PASSED=$((VALIDATION_PASSED + 1))
    else
        echo "❌ Missing: $description ($dir_path)"
    fi
}

echo ""
echo "📂 Validating Test Directory Structure..."
echo "----------------------------------------"
validate_directory "tests" "Tests directory"
validate_directory "tests/unit" "Unit tests directory"
validate_directory "tests/integration" "Integration tests directory"
validate_directory "tests/validation" "Validation tests directory"
validate_directory "tests/performance" "Performance tests directory"
validate_directory "tests/fixtures" "Test fixtures directory"

echo ""
echo "📝 Validating Test Files..."
echo "---------------------------"
validate_file "tests/conftest.py" "Pytest configuration and fixtures"
validate_file "tests/fixtures/test_data.py" "Test data fixtures"
validate_file "tests/unit/test_va_loan_calculations.py" "VA loan calculation tests"
validate_file "tests/integration/test_api_endpoints.py" "API endpoint tests"
validate_file "tests/integration/test_docker_integration.py" "Docker integration tests"
validate_file "tests/integration/test_database_connectivity.py" "Database connectivity tests"
validate_file "tests/validation/test_security_validation.py" "Security validation tests"
validate_file "tests/performance/test_performance.py" "Performance tests"

echo ""
echo "⚙️  Validating Configuration Files..."
echo "------------------------------------"
validate_file "pytest.ini" "Pytest configuration"
validate_file ".coveragerc" "Coverage configuration"
validate_file "requirements-test.txt" "Test requirements"

echo ""
echo "🚀 Validating Execution Scripts..."
echo "---------------------------------"
validate_file "run_tests.sh" "Test execution script"
validate_file "test_runner.py" "Python test runner"
validate_file "ci_cd_automation.py" "CI/CD automation script"

echo ""
echo "📋 Validating Documentation..."
echo "-----------------------------"
validate_file "TEST_SUITE_DOCUMENTATION.md" "Test suite documentation"
validate_file "TEST_IMPLEMENTATION_SUMMARY.md" "Implementation summary"

echo ""
echo "🔧 Validating CI/CD Pipeline..."
echo "------------------------------"
validate_file "../.github/workflows/ci-cd.yml" "GitHub Actions workflow"

echo ""
echo "=============================================================="
echo "📊 Validation Summary"
echo "=============================================================="
echo "Passed: $VALIDATION_PASSED / $VALIDATION_TOTAL"

if [ $VALIDATION_PASSED -eq $VALIDATION_TOTAL ]; then
    echo "✅ All test suite components are properly set up!"
    echo ""
    echo "🚀 Ready to run tests:"
    echo "  ./run_tests.sh              # Run all tests"
    echo "  python test_runner.py unit  # Run unit tests only"
    echo "  python -m pytest tests/unit/ -v  # Direct pytest execution"
    exit 0
else
    echo "❌ Some test suite components are missing."
    echo "Please ensure all required files are created before running tests."
    exit 1
fi
