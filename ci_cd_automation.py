"""
CI/CD Test Automation Configuration and Scripts
"""

import os
import sys
import json
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Any


class TestOrchestrator:
    """Orchestrate test execution for CI/CD pipeline"""
    
    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.results = {
            'unit_tests': {},
            'integration_tests': {},
            'security_tests': {},
            'performance_tests': {},
            'docker_tests': {}
        }
        self.coverage_threshold = 80.0
    
    def run_unit_tests(self) -> Dict[str, Any]:
        """Run unit tests with coverage"""
        print("Running unit tests...")
        
        cmd = [
            'python', '-m', 'pytest',
            'tests/unit/',
            '--cov=app',
            '--cov-report=xml',
            '--cov-report=html',
            '--junitxml=test-results/unit-tests.xml',
            '-v'
        ]
        
        result = self._run_command(cmd)
        
        # Parse coverage from output
        coverage_percent = self._extract_coverage_percent(result.stdout)
        
        self.results['unit_tests'] = {
            'exit_code': result.returncode,
            'passed': result.returncode == 0,
            'coverage_percent': coverage_percent,
            'meets_threshold': coverage_percent >= self.coverage_threshold
        }
        
        return self.results['unit_tests']
    
    def run_integration_tests(self) -> Dict[str, Any]:
        """Run integration tests"""
        print("Running integration tests...")
        
        cmd = [
            'python', '-m', 'pytest',
            'tests/integration/',
            '--junitxml=test-results/integration-tests.xml',
            '-v'
        ]
        
        result = self._run_command(cmd)
        
        self.results['integration_tests'] = {
            'exit_code': result.returncode,
            'passed': result.returncode == 0
        }
        
        return self.results['integration_tests']
    
    def run_all_tests(self) -> Dict[str, Any]:
        """Run all test suites"""
        print("Starting comprehensive test suite...")
        
        # Create results directory
        os.makedirs('test-results', exist_ok=True)
        
        # Run test suites
        overall_success = True
        
        unit_result = self.run_unit_tests()
        if not unit_result['passed']:
            overall_success = False
        
        integration_result = self.run_integration_tests()
        if not integration_result['passed']:
            overall_success = False
        
        # Generate summary report
        self._generate_summary_report(overall_success)
        
        return {
            'overall_success': overall_success,
            'results': self.results
        }
    
    def _run_command(self, cmd: List[str]):
        """Run command and return result"""
        try:
            result = subprocess.run(
                cmd,
                cwd=self.project_root,
                capture_output=True,
                text=True,
                timeout=600
            )
            return result
        except Exception as e:
            print(f"Command failed: {e}")
            raise
    
    def _extract_coverage_percent(self, output: str) -> float:
        """Extract coverage percentage from pytest output"""
        # Look for coverage percentage in output - simple pattern
        lines = output.split('\n')
        for line in lines:
            if 'TOTAL' in line and '%' in line:
                # Extract last percentage from line
                parts = line.split()
                for part in reversed(parts):
                    if part.endswith('%'):
                        try:
                            return float(part[:-1])
                        except ValueError:
                            continue
        
        return 0.0
    
    def _generate_summary_report(self, overall_success: bool):
        """Generate test summary report"""
        report = {
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
            'overall_success': overall_success,
            'test_results': self.results
        }
        
        # Save JSON report
        with open('test-results/summary.json', 'w') as f:
            json.dump(report, f, indent=2)
        
        print("Test summary report generated")
        print(f"Overall result: {'PASS' if overall_success else 'FAIL'}")


def create_github_actions_workflow():
    """Create GitHub Actions workflow file"""
    workflow_content = '''name: Brookhaven Bungalow Court CI/CD

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    
    steps:
    - name: Checkout code
      uses: actions/checkout@v4
    
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: '3.11'
    
    - name: Install dependencies
      run: |
        python -m pip install --upgrade pip
        cd tiny_house_lot_finder
        pip install -r requirements.txt
        pip install -r requirements-test.txt
    
    - name: Run tests
      run: |
        cd tiny_house_lot_finder
        python -m pytest tests/ --cov=app --cov-report=xml -v
      env:
        DEBUG: 'true'
'''
    
    # Ensure .github/workflows directory exists
    os.makedirs('.github/workflows', exist_ok=True)
    
    with open('.github/workflows/ci-cd.yml', 'w') as f:
        f.write(workflow_content)
    
    print("Created GitHub Actions workflow")


def main():
    """Main entry point"""
    orchestrator = TestOrchestrator('.')
    result = orchestrator.run_all_tests()
    success = result.get('overall_success', False)
    
    if not success:
        sys.exit(1)


if __name__ == '__main__':
    main()
