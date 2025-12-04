"""
Unit tests for ArcGIS client integration

Tests cover:
- Brookhaven zoning data retrieval
- Coordinate-based queries
- Address-based queries  
- Parcel ID queries
- Error handling and retries
- Data parsing and validation
- Network timeout handling
- Mock API responses
"""

import pytest
import asyncio
import json
from unittest.mock import Mock, patch, AsyncMock
import httpx
from app.services.arcgis_client import BrookhavenGISClient, ZoningInfo, gis_client
from tests.fixtures.test_data import (
    arcgis_success_response, arcgis_no_data_response, 
    arcgis_error_response, arcgis_flood_zone_response
)


class TestBrookhavenGISClient:
    """Test suite for BrookhavenGISClient"""
    
    @pytest.fixture
    def gis_client(self):
        """Create a GIS client instance for testing"""
        return BrookhavenGISClient()
    
    @pytest.mark.asyncio
    async def test_successful_coordinate_query(self, gis_client, arcgis_success_response):
        """Test successful zoning query by coordinates"""
        
        with patch('httpx.AsyncClient') as mock_client:
            # Setup mock response
            mock_response = Mock()
            mock_response.json.return_value = arcgis_success_response
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            # Test coordinate query
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            # Verify result
            assert result is not None
            assert isinstance(result, ZoningInfo)
            assert result.zoning_district == "RS-60"
            assert result.lot_area_sqft == 10890
            assert result.parcel_id == "18-123-456-001"
            assert result.overlay_district is None
    
    @pytest.mark.asyncio
    async def test_no_data_response(self, gis_client, arcgis_no_data_response):
        """Test handling when no zoning data is found"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = Mock()
            mock_response.json.return_value = arcgis_no_data_response
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is None
    
    @pytest.mark.asyncio
    async def test_coordinate_transformation(self, gis_client):
        """Test coordinate transformation from WGS84 to Web Mercator"""
        
        with patch('httpx.AsyncClient') as mock_client, \
             patch('pyproj.Transformer') as mock_transformer:
            
            # Setup coordinate transformation mock
            transformer_instance = Mock()
            transformer_instance.transform.return_value = (-9392238.45, 4019242.69)  # Approximate Web Mercator
            mock_transformer.from_crs.return_value = transformer_instance
            
            # Setup HTTP response mock
            mock_response = Mock()
            mock_response.json.return_value = {"features": []}
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            # Verify transformation was called
            mock_transformer.from_crs.assert_called_once_with("EPSG:4326", "EPSG:3857", always_xy=True)
            transformer_instance.transform.assert_called_once_with(-84.3370, 33.8659)
    
    @pytest.mark.asyncio
    async def test_parcel_id_query(self, gis_client, arcgis_success_response):
        """Test querying zoning data by parcel ID"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = Mock()
            mock_response.json.return_value = arcgis_success_response
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.get_zoning_by_parcel_id("18-123-456-001")
            
            assert result is not None
            assert result.parcel_id == "18-123-456-001"
            assert result.zoning_district == "RS-60"
    
    @pytest.mark.asyncio
    async def test_address_geocoding(self, gis_client):
        """Test address geocoding functionality"""
        
        with patch('geopy.geocoders.Nominatim') as mock_nominatim:
            # Setup geocoding mock
            mock_geolocator = Mock()
            mock_location = Mock()
            mock_location.latitude = 33.8659
            mock_location.longitude = -84.3370
            mock_geolocator.geocode.return_value = mock_location
            mock_nominatim.return_value = mock_geolocator
            
            # Test coordinate retrieval
            coords = await gis_client._geocode_address("123 Main St, Brookhaven, GA")
            
            assert coords is not None
            assert coords[0] == 33.8659
            assert coords[1] == -84.3370
            mock_geolocator.geocode.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_address_query_integration(self, gis_client, arcgis_success_response):
        """Test complete address to zoning data flow"""
        
        with patch('httpx.AsyncClient') as mock_client, \
             patch.object(gis_client, '_geocode_address', return_value=(33.8659, -84.3370)):
            
            mock_response = Mock()
            mock_response.json.return_value = arcgis_success_response
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.get_zoning_by_address("123 Main St, Brookhaven, GA")
            
            assert result is not None
            assert result.zoning_district == "RS-60"
    
    @pytest.mark.asyncio
    async def test_overlay_district_handling(self, gis_client, arcgis_flood_zone_response):
        """Test handling of zoning overlay districts"""
        
        with patch('httpx.AsyncClient') as mock_client:
            # Mock main zoning query
            mock_response1 = Mock()
            mock_response1.json.return_value = {
                "features": [{
                    "attributes": {
                        "ZONING": "RS-75",
                        "LOT_AREA": 12000,
                        "PARCEL_ID": "18-123-456-005"
                    }
                }]
            }
            mock_response1.raise_for_status.return_value = None
            
            # Mock overlay query
            mock_response2 = Mock()
            mock_response2.json.return_value = {
                "features": [{
                    "attributes": {
                        "OVERLAY": "FLOOD-100-YEAR"
                    }
                }]
            }
            mock_response2.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=[mock_response1, mock_response2]
            )
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is not None
            assert result.zoning_district == "RS-75"
            assert result.overlay_district == "FLOOD-100-YEAR"
            assert result.lot_area_sqft == 12000
    
    @pytest.mark.asyncio
    async def test_connection_test(self, gis_client):
        """Test ArcGIS service connectivity test"""
        
        with patch('httpx.AsyncClient') as mock_client:
            # Test successful connection
            mock_response = Mock()
            mock_response.json.return_value = {
                "layers": [
                    {"id": 0, "name": "Zoning Districts"},
                    {"id": 1, "name": "Overlay Districts"}
                ]
            }
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.test_connection()
            
            assert result is True
    
    @pytest.mark.asyncio
    async def test_connection_test_failure(self, gis_client):
        """Test ArcGIS service connectivity test failure"""
        
        with patch('httpx.AsyncClient') as mock_client:
            # Test connection failure
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.RequestError("Connection failed")
            )
            
            result = await gis_client.test_connection()
            
            assert result is False


