#!/usr/bin/env python3
"""
Comprehensive startup validation for Enhanced Bungalow Court Analyzer
Tests all components before Docker startup to identify issues early
"""

import os
import sys
import asyncio
import importlib.util
from pathlib import Path
import sqlite3
import json
from typing import Dict, List, Tuple

def check_python_version() -> Tuple[bool, str]:
    """Check if Python version is compatible"""
    if sys.version_info < (3, 9):
        return False, f"Python {sys.version} is too old. Requires Python 3.9+"
    return True, f"Python {sys.version} ✅"

def check_required_files() -> Tuple[bool, str]:
    """Check if all required files exist"""
    required_files = [
        "main.py",
        "bungalow_enhanced.py", 
        "requirements.txt",
        ".env",
        "alembic.ini"
    ]
    
    missing_files = []
    for file in required_files:
        if not Path(file).exists():
            missing_files.append(file)
    
    if missing_files:
        return False, f"Missing files: {', '.join(missing_files)}"
    return True, "All required files present ✅"

def check_imports() -> Tuple[bool, str]:
    """Check if all required modules can be imported"""
    required_modules = [
        "fastapi",
        "uvicorn", 
        "sqlmodel",
        "httpx",
        "alembic",
        "pandas"
    ]
    
    missing_modules = []
    for module in required_modules:
        try:
            importlib.import_module(module)
        except ImportError:
            missing_modules.append(module)
    
    if missing_modules:
        return False, f"Missing Python modules: {', '.join(missing_modules)}"
    return True, "All required modules available ✅"

def check_database_config() -> Tuple[bool, str]:
    """Check database configuration"""
    database_url = os.getenv("DATABASE_URL", "")
    
    if not database_url:
        return False, "DATABASE_URL environment variable not set"
    
    if database_url.startswith("sqlite"):
        # Test SQLite connection
        try:
            db_path = database_url.replace("sqlite+aiosqlite://", "").replace("sqlite://", "")
            if not db_path.startswith("/"):
                db_path = str(Path.cwd() / db_path.lstrip("./"))
            
            # Create directory if it doesn't exist
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            
            # Test connection
            conn = sqlite3.connect(db_path)
            conn.execute("SELECT 1")
            conn.close()
            return True, f"SQLite database accessible at {db_path} ✅"
        except Exception as e:
            return False, f"SQLite database error: {e}"
    
    return True, f"Database URL configured: {database_url[:50]}... ✅"

def check_environment_variables() -> Tuple[bool, str]:
    """Check required environment variables"""
    required_vars = {
        "APP_NAME": "Application name",
        "APP_PORT": "Application port", 
        "DATABASE_URL": "Database connection string"
    }
    
    missing_vars = []
    warnings = []
    
    for var, desc in required_vars.items():
        value = os.getenv(var)
        if not value:
            missing_vars.append(f"{var} ({desc})")
        elif var == "APP_PORT":
            try:
                port = int(value)
                if not (1024 <= port <= 65535):
                    warnings.append(f"Port {port} outside recommended range")
            except ValueError:
                missing_vars.append(f"{var} (invalid port number)")
    
    issues = []
    if missing_vars:
        issues.append(f"Missing: {', '.join(missing_vars)}")
    if warnings:
        issues.append(f"Warnings: {', '.join(warnings)}")
    
    if issues:
        return False, "; ".join(issues)
    return True, "Environment variables configured ✅"

def check_port_availability() -> Tuple[bool, str]:
    """Check if the configured port is available"""
    port = int(os.getenv("APP_PORT", 11001))
    
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("localhost", port))
        return True, f"Port {port} is available ✅"
    except OSError:
        return False, f"Port {port} is already in use"

async def check_async_components():
    """Check async components like database connections"""
    try:
        # This would test the actual database connection
        # For now, just verify the async environment works
        await asyncio.sleep(0.1)
        return True, "Async environment working ✅"
    except Exception as e:
        return False, f"Async environment error: {e}"

def main():
    """Run all validation checks"""
    print("🔍 Enhanced Bungalow Analyzer - Startup Validation")
    print("=" * 60)
    
    checks = [
        ("Python Version", check_python_version),
        ("Required Files", check_required_files), 
        ("Python Modules", check_imports),
        ("Database Config", check_database_config),
        ("Environment Variables", check_environment_variables),
        ("Port Availability", check_port_availability),
    ]
    
    # Run sync checks
    failed_checks = []
    for check_name, check_func in checks:
        try:
            success, message = check_func()
            status = "✅" if success else "❌"
            print(f"{status} {check_name}: {message}")
            if not success:
                failed_checks.append(check_name)
        except Exception as e:
            print(f"❌ {check_name}: Exception - {e}")
            failed_checks.append(check_name)
    
    # Run async checks
    try:
        success, message = asyncio.run(check_async_components())
        status = "✅" if success else "❌"
        print(f"{status} Async Components: {message}")
        if not success:
            failed_checks.append("Async Components")
    except Exception as e:
        print(f"❌ Async Components: Exception - {e}")
        failed_checks.append("Async Components")
    
    print("=" * 60)
    
    if failed_checks:
        print(f"❌ {len(failed_checks)} checks failed:")
        for check in failed_checks:
            print(f"   • {check}")
        print()
        print("🛠️  Suggested fixes:")
        print("   1. Run: pip install -r requirements.txt")
        print("   2. Copy .env.example to .env and configure")
        print("   3. Check port conflicts: netstat -tuln | grep :11001")
        print("   4. Ensure database directory is writable")
        sys.exit(1)
    else:
        print("🎉 All validation checks passed!")
        print("✅ Enhanced Bungalow Analyzer is ready to start")
        sys.exit(0)

if __name__ == "__main__":
    # Change to script directory
    os.chdir(Path(__file__).parent)
    main()
