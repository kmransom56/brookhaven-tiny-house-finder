#!/bin/bash

# Script to prepare Tiny House Lot Finder for GitHub repository
# This script creates a clean git history for the new repository

set -e

echo "🏠 Preparing Brookhaven Tiny House Lot Finder for GitHub..."

# Create backup of current state
echo "📦 Creating backup of current repository..."
cd ..
tar -czf tiny_house_lot_finder_backup_$(date +%Y%m%d_%H%M%S).tar.gz tiny_house_lot_finder/

# Create new directory for clean repository
echo "🧹 Creating clean repository structure..."
rm -rf tiny_house_lot_finder_clean
cp -r tiny_house_lot_finder tiny_house_lot_finder_clean

# Remove .git directory and reinitialize
cd tiny_house_lot_finder_clean
rm -rf .git
git init

# Add all files
git add .

# Create initial commit
git commit -m "🎉 Initial commit: Brookhaven Tiny House Lot Finder

A comprehensive Python/FastAPI automation system for finding and scoring tiny house lots in Brookhaven, GA.

Features:
- Automated land listing scraping (Realtor.com, Zillow)
- ArcGIS integration for zoning data
- VA loan eligibility analysis
- Email notifications for high-scoring lots
- Interactive web dashboard with mapping
- Background job scheduling
- Docker containerization
- Comprehensive testing suite

Repository: https://github.com/kmransom56/brookhaven-tiny-house-finder"

echo "✅ Clean repository prepared!"
echo ""
echo "📋 Next steps:"
echo "1. Go to https://github.com and create new repository: 'brookhaven-tiny-house-finder'"
echo "2. Copy the repository URL"
echo "3. Run these commands:"
echo "   cd ../tiny_house_lot_finder_clean"
echo "   git remote add origin <your-repo-url>"
echo "   git push -u origin main"
echo ""
echo "🎯 Repository description:"
echo "\"Automated system for finding and scoring tiny house lots in Brookhaven, GA with VA loan eligibility and real estate analysis\""
echo ""
echo "🔗 Your backup is saved as: ../tiny_house_lot_finder_backup_*.tar.gz"