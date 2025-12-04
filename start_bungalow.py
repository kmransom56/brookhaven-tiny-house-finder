#!/usr/bin/env python
"""
Custom startup script for Brookhaven Bungalow Court Lot & Lender Analyzer
Allows easy port configuration without modifying main.py
"""
import argparse
import os
import sys
import uvicorn

def main():
    parser = argparse.ArgumentParser(
        description='Brookhaven Bungalow Court Lot & Lender Analyzer',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python start_bungalow.py                    # Start on default port 11001
  python start_bungalow.py --port 11002       # Start on port 11002
  python start_bungalow.py --port 11003 --debug  # Start with debug mode
  python start_bungalow.py --host 127.0.0.1 --port 11004  # Local only

Recommended ports: 11001, 11002, 11003, 11004, 11005 (range 11000-12000)
        """
    )
    
    parser.add_argument(
        '--port', '-p',
        type=int,
        default=11001,
        help='Port to run the application on (default: 11001, range: 11000-12000 recommended)'
    )
    
    parser.add_argument(
        '--host', '-H',
        default='0.0.0.0',
        help='Host to bind to (default: 0.0.0.0 for all interfaces)'
    )
    
    parser.add_argument(
        '--debug',
        action='store_true',
        help='Enable debug mode with auto-reload'
    )
    
    parser.add_argument(
        '--workers',
        type=int,
        default=1,
        help='Number of worker processes (default: 1)'
    )
    
    args = parser.parse_args()
    
    # Validate port range
    if not (1024 <= args.port <= 65535):
        print("❌ Error: Port must be between 1024 and 65535")
        sys.exit(1)
    
    # Recommend port range
    if not (11000 <= args.port <= 12000):
        print(f"⚠️  Warning: Port {args.port} is outside recommended range 11000-12000")
        print("   Consider using a port in the 11000-12000 range to avoid conflicts")
    
    # Check if main.py exists
    if not os.path.exists('main.py'):
        print("❌ Error: main.py not found. Please run this script from the tiny_house_lot_finder directory")
        sys.exit(1)
    
    print("=" * 70)
    print("🏘️  Brookhaven Bungalow Court Lot & Lender Analyzer")
    print("=" * 70)
    print(f"🚀 Starting application...")
    print(f"   Host: {args.host}")
    print(f"   Port: {args.port}")
    print(f"   Debug mode: {'Enabled' if args.debug else 'Disabled'}")
    print(f"   Workers: {args.workers}")
    print()
    print(f"🌐 Access URLs:")
    print(f"   Application: http://localhost:{args.port}")
    print(f"   API Docs: http://localhost:{args.port}/docs")
    print(f"   Status: http://localhost:{args.port}/status")
    print()
    print("Press Ctrl+C to stop the application")
    print("=" * 70)
    print()
    
    # Set environment variables for the application
    os.environ['APP_PORT'] = str(args.port)
    os.environ['APP_HOST'] = args.host
    
    try:
        uvicorn.run(
            "main:app",
            host=args.host,
            port=args.port,
            reload=args.debug,
            workers=args.workers if not args.debug else 1,  # Can't use workers with reload
            log_level="info",
            access_log=True
        )
    except KeyboardInterrupt:
        print("\n👋 Application stopped by user")
    except Exception as e:
        print(f"\n❌ Error starting application: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()