#!/usr/bin/env python3
"""
Comprehensive test runner for the Brookhaven Tiny House Lot Automation System

This script provides various test execution options:
- Full test suite execution
- Test category filtering (unit, integration, scenarios)
- Performance testing
- Coverage reporting
- CI/CD integration support
"""

import sys
import os
import subprocess
import argparse
import time
from pathlib import Path
from typing import List, Optional


class TestRunner:
    """Comprehensive test runner with various execution modes"""
    
    def __init__(self, project_root: Path = None):
        self.project_root = project_root or Path(__file__).parent
        self.test_dir = self.project_root / "tests"
        self.coverage_dir = self.project_root / "htmlcov"
        
    def run_unit_tests(self, verbose: bool = False) -> int:
        """Run unit tests only"""
        print("🧪 Running Unit Tests")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir / "unit"),
            "-m", "unit",
            "--tb=short"
        ]
        
        if verbose:
            cmd.append("-v")
            
        return subprocess.call(cmd, cwd=self.project_root)
    
    def run_integration_tests(self, verbose: bool = False) -> int:
        """Run integration tests only"""
        print("🔗 Running Integration Tests")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir / "integration"),
            "-m", "integration",
            "--tb=short"
        ]
        
        if verbose:
            cmd.append("-v")
            
        return subprocess.call(cmd, cwd=self.project_root)
    
    def run_scenario_tests(self, verbose: bool = False) -> int:
        """Run edge case and scenario tests"""
        print("🎭 Running Scenario and Edge Case Tests")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir / "scenarios"),
            "-m", "scenarios",
            "--tb=short"
        ]
        
        if verbose:
            cmd.append("-v")
            
        return subprocess.call(cmd, cwd=self.project_root)
    
    def run_all_tests(self, verbose: bool = False, coverage: bool = True) -> int:
        """Run complete test suite"""
        print("🚀 Running Complete Test Suite")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir),
            "--tb=short"
        ]
        
        if verbose:
            cmd.append("-v")
        
        if coverage:
            cmd.extend([
                "--cov=app",
                "--cov-report=html",
                "--cov-report=term-missing",
                "--cov-fail-under=80"
            ])
        
        return subprocess.call(cmd, cwd=self.project_root)
    
    def run_quick_tests(self) -> int:
        """Run quick tests (excludes slow and network tests)"""
        print("⚡ Running Quick Test Suite")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir),
            "-m", "not slow and not network",
            "--tb=line",
            "-q"
        ]
        
        return subprocess.call(cmd, cwd=self.project_root)
    
    def run_network_tests(self, verbose: bool = False) -> int:
        """Run tests that require network connectivity"""
        print("🌐 Running Network-Dependent Tests")
        print("=" * 50)
        print("⚠️  These tests require internet connectivity")
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir),
            "-m", "network or arcgis or scraping",
            "--tb=short"
        ]
        
        if verbose:
            cmd.append("-v")
            
        return subprocess.call(cmd, cwd=self.project_root)
    
    def run_performance_tests(self, verbose: bool = False) -> int:
        """Run performance and load tests"""
        print("⚡ Running Performance Tests")
        print("=" * 50)
        print("⏱️  These tests may take several minutes")
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir),
            "-m", "slow",
            "--tb=short",
            "--durations=0"
        ]
        
        if verbose:
            cmd.append("-v")
            
        return subprocess.call(cmd, cwd=self.project_root)
    
    def run_component_tests(self, component: str, verbose: bool = False) -> int:
        """Run tests for specific component"""
        component_map = {
            "rules": "rules_engine",
            "arcgis": "arcgis_client", 
            "email": "email_service",
            "scraping": "web_scraping"
        }
        
        if component not in component_map:
            print(f"❌ Unknown component: {component}")
            print(f"Available components: {', '.join(component_map.keys())}")
            return 1
        
        test_file = f"test_{component_map[component]}.py"
        print(f"🔧 Running {component.title()} Component Tests")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir / "unit" / test_file),
            "--tb=short"
        ]
        
        if verbose:
            cmd.append("-v")
            
        return subprocess.call(cmd, cwd=self.project_root)
    
    def generate_coverage_report(self) -> int:
        """Generate detailed coverage report"""
        print("📊 Generating Coverage Report")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir),
            "--cov=app",
            "--cov-report=html",
            "--cov-report=term",
            "--cov-report=xml"
        ]
        
        result = subprocess.call(cmd, cwd=self.project_root)
        
        if result == 0 and self.coverage_dir.exists():
            print(f"\n📄 Coverage report generated: {self.coverage_dir / 'index.html'}")
            print("   Open in browser to view detailed coverage analysis")
        
        return result
    
    def run_ci_tests(self) -> int:
        """Run tests in CI/CD mode"""
        print("🏗️  Running CI/CD Test Suite")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir),
            "--cov=app",
            "--cov-report=xml",
            "--cov-fail-under=80",
            "--junitxml=test-results.xml",
            "--tb=short",
            "-q"
        ]
        
        return subprocess.call(cmd, cwd=self.project_root)
    
    def validate_test_environment(self) -> bool:
        """Validate test environment setup"""
        print("🔍 Validating Test Environment")
        print("=" * 50)
        
        checks = []
        
        # Check if test directory exists
        if self.test_dir.exists():
            checks.append(("✅ Test directory found", True))
        else:
            checks.append(("❌ Test directory missing", False))
        
        # Check if pytest is installed
        try:
            import pytest
            checks.append(("✅ Pytest installed", True))
        except ImportError:
            checks.append(("❌ Pytest not installed", False))
        
        # Check if coverage is available
        try:
            import coverage
            checks.append(("✅ Coverage.py available", True))
        except ImportError:
            checks.append(("❌ Coverage.py not installed", False))
        
        # Check if app module is importable
        try:
            sys.path.insert(0, str(self.project_root))
            import app
            checks.append(("✅ App module importable", True))
        except ImportError as e:
            checks.append((f"❌ App module import failed: {e}", False))
        
        # Print results
        all_passed = True
        for message, passed in checks:
            print(message)
            if not passed:
                all_passed = False
        
        if all_passed:
            print("\n🎉 Test environment validation passed!")
        else:
            print("\n⚠️  Test environment has issues that need to be resolved")
        
        return all_passed
    
    def list_available_tests(self) -> int:
        """List all available tests"""
        print("📋 Available Tests")
        print("=" * 50)
        
        cmd = [
            "python", "-m", "pytest",
            str(self.test_dir),
            "--collect-only",
            "-q"
        ]
        
        return subprocess.call(cmd, cwd=self.project_root)