class TestErrorHandling:
    """Test error handling in ArcGIS client"""
    
    @pytest.fixture
    def gis_client(self):
        return BrookhavenGISClient()
    
    @pytest.mark.asyncio
    async def test_http_request_error(self, gis_client):
        """Test handling of HTTP request errors"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.RequestError("Network error")
            )
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is None
    
    @pytest.mark.asyncio
    async def test_http_status_error(self, gis_client):
        """Test handling of HTTP status errors (404, 500, etc.)"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = Mock()
            mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "404 Not Found", request=Mock(), response=Mock()
            )
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is None
    
    @pytest.mark.asyncio
    async def test_json_decode_error(self, gis_client):
        """Test handling of malformed JSON responses"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = Mock()
            mock_response.json.side_effect = json.JSONDecodeError("Malformed JSON", "doc", 0)
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is None
    
    @pytest.mark.asyncio
    async def test_coordinate_transformation_error(self, gis_client):
        """Test handling of coordinate transformation errors"""
        
        with patch('pyproj.Transformer') as mock_transformer:
            mock_transformer.from_crs.side_effect = Exception("Transformation error")
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is None
    
    @pytest.mark.asyncio
    async def test_geocoding_failure(self, gis_client):
        """Test handling when geocoding fails"""
        
        with patch('geopy.geocoders.Nominatim') as mock_nominatim:
            mock_geolocator = Mock()
            mock_geolocator.geocode.return_value = None  # No result found
            mock_nominatim.return_value = mock_geolocator
            
            result = await gis_client.get_zoning_by_address("Invalid Address")
            
            assert result is None
    
    @pytest.mark.asyncio
    async def test_geocoding_exception(self, gis_client):
        """Test handling when geocoding raises an exception"""
        
        with patch('geopy.geocoders.Nominatim') as mock_nominatim:
            mock_geolocator = Mock()
            mock_geolocator.geocode.side_effect = Exception("Geocoding service unavailable")
            mock_nominatim.return_value = mock_geolocator
            
            result = await gis_client.get_zoning_by_address("123 Main St")
            
            assert result is None
    
    @pytest.mark.asyncio
    async def test_timeout_handling(self, gis_client):
        """Test timeout handling for slow ArcGIS responses"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(
                side_effect=httpx.TimeoutException("Request timed out")
            )
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is None
    
    @pytest.mark.asyncio
    async def test_malformed_response_structure(self, gis_client):
        """Test handling of responses with unexpected structure"""
        
        with patch('httpx.AsyncClient') as mock_client:
            # Response missing expected fields
            malformed_response = {
                "results": [  # Wrong key name
                    {
                        "properties": {  # Wrong nested structure
                            "zone": "RS-60"
                        }
                    }
                ]
            }
            
            mock_response = Mock()
            mock_response.json.return_value = malformed_response
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is None


