#!/bin/bash
# Comprehensive Test Execution Script for Brookhaven Bungalow Court Application

set -e  # Exit on any error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
PROJECT_DIR="$(cd "$(dirname "\${BASH_SOURCE[0]}")" && pwd)"
TEST_RESULTS_DIR="$PROJECT_DIR/test-results"
COVERAGE_THRESHOLD=80
DOCKER_IMAGE_NAME="brookhaven-bungalow-test"
TEST_PORT=18000

# Create results directory
mkdir -p "$TEST_RESULTS_DIR"

# Logging functions
log() {
    echo -e "\${BLUE}[$(date +'%Y-%m-%d %H:%M:%S')]\${NC} $1"
}

success() {
    echo -e "\${GREEN}✅ $1\${NC}"
}

warning() {
    echo -e "\${YELLOW}⚠️  $1\${NC}"
}

error() {
    echo -e "\${RED}❌ $1\${NC}"
}

# Function to check prerequisites
check_prerequisites() {
    log "Checking prerequisites..."
    
    # Check Python
    if ! command -v python &> /dev/null; then
        error "Python is not installed or not in PATH"
        exit 1
    fi
    
    # Check pytest
    if ! python -c "import pytest" &> /dev/null; then
        error "pytest is not installed. Run: pip install -r requirements-test.txt"
        exit 1
    fi
    
    # Check Docker (optional)
    if command -v docker &> /dev/null; then
        success "Docker is available"
        DOCKER_AVAILABLE=true
    else
        warning "Docker not available - Docker tests will be skipped"
        DOCKER_AVAILABLE=false
    fi
    
    success "Prerequisites check passed"
}

# Function to run unit tests
run_unit_tests() {
    log "Running unit tests with coverage..."
    
    python -m pytest \
        tests/unit/ \
        --cov=app \
        --cov-report=xml \
        --cov-report=html \
        --cov-report=term-missing \
        --junitxml="$TEST_RESULTS_DIR/unit-tests.xml" \
        --verbose || return 1
    
    success "Unit tests passed"
    return 0
}

# Function to run integration tests
run_integration_tests() {
    log "Running integration tests..."
    
    python -m pytest \
        tests/integration/ \
        --junitxml="$TEST_RESULTS_DIR/integration-tests.xml" \
        --verbose \
        --tb=short || return 1
    
    success "Integration tests passed"
    return 0
}

# Function to run security tests
run_security_tests() {
    log "Running security validation tests..."
    
    python -m pytest \
        tests/validation/test_security_validation.py \
        --junitxml="$TEST_RESULTS_DIR/security-tests.xml" \
        --verbose || return 1
    
    success "Security tests passed"
    return 0
}

# Function to run Docker tests
run_docker_tests() {
    if [ "$DOCKER_AVAILABLE" != "true" ]; then
        warning "Skipping Docker tests - Docker not available"
        return 0
    fi
    
    log "Building Docker image for testing..."
    
    # Build test image
    if ! docker build -t "$DOCKER_IMAGE_NAME" .; then
        error "Failed to build Docker image"
        return 1
    fi
    
    log "Running Docker integration tests..."
    
    # Cleanup any existing test containers
    docker stop brookhaven-test-container 2>/dev/null || true
    docker rm brookhaven-test-container 2>/dev/null || true
    
    # Run container for testing
    if ! docker run -d \
        --name brookhaven-test-container \
        -p $TEST_PORT:8000 \
        -e DEBUG=true \
        "$DOCKER_IMAGE_NAME"; then
        error "Failed to start Docker container"
        return 1
    fi
    
    # Wait for container to be ready
    log "Waiting for container to be ready..."
    for i in $(seq 1 30); do
        if curl -f http://localhost:$TEST_PORT/api/v1/health >/dev/null 2>&1; then
            success "Container is ready"
            break
        fi
        if [ $i -eq 30 ]; then
            error "Container failed to become ready"
            docker logs brookhaven-test-container
            docker stop brookhaven-test-container
            docker rm brookhaven-test-container
            return 1
        fi
        sleep 2
    done
    
    # Run Docker-specific tests
    if ! python -m pytest \
        tests/integration/test_docker_integration.py \
        --junitxml="$TEST_RESULTS_DIR/docker-tests.xml" \
        --verbose \
        -s; then
        error "Docker tests failed"
        docker logs brookhaven-test-container
        docker stop brookhaven-test-container
        docker rm brookhaven-test-container
        return 1
    fi
    
    # Cleanup
    docker stop brookhaven-test-container
    docker rm brookhaven-test-container
    
    success "Docker tests passed"
    return 0
}

# Function to run all tests
run_all_tests() {
    log "Starting comprehensive test suite"
    
    FAILED_COUNT=0
    
    # Run unit tests
    if ! run_unit_tests; then
        FAILED_COUNT=$((FAILED_COUNT + 1))
        warning "Unit tests failed"
    fi
    
    # Run integration tests  
    if ! run_integration_tests; then
        FAILED_COUNT=$((FAILED_COUNT + 1))
        warning "Integration tests failed"
    fi
    
    # Run security tests
    if ! run_security_tests; then
        FAILED_COUNT=$((FAILED_COUNT + 1))
        warning "Security tests failed"
    fi
    
    # Run Docker tests (optional)
    run_docker_tests || warning "Docker tests failed (non-critical)"
    
    if [ $FAILED_COUNT -eq 0 ]; then
        success "All critical test suites passed!"
        return 0
    else
        error "$FAILED_COUNT critical test suites failed"
        return 1
    fi
}

# Main function
main() {
    check_prerequisites
    
    case "\${1:-all}" in
        "unit")
            run_unit_tests
            ;;
        "integration")
            run_integration_tests
            ;;
        "security")
            run_security_tests
            ;;
        "docker")
            run_docker_tests
            ;;
        "all"|"")
            run_all_tests
            ;;
        *)
            echo "Usage: $0 [unit|integration|security|docker|all]"
            exit 1
            ;;
    esac
}

# Run main function with all arguments
main "$@"
