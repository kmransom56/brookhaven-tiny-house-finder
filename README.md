# Tiny House Lot Finder

[![CI/CD Pipeline](https://github.com/kmransom56/brookhaven-tiny-house-finder/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/kmransom56/brookhaven-tiny-house-finder/actions)
[![Python Version](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code Coverage](https://codecov.io/gh/kmransom56/brookhaven-tiny-house-finder/branch/main/graph/badge.svg)](https://codecov.io/gh/kmransom56/brookhaven-tiny-house-finder)

A comprehensive Python/FastAPI automation system for finding and scoring tiny house lots in Brookhaven, GA. The system integrates with Brookhaven's ArcGIS services, web scrapes land listings, applies VA loan eligibility rules, and sends email notifications for high-scoring properties.

## 🚀 Quick Start

### Online Demo
Visit the live application: [brookhaven-tiny-house-finder.vercel.app](https://brookhaven-tiny-house-finder.vercel.app)

### Local Development

## Features

- **Automated Land Listing Scraping**: Ethical scraping from Realtor.com and Zillow with rate limiting
- **ArcGIS Integration**: Real-time zoning data from Brookhaven's official GIS services
- **VA Loan Compliance**: Rules engine validates lots against VA loan requirements
- **Tiny House Zoning Rules**: Validates ≤800 sq ft houses with permanent foundations
- **Email Notifications**: Automated alerts for high-scoring lots and daily digests
- **Background Job Scheduling**: Automated daily scraping and weekly reports
- **RESTful API**: Manual scoring endpoints and health monitoring
- **SQLite Database**: Persistent storage with SQLModel/SQLAlchemy

## Architecture

```
tiny_house_lot_finder/
├── app/
│   ├── api/           # FastAPI endpoints
│   ├── core/          # Configuration and database
│   ├── jobs/          # Background job scheduling
│   ├── models/        # SQLModel data models
│   ├── scrapers/      # Web scraping modules
│   └── services/      # Business logic services
├── main.py            # FastAPI application entry point
├── requirements.txt   # Python dependencies
└── .env.example      # Environment configuration template
```

## Quick Start

### 1. Install Dependencies

```bash
cd tiny_house_lot_finder
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your email credentials and preferences
```

### 3. Run the Application

```bash
python main.py
```

The application will start on `http://localhost:8000` with:
- API documentation at `/docs`
- Health check at `/api/v1/health`
- Status endpoint at `/status`

## Configuration

### Email Setup (Gmail)

1. Enable 2-factor authentication on your Gmail account
2. Generate an app-specific password
3. Update `.env` with your credentials:

```env
SMTP_USER="your-email@gmail.com"
SMTP_PASSWORD="your-app-specific-password"
NOTIFY_EMAIL="your-email@gmail.com"
```

### VA Loan Settings

Configure your VA loan parameters in `.env`:

```env
VA_MAX_ELIGIBILITY=600000              # Maximum VA loan amount
TARGET_HOUSE_SIZE_SQFT=700            # Target tiny house size
ESTIMATED_BUILD_COST_PER_SQFT=200     # Construction cost estimate
```

## API Endpoints

### Manual Scoring

```bash
# Score by address
curl -X POST "http://localhost:8000/api/v1/lots/score-address" \
  -H "Content-Type: application/json" \
  -d '{
    "address": "123 Main St, Brookhaven, GA",
    "price": 150000,
    "acres": 0.25
  }'

# Score by coordinates
curl -X POST "http://localhost:8000/api/v1/lots/score-coordinates" \
  -H "Content-Type: application/json" \
  -d '{
    "lat": 33.8659,
    "lon": -84.3370,
    "price": 150000,
    "acres": 0.25
  }'
```

### Data Retrieval

```bash
# Get top-scored lots
curl "http://localhost:8000/api/v1/lots/top-scored?limit=10&min_score=70"

# Get scoring summary
curl "http://localhost:8000/api/v1/report/summary"

# Health check
curl "http://localhost:8000/api/v1/health"
```

### Manual Jobs

```bash
# Trigger scraping job
curl -X POST "http://localhost:8000/api/v1/scraping/run?max_pages=3"

# Test email notifications
curl -X POST "http://localhost:8000/api/v1/notifications/test"
```

## Scoring Criteria

The system evaluates lots based on multiple factors:

### Zoning Requirements (30% weight)
- Must be in allowed zones: RS-50, RS-60, RS-75, or RSA
- Single-family detached homes permitted
- No restrictive overlay districts

### Lot Size Requirements (20% weight)
- Minimum 6,000 sq ft lot area
- Adequate space for setbacks and utilities

### VA Loan Compliance (30% weight)
- Total project cost within VA loan limits
- Permanent foundation required
- Minimum 400 sq ft finished space

### Tiny House Compliance (20% weight)
- Maximum 800 sq ft house size
- Permanent foundation (no wheels)
- Full kitchen, bathroom, and living areas

### Scoring Scale
- **80-100**: Excellent candidates, immediate notification sent
- **60-79**: Good candidates with minor issues
- **40-59**: Marginal candidates needing verification
- **0-39**: Poor candidates with major compliance issues

## Automated Jobs

The system runs several background jobs:

- **Daily Scraping** (8:00 AM): Scrapes new listings and scores them
- **Daily Digest** (6:00 PM): Emails summary of new lots
- **Weekly Summary** (Sunday 9:00 AM): Comprehensive weekly report
- **Database Cleanup** (Sunday 2:00 AM): Removes old inactive lots
- **Health Check** (Every hour): Monitors system health
- **Re-scoring** (Every 3 days): Updates scores for existing lots

## Data Models

### Lot Information
- Address, price, acreage
- Geographic coordinates
- Source platform and URL
- MLS ID and description

### Zoning Data
- Zoning district and overlays
- Lot area and parcel ID
- Setback requirements
- Coverage limits

### Scoring Results
- Overall score and status
- Individual component scores
- VA loan eligibility
- Passed/failed checks
- Cost estimates

## Compliance and Ethics

### Web Scraping
- Respects robots.txt files
- Implements rate limiting (2+ second delays)
- Uses educational/research user agent
- Only scrapes publicly available data
- No personal information collection

**Active listing sources:** DeKalb tax sale and county surplus (government feeds), public land listing sites, and **RentCast** (free API tier — 50 calls/month) for active Brookhaven/DeKalb sale listings when `RENTCAST_API_KEY` is set. Realtor, Zillow, and similar Kasada-protected consumer portals are not used.

#### RentCast (free active listings)

1. Create a free **Developer** account at [app.rentcast.io/app/api](https://app.rentcast.io/app/api) (50 API requests/month).
2. Copy your API key into `.env`:
   ```bash
   RENTCAST_API_KEY=your_key_here
   ```
3. Restart the app. The `rentcast` adapter loads only when the key is present.
4. Each scrape uses **one API call** by default (Brookhaven **Land** only, up to 100 listings per call). Daily scrapes stay well under the free quota.
5. Optional wide search (extra API call): pass `rentcast_wide_search: true` in scrape params for an 8-mile radius around Brookhaven.

Listings link to **DeKalb COMPASS** for parcel lookup instead of consumer portal URLs.

### Data Privacy
- No storage of personal contact information
- Only public property listing data
- Automatic cleanup of old records
- Local SQLite database (no cloud storage)

## Troubleshooting

### ArcGIS Connection Issues
```bash
# Test ArcGIS connectivity
curl "https://maps.brookhavenga.gov/arcgis/rest/services/LandUsePlanning/LandUsePlanning/MapServer?f=json"
```

### Email Not Sending
1. Verify Gmail app password is correct
2. Check that 2FA is enabled on Gmail account
3. Test email configuration:
```bash
curl -X POST "http://localhost:8000/api/v1/notifications/test"
```

### Database Issues
```bash
# Check database file permissions
ls -la brookhaven_tiny.db

# View application logs
tail -f tiny_house_finder.log
```

## Development

### Adding New Scrapers
1. Create new scraper class inheriting from `BaseScraper`
2. Implement `scrape_listings()` method
3. Add to `ListingScrapingService.scrapers`

### Customizing Rules Engine
1. Add new rule methods to `TinyHouseRulesEngine`
2. Include in `_initialize_rules()`
3. Update scoring weights in configuration

### Database Migrations
The system uses SQLModel/SQLAlchemy. For schema changes:
1. Modify models in `app/models/`
2. Delete existing database file for development
3. Restart application to recreate tables

## Production Deployment

### Security Considerations
- Set `DEBUG=false` in production
- Configure trusted hosts in middleware
- Use environment variables for secrets
- Consider database encryption for sensitive data

### Performance Optimization
- Use PostgreSQL instead of SQLite for high volume
- Implement connection pooling
- Add database indexes for frequent queries
- Consider Redis for caching

### Monitoring
- Monitor job scheduler status via `/status` endpoint
- Set up log aggregation
- Configure email alerts for system failures
- Track API response times and error rates

## License

This project is for educational and research purposes. Users are responsible for complying with terms of service of scraped websites and local regulations regarding automated data collection.

## Contributing

1. Fork the repository
2. Create feature branch
3. Add tests for new functionality
4. Ensure code follows existing patterns
5. Submit pull request with description

## Support

For issues and questions:
1. Check the troubleshooting section
2. Review application logs
3. Test individual components via API endpoints
4. Create detailed issue reports with error messages