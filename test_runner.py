#!/usr/bin/env python3
"""
Simple Test Runner for Brookhaven Bungalow Court Application
"""

import sys
import subprocess
import os
from pathlib import Path


def run_command(cmd, cwd=None):
    """Run a command and return the result"""
    print(f"Running: {' '.join(cmd)}")
    try:
        result = subprocess.run(
            cmd, cwd=cwd, check=True, capture_output=True, text=True
        )
        print(f"✅ Success: {' '.join(cmd)}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"❌ Failed: {' '.join(cmd)}")
        print(f"Error: {e.stderr}")
        return False


def main():
    """Main test runner"""
    project_dir = Path(__file__).parent

    print("🚀 Starting Brookhaven Bungalow Court Test Suite")
    print("=" * 50)

    # Change to project directory
    os.chdir(project_dir)

    # Determine which tests to run
    test_type = sys.argv[1] if len(sys.argv) > 1 else "all"

    success = True

    if test_type in ["unit", "all"]:
        print("\n🧪 Running Unit Tests...")
        cmd = [
            "python",
            "-m",
            "pytest",
            "tests/unit/",
            "--cov=app",
            "--cov-report=term-missing",
            "-v",
        ]
        success &= run_command(cmd)

    if test_type in ["integration", "all"]:
        print("\n🔗 Running Integration Tests...")
        cmd = ["python", "-m", "pytest", "tests/integration/", "-v"]
        success &= run_command(cmd)

    if test_type in ["security", "all"]:
        print("\n🔒 Running Security Tests...")
        cmd = [
            "python",
            "-m",
            "pytest",
            "tests/validation/test_security_validation.py",
            "-v",
        ]
        success &= run_command(cmd)

    print("\n" + "=" * 50)
    if success:
        print("✅ All tests passed!")
        sys.exit(0)
    else:
        print("❌ Some tests failed!")
        sys.exit(1)


if __name__ == "__main__":
    main()
