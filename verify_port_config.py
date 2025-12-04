#!/usr/bin/env python
"""
Verification script for Brookhaven Bungalow Court Analyzer port configuration
Tests if the application starts correctly on the specified port
"""
import argparse
import asyncio
import aiohttp
import sys
import time
from typing import Optional

async def test_port_availability(port: int) -> bool:
    """Test if a port is available"""
    import socket
    
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(1)
        result = sock.connect_ex(('127.0.0.1', port))
        sock.close()
        return result != 0  # True if port is available
    except:
        return True

async def test_application_health(port: int, timeout: int = 30) -> Optional[dict]:
    """Test if the application is responding on the specified port"""
    url = f"http://localhost:{port}/status"
    
    print(f"🔍 Testing application health at {url}")
    
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
        for attempt in range(timeout):
            try:
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        print(f"✅ Application is healthy!")
                        print(f"   Status: {data.get('status', 'unknown')}")
                        print(f"   Version: {data.get('version', 'unknown')}")
                        print(f"   Response time: {attempt + 1}s")
                        return data
                    else:
                        print(f"⚠️  Application responded with status {response.status}")
                        return None
            except Exception as e:
                if attempt < 5:  # Only show first few attempts
                    print(f"   Attempt {attempt + 1}: Waiting for application to start...")
                elif attempt == 5:
                    print(f"   ... (continuing to wait)")
                await asyncio.sleep(1)
        
        print(f"❌ Application did not respond within {timeout} seconds")
        return None

async def test_api_endpoints(port: int) -> bool:
    """Test key API endpoints"""
    endpoints = [
        "/",
        "/status", 
        "/api/v1/lots",
        "/docs"
    ]
    
    print(f"\n🧪 Testing API endpoints on port {port}:")
    
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        results = {}
        
        for endpoint in endpoints:
            url = f"http://localhost:{port}{endpoint}"
            try:
                async with session.get(url) as response:
                    status = response.status
                    results[endpoint] = status
                    
                    if status < 400:
                        print(f"   ✅ {endpoint}: {status}")
                    else:
                        print(f"   ⚠️  {endpoint}: {status}")
                        
            except Exception as e:
                results[endpoint] = f"Error: {str(e)}"
                print(f"   ❌ {endpoint}: {str(e)}")
        
        # Summary
        successful = sum(1 for status in results.values() if isinstance(status, int) and status < 400)
        total = len(endpoints)
        
        print(f"\n📊 Endpoint test results: {successful}/{total} successful")
        return successful > 0

async def main():
    parser = argparse.ArgumentParser(description='Verify Bungalow application port configuration')
    parser.add_argument('--port', '-p', type=int, default=11001, 
                      help='Port to test (default: 11001)')
    parser.add_argument('--timeout', '-t', type=int, default=30,
                      help='Timeout for health check in seconds (default: 30)')
    parser.add_argument('--check-only', action='store_true',
                      help='Only check port availability, do not test running application')
    
    args = parser.parse_args()
    
    print("=" * 70)
    print("🔧 Brookhaven Bungalow Court Analyzer - Port Verification")
    print("=" * 70)
    print(f"Testing port: {args.port}")
    print()
    
    # Test port availability
    port_available = await test_port_availability(args.port)
    
    if args.check_only:
        if port_available:
            print(f"✅ Port {args.port} is available")
            print(f"\nTo start the application on this port:")
            print(f"   ./start_on_custom_port.sh {args.port}")
            print(f"   # or")
            print(f"   python start_bungalow.py --port {args.port}")
            return 0
        else:
            print(f"❌ Port {args.port} is already in use")
            print(f"\nTry a different port in the 11000-12000 range:")
            for alt_port in range(args.port + 1, args.port + 6):
                if await test_port_availability(alt_port):
                    print(f"   Available: {alt_port}")
            return 1
    
    if port_available:
        print(f"⚠️  Port {args.port} is available but no application is running")
        print(f"\nStart the application first:")
        print(f"   ./start_on_custom_port.sh {args.port}")
        return 1
    else:
        print(f"🔍 Port {args.port} is in use - checking if it's our application...")
    
    # Test application health
    health_data = await test_application_health(args.port, args.timeout)
    
    if health_data:
        # Test API endpoints
        api_working = await test_api_endpoints(args.port)
        
        if api_working:
            print(f"\n🎉 SUCCESS: Application is running correctly on port {args.port}!")
            print(f"   Access your application at: http://localhost:{args.port}")
            return 0
        else:
            print(f"\n⚠️  Application is running but some endpoints may have issues")
            return 1
    else:
        print(f"\n❌ Application is not responding correctly on port {args.port}")
        return 1

if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n👋 Verification interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Verification failed: {e}")
        sys.exit(1)