class TestDataValidation:
    """Test data validation and parsing"""
    
    @pytest.fixture
    def gis_client(self):
        return BrookhavenGISClient()
    
    @pytest.mark.asyncio
    async def test_coordinate_validation(self, gis_client):
        """Test validation of input coordinates"""
        
        # Test with invalid latitude
        result = await gis_client.get_zoning_by_coordinates(999.0, -84.3370)
        assert result is None
        
        # Test with invalid longitude
        result = await gis_client.get_zoning_by_coordinates(33.8659, 999.0)
        assert result is None
    
    @pytest.mark.asyncio
    async def test_alternative_field_names(self, gis_client):
        """Test handling of alternative field names in ArcGIS responses"""
        
        with patch('httpx.AsyncClient') as mock_client:
            # Response with alternative field names
            alt_response = {
                "features": [{
                    "attributes": {
                        "ZONE": "RS-60",      # Alternative to "ZONING"
                        "LOTAREA": 10890,     # Alternative to "LOT_AREA"
                        "PARCELID": "18-123", # Alternative to "PARCEL_ID"
                    }
                }]
            }
            
            mock_response = Mock()
            mock_response.json.return_value = alt_response
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is not None
            assert result.zoning_district == "RS-60"
            assert result.lot_area_sqft == 10890
            assert result.parcel_id == "18-123"
    
    @pytest.mark.asyncio
    async def test_missing_optional_fields(self, gis_client):
        """Test handling when optional fields are missing"""
        
        with patch('httpx.AsyncClient') as mock_client:
            # Response with only required fields
            minimal_response = {
                "features": [{
                    "attributes": {
                        "ZONING": "RS-60"
                        # Missing lot_area_sqft, parcel_id, etc.
                    }
                }]
            }
            
            mock_response = Mock()
            mock_response.json.return_value = minimal_response
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            assert result is not None
            assert result.zoning_district == "RS-60"
            assert result.lot_area_sqft is None
            assert result.parcel_id is None
    
    def test_zoning_info_creation(self):
        """Test ZoningInfo dataclass creation and validation"""
        
        # Test with all fields
        full_info = ZoningInfo(
            zoning_district="RS-60",
            overlay_district="HISTORIC",
            lot_area_sqft=10890.0,
            parcel_id="18-123-456-001",
            raw_data={"test": "data"}
        )
        
        assert full_info.zoning_district == "RS-60"
        assert full_info.overlay_district == "HISTORIC"
        assert full_info.lot_area_sqft == 10890.0
        assert full_info.parcel_id == "18-123-456-001"
        assert full_info.raw_data == {"test": "data"}
        
        # Test with minimal fields
        minimal_info = ZoningInfo(zoning_district="RS-60")
        
        assert minimal_info.zoning_district == "RS-60"
        assert minimal_info.overlay_district is None
        assert minimal_info.lot_area_sqft is None
        assert minimal_info.parcel_id is None
        assert minimal_info.raw_data is None


