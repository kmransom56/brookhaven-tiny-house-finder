"""
ArcGIS REST API client for Brookhaven zoning queries with security fixes
"""

import asyncio
import html
import json
import logging
import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import httpx
import pyproj
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class ZoningInfo:
    """Structured zoning information from ArcGIS"""

    zoning_district: str
    overlay_district: Optional[str] = None
    lot_area_sqft: Optional[float] = None
    parcel_id: Optional[str] = None
    raw_data: Dict = None


class CircuitBreaker:
    """Simple circuit breaker for external service calls"""

    def __init__(self, failure_threshold: int = 5, timeout: int = 60):
        self.failure_threshold = failure_threshold
        self.timeout = timeout
        self.failure_count = 0
        self.last_failure_time = 0
        self.state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN

    def can_proceed(self) -> bool:
        """Check if we can make a request"""
        import time

        if self.state == "CLOSED":
            return True
        elif self.state == "OPEN":
            if time.time() - self.last_failure_time >= self.timeout:
                self.state = "HALF_OPEN"
                return True
            return False
        elif self.state == "HALF_OPEN":
            return True
        return False

    def record_success(self):
        """Record successful request"""
        self.failure_count = 0
        self.state = "CLOSED"

    def record_failure(self):
        """Record failed request"""
        import time

        self.failure_count += 1
        self.last_failure_time = time.time()

        if self.failure_count >= self.failure_threshold:
            self.state = "OPEN"


