import os
import re

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional


def _parse_csv_list(value: object) -> object:
    if value is None or isinstance(value, list):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        if stripped.startswith("["):
            return value
        return [item.strip() for item in stripped.split(",") if item.strip()]
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False)
    """Application settings and configuration with security improvements"""

    # App configuration
    app_name: str = "Tiny House Lot Finder"
    app_version: str = "1.0.0"
    debug: bool = True

    # Security configuration
    allowed_origins: Optional[List[str]] = None
    allowed_hosts: Optional[List[str]] = None
    secret_key: Optional[str] = None  # For session management if needed

    # Database configuration
    database_url: str = "sqlite+aiosqlite:///./brookhaven_tiny.db"  # Updated for async
    database_pool_size: int = 10
    database_max_overflow: int = 20
    database_pool_timeout: int = 30
    database_pool_recycle: int = 3600

    # Email configuration
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    notify_email: Optional[str] = None

    # ArcGIS configuration
    brookhaven_arcgis_base: str = "https://maps.brookhavenga.gov/arcgis/rest/services"
    brookhaven_zoning_service: str = (
        f"{brookhaven_arcgis_base}/LandUsePlanning/LandUsePlanning/MapServer"
    )
    brookhaven_open_data: str = "https://data-brookhavenga.opendata.arcgis.com"

    # DeKalb County GIS enrichment
    dekalb_arcgis_base: str = "https://dcgis.dekalbcountyga.gov/hosted/rest/services"
    dekalb_parcels_service: str = f"{dekalb_arcgis_base}/Parcels/MapServer/0"
    dekalb_compass_url: str = "https://gis.dekalbcountyga.gov/compass/"
    dekalb_property_maps_url: str = "https://www.dekalbcountyga.gov/property-data-maps"
    dekalb_tax_sale_url: str = "https://dekalbtax.org/property-tax/tax-sales/"
    dekalb_tax_sale_listing_url: str = (
        "https://publicaccess.dekalbtax.org/forms/htmlframe.aspx"
        "?mode=content/search/tax_sale_listing.html"
    )
    dekalb_tax_sale_pdf_url: str = (
        "https://dekalbtax.org/wp-content/uploads/delinquent-property-tax-list.pdf"
    )
    dekalb_surplus_property_url: str = (
        "https://dekalbcountyga.gov/departments/gis/surplus-county-property"
    )
    dekalb_county_owned_service: str = (
        f"{dekalb_arcgis_base}/County_Owned_Property/MapServer/0"
    )
    dekalb_procurement_portal_url: str = (
        "https://procurement.opengov.com/portal/dekalbcountyga"
    )

    # External service timeouts and retries
    http_timeout: int = 30
    http_retries: int = 3
    http_backoff_factor: float = 1.0

    # Circuit breaker configuration
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_timeout: int = 60

    # Scraping configuration
    user_agent: str = (
        "Mozilla/5.0 (compatible; TinyHouseLotFinder/1.0; Educational-Research)"
    )
    request_delay: float = 2.0  # Seconds between requests
    max_retries: int = 3
    scraping_enabled: bool = True

    # Camofox anti-detection browser (REST API at CAMOFOX_URL)
    camofox_enabled: bool = False
    camofox_url: str = "http://localhost:9377"
    camofox_api_key: Optional[str] = None
    camofox_timeout: int = 60
    camofox_wait_ms: int = 8000
    camofox_user_id: Optional[str] = None
    camofox_cookie_file: Optional[str] = None
    camofox_cookie_dir: Optional[str] = None
    # Documented proxy URL; residential proxy is configured on the Camofox server
    scraper_proxy_url: Optional[str] = None
    # Consumer portals (Realtor/Zillow/etc.): slower, one-at-a-time when scraping
    consumer_portal_request_delay: float = 8.0
    consumer_portal_burst_limit: int = 1
    consumer_portal_sequential_scrape: bool = True

    # Rate limiting configuration
    rate_limit_per_minute: int = 60
    rate_limit_per_hour: int = 1000

    # VA loan configuration
    va_max_eligibility: int = 600000  # Example max VA loan amount
    target_house_size_sqft: int = 700  # Target tiny house size
    estimated_build_cost_per_sqft: int = 200  # Estimated construction cost

    # Zoning requirements
    allowed_zoning: List[str] = ["RS-50", "RS-60", "RS-75", "RSA"]
    minimum_lot_size_sqft: int = 6000

    # Scoring weights
    price_weight: float = 0.3
    size_weight: float = 0.2
    zoning_weight: float = 0.3
    location_weight: float = 0.2

    # Job scheduling configuration
    scraping_schedule_hours: int = 24  # Run every 24 hours
    enable_background_jobs: bool = True

    # Logging configuration
    log_level: str = "INFO"
    log_file: str = "tiny_house_finder.log"
    log_max_size: int = 10_000_000  # 10MB
    log_backup_count: int = 5

    # Feature flags
    enable_notifications: bool = True
    enable_weekly_reports: bool = True
    enable_arcgis_queries: bool = True
    enable_web_scraping: bool = True

    # Performance configuration
    async_worker_count: int = 4
    database_query_timeout: int = 30
    background_task_timeout: int = 300  # 5 minutes

    # Monitoring and alerting
    health_check_interval: int = 300  # 5 minutes
    alert_on_failures: bool = True
    max_consecutive_failures: int = 3

    @field_validator(
        "allowed_origins", "allowed_hosts", "allowed_zoning", mode="before"
    )
    @classmethod
    def parse_list_env(cls, value: object) -> object:
        return _parse_csv_list(value)

    def camofox_cookie_file_for(self, platform_key: str) -> Optional[str]:
        """Resolve per-platform cookie file from env or global settings."""
        if not platform_key:
            return self.camofox_cookie_file
        env_key = f"CAMOFOX_COOKIE_FILE_{_platform_env_suffix(platform_key)}"
        per_platform = os.getenv(env_key, "").strip()
        if per_platform:
            return per_platform
        return self.camofox_cookie_file


def _platform_env_suffix(platform_key: str) -> str:
    return re.sub(r"[^A-Z0-9]", "_", platform_key.upper())


# Global settings instance
settings = Settings()
