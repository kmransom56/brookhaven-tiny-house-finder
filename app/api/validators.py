"""
Pydantic models for API request/response validation
FIXES: Missing input validation using Pydantic validators
"""
from pydantic import BaseModel, Field, validator, root_validator
from typing import Optional, List
from datetime import datetime
import re


class AddressScoreRequest(BaseModel):
    """Request model for scoring by address with validation"""
    
    address: str = Field(..., min_length=5, max_length=200, description="Property address")
    price: int = Field(..., ge=0, le=10_000_000, description="Property price in USD")
    acres: float = Field(0.0, ge=0, le=1000, description="Property size in acres")
    source_url: str = Field("manual", max_length=500, description="Source URL")
    
    @validator('address')
    def validate_address(cls, v):
        """Validate address format"""
        if not v or not isinstance(v, str):
            raise ValueError('Address must be a non-empty string')
        
        # Remove excessive whitespace
        v = ' '.join(v.split())
        
        # Basic validation - should contain some alphanumeric and common address chars
        if not re.match(r'^[a-zA-Z0-9\s,.-]+$', v):
            raise ValueError('Address contains invalid characters')
        
        # Should have at least some letters and numbers
        if not re.search(r'[a-zA-Z]', v) or not re.search(r'\d', v):
            raise ValueError('Address must contain both letters and numbers')
        
        return v
    
    @validator('source_url')
    def validate_url(cls, v):
        """Validate source URL"""
        if v and v != "manual":
            # Basic URL validation
            if not re.match(r'^https?://', v):
                raise ValueError('URL must start with http:// or https://')
        return v
    
    @validator('price')
    def validate_price(cls, v):
        """Validate price is reasonable"""
        if v < 1000:
            raise ValueError('Price seems too low (minimum $1,000)')
        if v > 5_000_000:
            raise ValueError('Price exceeds maximum allowed ($5,000,000)')
        return v


class CoordinateScoreRequest(BaseModel):
    """Request model for scoring by coordinates with validation"""
    
    lat: float = Field(..., ge=-90, le=90, description="Latitude")
    lon: float = Field(..., ge=-180, le=180, description="Longitude")
    price: int = Field(..., ge=0, le=10_000_000, description="Property price in USD")
    acres: float = Field(0.0, ge=0, le=1000, description="Property size in acres")
    address: str = Field("Unknown Address", max_length=200, description="Property address if known")
    source_url: str = Field("manual", max_length=500, description="Source URL")
    
    @validator('lat', 'lon')
    def validate_coordinates(cls, v, field):
        """Validate coordinates are reasonable for Georgia"""
        if field.name == 'lat':
            if not (30 <= v <= 36):
                raise ValueError('Latitude should be in Georgia area (30-36)')
        elif field.name == 'lon':
            if not (-85 <= v <= -80):
                raise ValueError('Longitude should be in Georgia area (-85 to -80)')
        return v
    
    @validator('address')
    def validate_address(cls, v):
        """Validate address if provided"""
        if v and v != "Unknown Address":
            v = ' '.join(v.split())
            if not re.match(r'^[a-zA-Z0-9\s,.-]+$', v):
                raise ValueError('Address contains invalid characters')
        return v


class LotQueryParams(BaseModel):
    """Query parameters for lot listing with validation"""
    
    limit: int = Field(50, ge=1, le=200, description="Number of results to return")
    offset: int = Field(0, ge=0, description="Number of results to skip")
    min_score: Optional[float] = Field(None, ge=0, le=100, description="Minimum score filter")
    max_price: Optional[int] = Field(None, gt=0, le=10_000_000, description="Maximum price filter")
    min_acres: Optional[float] = Field(None, ge=0, le=1000, description="Minimum acreage filter")
    max_acres: Optional[float] = Field(None, ge=0, le=1000, description="Maximum acreage filter")
    zoning_districts: Optional[List[str]] = Field(None, description="Filter by zoning districts")
    va_eligible_only: Optional[bool] = Field(None, description="Show only VA loan eligible lots")
    tiny_house_eligible_only: Optional[bool] = Field(None, description="Show only tiny house eligible lots")
    
    @validator('zoning_districts')
    def validate_zoning(cls, v):
        """Validate zoning district names"""
        if v:
            allowed_zones = {'RS-50', 'RS-60', 'RS-75', 'RSA', 'RM', 'OTHER'}
            for zone in v:
                if zone not in allowed_zones:
                    raise ValueError(f'Invalid zoning district: {zone}')
        return v
    
    @root_validator
    def validate_acre_range(cls, values):
        """Validate min/max acre range"""
        min_acres = values.get('min_acres')
        max_acres = values.get('max_acres')
        
        if min_acres is not None and max_acres is not None:
            if min_acres > max_acres:
                raise ValueError('min_acres cannot be greater than max_acres')
        
        return values


class ScrapingJobRequest(BaseModel):
    """Request model for manual scraping job"""
    
    max_pages: int = Field(3, ge=1, le=10, description="Maximum pages to scrape")
    platforms: Optional[List[str]] = Field(None, description="Specific platforms to scrape")
    location_override: Optional[str] = Field(None, max_length=100, description="Override search location")
    
    @validator('platforms')
    def validate_platforms(cls, v):
        """Validate platform names"""
        if v:
            allowed_platforms = {'realtor', 'zillow'}
            for platform in v:
                if platform not in allowed_platforms:
                    raise ValueError(f'Invalid platform: {platform}')
        return v


class TestEmailRequest(BaseModel):
    """Request model for test email"""
    
    email_type: str = Field("weekly_summary", description="Type of email to test")
    recipient_override: Optional[str] = Field(None, max_length=100, description="Override recipient email")
    
    @validator('email_type')
    def validate_email_type(cls, v):
        """Validate email type"""
        allowed_types = {'high_score_alert', 'daily_digest', 'weekly_summary'}
        if v not in allowed_types:
            raise ValueError(f'Invalid email type: {v}')
        return v
    
    @validator('recipient_override')
    def validate_email(cls, v):
        """Validate email format"""
        if v:
            email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
            if not re.match(email_pattern, v):
                raise ValueError('Invalid email format')
        return v


class HealthCheckResponse(BaseModel):
    """Response model for health checks"""
    
    status: str = Field(..., description="Overall system status")
    timestamp: float = Field(..., description="Timestamp of health check")
    correlation_id: str = Field(..., description="Request correlation ID")
    services: dict = Field(..., description="Individual service statuses")
    version: str = Field(..., description="Application version")


class ErrorResponse(BaseModel):
    """Standard error response model"""
    
    error: str = Field(..., description="Error message")
    detail: Optional[str] = Field(None, description="Detailed error information")
    correlation_id: str = Field(..., description="Request correlation ID")
    timestamp: float = Field(..., description="Error timestamp")
    status_code: int = Field(..., description="HTTP status code")


class ValidationErrorResponse(BaseModel):
    """Validation error response model"""
    
    error: str = Field("Validation Error", description="Error type")
    detail: List[dict] = Field(..., description="Validation error details")
    correlation_id: str = Field(..., description="Request correlation ID")
    timestamp: float = Field(..., description="Error timestamp")