class TestPerformanceAndReliability:
    """Test performance and reliability aspects"""
    
    @pytest.fixture
    def gis_client(self):
        return BrookhavenGISClient()
    
    @pytest.mark.asyncio
    async def test_concurrent_requests(self, gis_client):
        """Test handling of concurrent requests"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = Mock()
            mock_response.json.return_value = {"features": []}
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            # Make concurrent requests
            tasks = [
                gis_client.get_zoning_by_coordinates(33.8659 + i * 0.001, -84.3370 - i * 0.001)
                for i in range(5)
            ]
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # All should complete without exceptions
            for result in results:
                assert not isinstance(result, Exception)
    
    @pytest.mark.asyncio
    async def test_request_parameter_validation(self, gis_client, arcgis_success_response):
        """Test that requests include proper parameters"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = Mock()
            mock_response.json.return_value = arcgis_success_response
            mock_response.raise_for_status.return_value = None
            
            mock_get = AsyncMock(return_value=mock_response)
            mock_client.return_value.__aenter__.return_value.get = mock_get
            
            await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            # Verify request was made with proper parameters
            mock_get.assert_called()
            call_args = mock_get.call_args
            
            # Check that required parameters are present
            assert 'params' in call_args.kwargs
            params = call_args.kwargs['params']
            assert 'geometry' in params
            assert 'geometryType' in params
            assert 'f' in params
            assert params['f'] == 'json'
    
    @pytest.mark.asyncio
    async def test_user_agent_header(self, gis_client):
        """Test that requests include proper User-Agent header"""
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = Mock()
            mock_response.json.return_value = {"features": []}
            mock_response.raise_for_status.return_value = None
            
            mock_get = AsyncMock(return_value=mock_response)
            mock_client.return_value.__aenter__.return_value.get = mock_get
            
            await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
            
            # Verify User-Agent header was set
            call_args = mock_get.call_args
            assert 'headers' in call_args.kwargs
            headers = call_args.kwargs['headers']
            assert 'User-Agent' in headers
            assert 'TinyHouseLotFinder' in headers['User-Agent']


class TestRealWorldScenarios:
    """Test scenarios that might occur in real-world usage"""
    
    @pytest.fixture
    def gis_client(self):
        return BrookhavenGISClient()
    
    @pytest.mark.asyncio
    async def test_brookhaven_boundary_coordinates(self, gis_client):
        """Test coordinates near Brookhaven city boundaries"""
        
        # These would be coordinates near the Brookhaven city limits
        boundary_coords = [
            (33.8900, -84.3200),  # North boundary
            (33.8400, -84.3200),  # South boundary  
            (33.8659, -84.3600),  # West boundary
            (33.8659, -84.3100),  # East boundary
        ]
        
        with patch('httpx.AsyncClient') as mock_client:
            mock_response = Mock()
            mock_response.json.return_value = {"features": []}
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            for lat, lon in boundary_coords:
                result = await gis_client.get_zoning_by_coordinates(lat, lon)
                # Should handle boundary coordinates gracefully
                assert result is None  # No data expected for mock, but no errors
    
    @pytest.mark.asyncio
    async def test_typical_brookhaven_addresses(self, gis_client):
        """Test typical Brookhaven addresses"""
        
        typical_addresses = [
            "1234 Peachtree Road, Brookhaven, GA",
            "5678 North Druid Hills Road, Brookhaven, GA",  
            "999 Ashford Dunwoody Road, Brookhaven, GA",
            "123 Main Street, Brookhaven, GA 30319"
        ]
        
        with patch.object(gis_client, '_geocode_address', return_value=(33.8659, -84.3370)), \
             patch('httpx.AsyncClient') as mock_client:
            
            mock_response = Mock()
            mock_response.json.return_value = {"features": []}
            mock_response.raise_for_status.return_value = None
            
            mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
            
            for address in typical_addresses:
                result = await gis_client.get_zoning_by_address(address)
                # Should handle all addresses without errors
                assert result is None  # No data in mock, but no exceptions
    
    @pytest.mark.asyncio
    async def test_partial_response_data(self, gis_client):
        """Test responses with partially missing data (real-world scenario)"""
        
        partial_responses = [
            # Missing lot area
            {"features": [{"attributes": {"ZONING": "RS-60", "PARCEL_ID": "123"}}]},
            
            # Missing parcel ID
            {"features": [{"attributes": {"ZONING": "RS-60", "LOT_AREA": 8000}}]},
            
            # Only zoning district
            {"features": [{"attributes": {"ZONING": "RS-60"}}]},
        ]
        
        with patch('httpx.AsyncClient') as mock_client:
            for response_data in partial_responses:
                mock_response = Mock()
                mock_response.json.return_value = response_data
                mock_response.raise_for_status.return_value = None
                
                mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
                
                result = await gis_client.get_zoning_by_coordinates(33.8659, -84.3370)
                
                # Should still create ZoningInfo with available data
                assert result is not None
                assert result.zoning_district == "RS-60"