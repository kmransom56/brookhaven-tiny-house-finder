from pydantic_settings import BaseSettings
from typing import List, Optional
import os


class Settings(BaseSettings):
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
    brookhaven_zoning_service: str = f"{brookhaven_arcgis_base}/LandUsePlanning/LandUsePlanning/MapServer"
    brookhaven_open_data: str = "https://data-brookhavenga.opendata.arcgis.com"
    
    # External service timeouts and retries
    http_timeout: int = 30
    http_retries: int = 3
    http_backoff_factor: float = 1.0
    
    # Circuit breaker configuration
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_timeout: int = 60
    
    # Scraping configuration
    user_agent: str = "Mozilla/5.0 (compatible; TinyHouseLotFinder/1.0; Educational-Research)"
    request_delay: float = 2.0  # Seconds between requests
    max_retries: int = 3
    scraping_enabled: bool = True
    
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
    
    class Config:
        env_file = ".env"
        case_sensitive = False
        
        @classmethod
        def parse_env_var(cls, field_name: str, raw_val: str):
            """Parse environment variables, especially lists"""
            if field_name in ['allowed_origins', 'allowed_hosts', 'allowed_zoning']:
                return [x.strip() for x in raw_val.split(',')] if raw_val else None
            return cls.json_loads(raw_val)


# Global settings instance
settings = Settings()