def main():
    """Main test runner entry point"""
    parser = argparse.ArgumentParser(
        description="Brookhaven Tiny House Lot Automation System Test Runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run_tests.py                    # Run all tests
  python run_tests.py --unit             # Run unit tests only
  python run_tests.py --integration      # Run integration tests only
  python run_tests.py --scenarios        # Run scenario tests only
  python run_tests.py --quick            # Run quick tests (no slow/network)
  python run_tests.py --component rules  # Test rules engine only
  python run_tests.py --coverage         # Generate coverage report
  python run_tests.py --ci               # CI/CD mode
  python run_tests.py --validate         # Validate test environment
        """
    )
    
    # Test execution modes
    execution_group = parser.add_mutually_exclusive_group()
    execution_group.add_argument(
        "--unit", action="store_true",
        help="Run unit tests only"
    )
    execution_group.add_argument(
        "--integration", action="store_true", 
        help="Run integration tests only"
    )
    execution_group.add_argument(
        "--scenarios", action="store_true",
        help="Run scenario and edge case tests only"
    )
    execution_group.add_argument(
        "--quick", action="store_true",
        help="Run quick tests (excludes slow and network tests)"
    )
    execution_group.add_argument(
        "--network", action="store_true",
        help="Run network-dependent tests only"
    )
    execution_group.add_argument(
        "--performance", action="store_true",
        help="Run performance tests only"
    )
    execution_group.add_argument(
        "--component", type=str,
        choices=["rules", "arcgis", "email", "scraping"],
        help="Run tests for specific component"
    )
    execution_group.add_argument(
        "--coverage", action="store_true",
        help="Generate coverage report"
    )
    execution_group.add_argument(
        "--ci", action="store_true",
        help="Run in CI/CD mode"
    )
    execution_group.add_argument(
        "--validate", action="store_true",
        help="Validate test environment"
    )
    execution_group.add_argument(
        "--list", action="store_true",
        help="List available tests"
    )
    
    # Options
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Verbose test output"
    )
    parser.add_argument(
        "--no-coverage", action="store_true",
        help="Disable coverage reporting for full test run"
    )
    
    args = parser.parse_args()
    
    # Initialize test runner
    runner = TestRunner()
    
    # Execute based on arguments
    start_time = time.time()
    
    try:
        if args.validate:
            success = runner.validate_test_environment()
            return 0 if success else 1
        elif args.list:
            return runner.list_available_tests()
        elif args.unit:
            result = runner.run_unit_tests(verbose=args.verbose)
        elif args.integration:
            result = runner.run_integration_tests(verbose=args.verbose)
        elif args.scenarios:
            result = runner.run_scenario_tests(verbose=args.verbose)
        elif args.quick:
            result = runner.run_quick_tests()
        elif args.network:
            result = runner.run_network_tests(verbose=args.verbose)
        elif args.performance:
            result = runner.run_performance_tests(verbose=args.verbose)
        elif args.component:
            result = runner.run_component_tests(args.component, verbose=args.verbose)
        elif args.coverage:
            result = runner.generate_coverage_report()
        elif args.ci:
            result = runner.run_ci_tests()
        else:
            # Default: run all tests
            coverage = not args.no_coverage
            result = runner.run_all_tests(verbose=args.verbose, coverage=coverage)
        
        # Print execution summary
        end_time = time.time()
        duration = end_time - start_time
        
        print("\n" + "=" * 70)
        if result == 0:
            print(f"✅ Tests completed successfully in {duration:.2f} seconds")
        else:
            print(f"❌ Tests failed after {duration:.2f} seconds")
        print("=" * 70)
        
        return result
        
    except KeyboardInterrupt:
        print("\n⚠️  Test execution interrupted by user")
        return 130
    except Exception as e:
        print(f"\n❌ Test execution failed with error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())