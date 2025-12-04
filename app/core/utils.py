"""
Utility functions and helpers
"""
import re
import logging
from typing import Optional, Tuple, Dict, Any
import asyncio
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError

logger = logging.getLogger(__name__)


class GeocodeHelper:
    """Helper class for address geocoding"""
    
    def __init__(self, user_agent: str = "TinyHouseLotFinder/1.0"):
        self.geolocator = Nominatim(user_agent=user_agent)
    
    async def geocode_address(self, address: str, city: str = "Brookhaven", state: str = "GA") -> Optional[Tuple[float, float]]:
        """
        Geocode an address to latitude/longitude
        
        Args:
            address: Street address
            city: City name (default: Brookhaven)
            state: State abbreviation (default: GA)
            
        Returns:
            Tuple of (latitude, longitude) or None if not found
        """
        try:
            full_address = f"{address}, {city}, {state}, USA"
            
            # Run in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            location = await loop.run_in_executor(
                None, 
                self.geolocator.geocode, 
                full_address
            )
            
            if location:
                return location.latitude, location.longitude
                
        except (GeocoderTimedOut, GeocoderServiceError) as e:
            logger.warning(f"Geocoding failed for {address}: {e}")
        except Exception as e:
            logger.error(f"Unexpected geocoding error for {address}: {e}")
        
        return None


class TextProcessing:
    """Text processing utilities for listings"""
    
    @staticmethod
    def extract_price(text: str) -> Optional[int]:
        """Extract price from text string"""
        if not text:
            return None
            
        # Remove common formatting and find numbers
        price_patterns = [
            r'\$[\d,]+',  # $123,456
            r'[\d,]+',    # 123,456
        ]
        
        for pattern in price_patterns:
            matches = re.findall(pattern, text)
            if matches:
                # Take the largest number (likely the price)
                prices = []
                for match in matches:
                    clean_price = re.sub(r'[^\d]', '', match)
                    if clean_price and len(clean_price) >= 4:  # At least $1000
                        prices.append(int(clean_price))
                
                if prices:
                    return max(prices)
        
        return None
    
    @staticmethod
    def extract_acreage(text: str) -> Optional[float]:
        """Extract acreage from text string"""
        if not text:
            return None
        
        # Common acreage patterns
        patterns = [
            r'(\d+\.?\d*)\s*(?:acres?|ac\.?)',
            r'(\d+\.?\d*)\s*(?:acre)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    return float(match.group(1))
                except ValueError:
                    continue
        
        return None
    
    @staticmethod
    def extract_square_feet(text: str) -> Optional[int]:
        """Extract square footage from text"""
        if not text:
            return None
        
        patterns = [
            r'(\d+,?\d*)\s*(?:sq\.?\s*ft\.?|square\s*feet?|sqft)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    sqft_str = match.group(1).replace(',', '')
                    return int(sqft_str)
                except ValueError:
                    continue
        
        return None
    
    @staticmethod
    def extract_mls_id(text: str) -> Optional[str]:
        """Extract MLS ID from text"""
        if not text:
            return None
        
        patterns = [
            r'MLS[#\s]*([A-Z0-9]+)',
            r'MLS[\s]*([A-Z0-9]+)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1)
        
        return None
    
    @staticmethod
    def normalize_address(address: str) -> str:
        """Normalize address for comparison"""
        if not address:
            return ""
        
        # Convert to lowercase and remove extra whitespace
        normalized = re.sub(r'\s+', ' ', address.strip().lower())
        
        # Standardize common abbreviations
        replacements = {
            ' street': ' st',
            ' drive': ' dr',
            ' avenue': ' ave',
            ' boulevard': ' blvd',
            ' road': ' rd',
            ' lane': ' ln',
            ' court': ' ct',
            ' circle': ' cir',
            ' place': ' pl',
        }
        
        for full, abbrev in replacements.items():
            normalized = normalized.replace(full, abbrev)
        
        return normalized


class DataValidator:
    """Data validation utilities"""
    
    @staticmethod
    def is_valid_price(price: Optional[int]) -> bool:
        """Validate price is reasonable for land"""
        if price is None:
            return False
        return 1000 <= price <= 10000000  # $1K to $10M
    
    @staticmethod
    def is_valid_acreage(acres: Optional[float]) -> bool:
        """Validate acreage is reasonable"""
        if acres is None:
            return False
        return 0.01 <= acres <= 100  # 0.01 to 100 acres
    
    @staticmethod
    def is_valid_coordinates(lat: Optional[float], lon: Optional[float]) -> bool:
        """Validate coordinates are in Georgia area"""
        if lat is None or lon is None:
            return False
        
        # Georgia bounds (approximate)
        return 30.0 <= lat <= 35.0 and -85.0 <= lon <= -80.0
    
    @staticmethod
    def is_brookhaven_area(lat: float, lon: float) -> bool:
        """Check if coordinates are in Brookhaven area"""
        # Brookhaven, GA approximate bounds
        brookhaven_bounds = {
            'north': 33.9,
            'south': 33.82,
            'east': -84.25,
            'west': -84.4
        }
        
        return (brookhaven_bounds['south'] <= lat <= brookhaven_bounds['north'] and
                brookhaven_bounds['west'] <= lon <= brookhaven_bounds['east'])


class FormatHelper:
    """Formatting utilities for display"""
    
    @staticmethod
    def format_price(price: Optional[int]) -> str:
        """Format price for display"""
        if price is None:
            return "Price not available"
        return f"${price:,}"
    
    @staticmethod
    def format_acreage(acres: Optional[float]) -> str:
        """Format acreage for display"""
        if acres is None:
            return "Size not available"
        
        if acres < 1:
            # Convert to square feet for small lots
            sqft = acres * 43560
            return f"{sqft:,.0f} sq ft ({acres:.3f} acres)"
        else:
            return f"{acres:.2f} acres"
    
    @staticmethod
    def format_score(score: float) -> str:
        """Format score for display"""
        return f"{score:.1f}/100"
    
    @staticmethod
    def format_coordinates(lat: Optional[float], lon: Optional[float]) -> str:
        """Format coordinates for display"""
        if lat is None or lon is None:
            return "Coordinates not available"
        return f"{lat:.6f}, {lon:.6f}"


class DistanceCalculator:
    """Calculate distances between points"""
    
    @staticmethod
    def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """
        Calculate distance between two points using Haversine formula
        Returns distance in miles
        """
        import math
        
        # Convert to radians
        lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
        
        # Haversine formula
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        c = 2 * math.asin(math.sqrt(a))
        
        # Earth's radius in miles
        r = 3956
        
        return c * r


# Global utility instances
geocoder = GeocodeHelper()
text_processor = TextProcessing()
validator = DataValidator()
formatter = FormatHelper()
distance_calc = DistanceCalculator()