class BrookhavenGISClient:
    """Client for querying Brookhaven's ArcGIS services.

    Includes security and performance improvements.
    """

    def __init__(self):
        self.base_url = settings.brookhaven_arcgis_base
        self.zoning_service = settings.brookhaven_zoning_service
        self.open_data_url = settings.brookhaven_open_data
        self.timeout = 15

        # Common endpoints - these may need adjustment based on actual service structure
        self.zoning_layer_id = 3  # Zoning layer
        self.overlay_layer_id = 2  # Zoning overlay districts layer

        # HTTP client with common headers
        self.headers = {
            "User-Agent": settings.user_agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }

        # Circuit breaker for resilience
        self.circuit_breaker = CircuitBreaker(failure_threshold=5, timeout=60)

    async def get_zoning_by_coordinates(
        self, lat: float, lon: float
    ) -> Optional[ZoningInfo]:
        """
        Query zoning information by latitude/longitude coordinates with retry logic

        Args:
            lat: Latitude in WGS84 (EPSG:4326)
            lon: Longitude in WGS84 (EPSG:4326)

        Returns:
            ZoningInfo object or None if the lookup fails or no data is found
        """
        try:
            return await self._get_zoning_by_coordinates_impl(lat, lon)
        except Exception as e:
            logger.error(f"Zoning lookup by coordinates failed after retries: {e}")
            return None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
        reraise=True,
    )
    async def _get_zoning_by_coordinates_impl(
        self, lat: float, lon: float
    ) -> Optional[ZoningInfo]:
        """Retrying implementation backing get_zoning_by_coordinates."""
        # Input validation and sanitization
        if not self._validate_coordinates(lat, lon):
            logger.error(f"Invalid coordinates provided: lat={lat}, lon={lon}")
            return None

        if not self.circuit_breaker.can_proceed():
            logger.warning("Circuit breaker is OPEN, skipping ArcGIS request")
            return None

        try:
            # Get base zoning district
            zoning_data = await self._query_by_point(self.zoning_layer_id, lat, lon)

            if not zoning_data:
                logger.warning(f"No zoning data found for coordinates {lat}, {lon}")
                self.circuit_breaker.record_success()  # Not finding data is not a failure
                return None

            # Get overlay district (if any)
            overlay_data = await self._query_by_point(self.overlay_layer_id, lat, lon)

            # Sanitize the response data before processing
            sanitized_zoning = self._sanitize_arcgis_response(zoning_data)
            sanitized_overlay = (
                self._sanitize_arcgis_response(overlay_data) if overlay_data else None
            )

            # Combine the data
            zoning_info = ZoningInfo(
                zoning_district=sanitized_zoning.get("ZONECLASS")
                or sanitized_zoning.get("ZONING")
                or sanitized_zoning.get("ZONE", "UNKNOWN"),
                overlay_district=(
                    (
                        sanitized_overlay.get("SUBAREA")
                        or sanitized_overlay.get("OVERLAY")
                    )
                    if sanitized_overlay
                    else None
                ),
                lot_area_sqft=self._safe_float_convert(
                    sanitized_zoning.get("Shape.STArea()")
                    or sanitized_zoning.get("LOT_AREA")
                    or sanitized_zoning.get("LOTAREA")
                ),
                parcel_id=sanitized_zoning.get("PARCELID")
                or sanitized_zoning.get("PARCEL_ID"),
                raw_data={"zoning": sanitized_zoning, "overlay": sanitized_overlay},
            )

            self.circuit_breaker.record_success()
            return zoning_info

        except Exception as e:
            logger.error(f"Error querying zoning by coordinates: {e}")
            self.circuit_breaker.record_failure()
            raise

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    )
    async def get_zoning_by_parcel_id(self, parcel_id: str) -> Optional[ZoningInfo]:
        """
        Query zoning information by parcel ID with proper parameterization

        Args:
            parcel_id: Parcel identification number

        Returns:
            ZoningInfo object or None if not found
        """
        # Input validation and sanitization
        sanitized_parcel_id = self._sanitize_parcel_id(parcel_id)
        if not sanitized_parcel_id:
            logger.error(f"Invalid parcel ID provided: {parcel_id}")
            return None

        if not self.circuit_breaker.can_proceed():
            logger.warning("Circuit breaker is OPEN, skipping ArcGIS request")
            return None

        try:
            # Use parameterized query to prevent SQL injection
            zoning_data = await self._query_by_attribute_safe(
                self.zoning_layer_id, "PARCEL_ID", sanitized_parcel_id
            )

            if not zoning_data:
                # Try alternative field name
                zoning_data = await self._query_by_attribute_safe(
                    self.zoning_layer_id, "PARCELID", sanitized_parcel_id
                )

            if not zoning_data:
                logger.warning(
                    f"No zoning data found for parcel ID {sanitized_parcel_id}"
                )
                self.circuit_breaker.record_success()
                return None

            # Sanitize response data
            sanitized_data = self._sanitize_arcgis_response(zoning_data)

            zoning_info = ZoningInfo(
                zoning_district=sanitized_data.get("ZONECLASS")
                or sanitized_data.get("ZONING")
                or sanitized_data.get("ZONE", "UNKNOWN"),
                lot_area_sqft=self._safe_float_convert(
                    sanitized_data.get("Shape.STArea()")
                    or sanitized_data.get("LOT_AREA")
                    or sanitized_data.get("LOTAREA")
                ),
                parcel_id=sanitized_data.get("PARCELID") or sanitized_parcel_id,
                raw_data={"zoning": sanitized_data},
            )

            self.circuit_breaker.record_success()
            return zoning_info

        except Exception as e:
            logger.error(f"Error querying zoning by parcel ID: {e}")
            self.circuit_breaker.record_failure()
            raise

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    )
    async def get_zoning_by_address(self, address: str) -> Optional[ZoningInfo]:
        """
        Query zoning information by address (requires geocoding first)

        Args:
            address: Street address

        Returns:
            ZoningInfo object or None if not found
        """
        # Input validation and sanitization
        sanitized_address = self._sanitize_address_input(address)
        if not sanitized_address:
            logger.error(f"Invalid address provided: {address}")
            return None

        if not self.circuit_breaker.can_proceed():
            logger.warning("Circuit breaker is OPEN, skipping ArcGIS request")
            return None

        try:
            # First geocode the address
            coords = await self._geocode_address(sanitized_address)
            if not coords:
                logger.warning(f"Could not geocode address: {sanitized_address}")
                return None

            lat, lon = coords
            return await self._get_zoning_by_coordinates_impl(lat, lon)

        except Exception as e:
            logger.error(f"Error querying zoning by address: {e}")
            self.circuit_breaker.record_failure()
            raise

    async def _query_by_point(
        self, layer_id: int, lat: float, lon: float
    ) -> Optional[Dict]:
        """
        Internal method to query ArcGIS by point geometry with proper error handling
        """
        # Convert WGS84 to Web Mercator (most ArcGIS services use 3857)
        try:
            transformer = pyproj.Transformer.from_crs(
                "EPSG:4326", "EPSG:3857", always_xy=True
            )
            x, y = transformer.transform(lon, lat)
        except Exception as e:
            logger.error(f"Error transforming coordinates: {e}")
            raise

        geometry = {"x": x, "y": y, "spatialReference": {"wkid": 3857}}

        params = {
            "geometry": json.dumps(geometry),
            "geometryType": "esriGeometryPoint",
            "inSR": "3857",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*",
            "returnGeometry": "false",
            "f": "json",
        }

        url = f"{self.zoning_service}/{layer_id}/query"

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.get(url, params=params, headers=self.headers)
                response.raise_for_status()

                data = response.json()

                # Validate response structure
                if not isinstance(data, dict):
                    logger.error("Invalid response format from ArcGIS")
                    return None

                features = data.get("features", [])

                if features and len(features) > 0:
                    return features[0].get("attributes", {})

            except httpx.RequestError as e:
                logger.error(f"HTTP request error: {e}")
                raise
            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP status error: {e.response.status_code}")
                raise
            except json.JSONDecodeError as e:
                logger.error(f"JSON decode error: {e}")
                raise

        return None

    async def _query_by_attribute_safe(
        self, layer_id: int, field: str, value: str
    ) -> Optional[Dict]:
        """
        Internal method to query ArcGIS by attribute value using safe parameterization
        FIXES: SQL Injection vulnerability by using proper escaping
        """
        # Validate and sanitize field name (whitelist approach)
        allowed_fields = {
            "PARCEL_ID",
            "PARCELID",
            "OBJECTID",
            "ZONING",
            "ZONE",
            "ZONECLASS",
            "ZONEDESC",
            "ZONECASE",
            "SUBAREA",
            "LOT_AREA",
            "LOTAREA",
            "OVERLAY",
        }

        if field not in allowed_fields:
            logger.error(f"Field name not in whitelist: {field}")
            return None

        # Properly escape the value to prevent SQL injection
        escaped_value = value.replace("'", "''")  # SQL standard escaping

        # Additional validation: only allow alphanumeric and basic punctuation
        if not re.match(r"^[a-zA-Z0-9\-_\s\.]+$", escaped_value):
            logger.error(f"Value contains invalid characters: {value}")
            return None

        params = {
            "where": f"{field} = '{escaped_value}'",  # Still using string, but properly escaped
            "outFields": "*",
            "returnGeometry": "false",
            "f": "json",
        }

        url = f"{self.zoning_service}/{layer_id}/query"

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.get(url, params=params, headers=self.headers)
                response.raise_for_status()

                data = response.json()

                # Validate response structure
                if not isinstance(data, dict):
                    logger.error("Invalid response format from ArcGIS")
                    return None

                features = data.get("features", [])

                if features and len(features) > 0:
                    return features[0].get("attributes", {})

            except Exception as e:
                logger.error(f"Error querying by attribute: {e}")
                raise

        return None

    async def _geocode_address(self, address: str) -> Optional[Tuple[float, float]]:
        """
        Simple geocoding using a public service with proper error handling
        """
        try:
            # For now, use a simple approach - in production use Google Maps API, etc.
            from geopy.exc import GeocoderServiceError, GeocoderTimedOut
            from geopy.geocoders import Nominatim

            geolocator = Nominatim(user_agent=settings.user_agent, timeout=10)

            # Retry geocoding with exponential backoff
            for attempt in range(3):
                try:
                    location = geolocator.geocode(f"{address}, Brookhaven, GA, USA")

                    if location:
                        # Validate coordinates
                        if self._validate_coordinates(
                            location.latitude, location.longitude
                        ):
                            return location.latitude, location.longitude
                        else:
                            logger.warning(
                                f"Geocoded coordinates are invalid: "
                                f"{location.latitude}, {location.longitude}"
                            )
                    break

                except GeocoderTimedOut:
                    if attempt < 2:  # Don't sleep on last attempt
                        await asyncio.sleep(2**attempt)
                    continue
                except GeocoderServiceError as e:
                    logger.error(f"Geocoder service error: {e}")
                    break

        except Exception as e:
            logger.error(f"Geocoding error: {e}")

        return None

    def _validate_coordinates(self, lat: float, lon: float) -> bool:
        """Validate latitude and longitude coordinates"""
        try:
            # Basic range validation
            if not (-90 <= lat <= 90):
                return False
            if not (-180 <= lon <= 180):
                return False

            # Brookhaven, GA is roughly around 33.8651° N, 84.3365° W
            # Allow some reasonable bounds around Atlanta area
            if not (33.0 <= lat <= 35.0):
                logger.warning(
                    f"Latitude {lat} is outside expected range for Brookhaven, GA"
                )
            if not (-85.0 <= lon <= -83.0):
                logger.warning(
                    f"Longitude {lon} is outside expected range for Brookhaven, GA"
                )

            return True
        except (TypeError, ValueError):
            return False

    def _sanitize_parcel_id(self, parcel_id: str) -> Optional[str]:
        """Sanitize parcel ID input"""
        if not parcel_id or not isinstance(parcel_id, str):
            return None

        # Remove any HTML tags
        sanitized = html.escape(parcel_id.strip())

        # Only allow alphanumeric characters, hyphens, and underscores
        if not re.match(r"^[a-zA-Z0-9\-_]+$", sanitized):
            return None

        # Limit length
        if len(sanitized) > 50:
            return None

        return sanitized

    def _sanitize_address_input(self, address: str) -> Optional[str]:
        """Sanitize address input"""
        if not address or not isinstance(address, str):
            return None

        # Remove any HTML tags and limit length
        sanitized = html.escape(address.strip())

        if len(sanitized) > 200:
            return None

        # Basic validation - should contain some alphanumeric characters
        if not re.search(r"[a-zA-Z0-9]", sanitized):
            return None

        return sanitized

    def _sanitize_arcgis_response(self, data: Dict) -> Dict:
        """
        Sanitize ArcGIS response data before storing in database
        FIXES: ArcGIS response data sanitization vulnerability
        """
        if not data or not isinstance(data, dict):
            return {}

        sanitized = {}

        # Whitelist of allowed fields and their expected types
        allowed_fields = {
            "ZONING": str,
            "ZONE": str,
            "ZONECLASS": str,
            "ZONEDESC": str,
            "ZONECASE": str,
            "SUBAREA": str,
            "OVERLAY": str,
            "PARCEL_ID": str,
            "PARCELID": str,
            "LOT_AREA": (int, float),
            "LOTAREA": (int, float),
            "Shape.STArea()": (int, float),
            "OBJECTID": int,
            "OBJECTID_1": int,
            "MINIMUM_LOT_SIZE": (int, float),
            "MAXIMUM_COVERAGE": (int, float),
            "SETBACK_FRONT": (int, float),
            "SETBACK_REAR": (int, float),
            "SETBACK_SIDE": (int, float),
            "HEIGHT_LIMIT": (int, float),
        }

        for field, expected_type in allowed_fields.items():
            if field in data:
                value = data[field]

                # Type validation and sanitization
                if isinstance(expected_type, tuple):
                    # Multiple allowed types
                    if any(isinstance(value, t) for t in expected_type):
                        sanitized[field] = self._sanitize_value(value, expected_type)
                else:
                    # Single allowed type
                    if isinstance(value, expected_type):
                        sanitized[field] = self._sanitize_value(value, expected_type)

        return sanitized

    def _sanitize_value(self, value, expected_type):
        """Sanitize individual values based on their expected type"""
        if isinstance(value, str):
            # HTML escape and length limit
            sanitized = html.escape(str(value).strip())
            return sanitized[:100]  # Limit string length
        elif isinstance(value, (int, float)):
            # Validate numeric ranges
            if isinstance(value, float):
                return min(max(float(value), -999999.99), 999999.99)
            else:
                return min(max(int(value), -999999), 999999)

        return value

    def _safe_float_convert(self, value) -> Optional[float]:
        """Safely convert value to float"""
        if value is None:
            return None

        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10),
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
    )
    async def test_connection(self) -> bool:
        """Test if the ArcGIS service is accessible with retry logic"""
        try:
            url = f"{self.zoning_service}?f=json"

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, headers=self.headers)
                response.raise_for_status()
                data = response.json()

                if isinstance(data, dict) and "layers" in data:
                    logger.info("Successfully connected to Brookhaven ArcGIS service")
                    self.circuit_breaker.record_success()
                    return True

        except Exception as e:
            logger.error(f"Failed to connect to ArcGIS service: {e}")
            self.circuit_breaker.record_failure()

        return False


# Global client instance
gis_client = BrookhavenGISClient()
