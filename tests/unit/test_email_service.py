"""
Unit tests for email notification system

Tests cover:
- High-scoring lot alerts
- Daily digest emails
- Weekly summary emails
- Email template generation
- SMTP connection handling
- Error scenarios and retries
- Email content validation
"""

import pytest
import asyncio
from unittest.mock import Mock, patch, AsyncMock, MagicMock
from datetime import datetime, timedelta
from app.services.email_service import EmailNotificationService, NotificationPreferences, notification_service
from app.models import Lot, LotScore, LotWithScore, ScoreStatus, ZoningData
from tests.fixtures.test_data import (
    perfect_score, failing_score, email_notification_data,
    valid_tiny_house_lot, rs60_zoning_data
)


class TestEmailNotificationService:
    """Test suite for EmailNotificationService"""
    
    @pytest.fixture
    def email_service(self):
        """Create email service instance for testing"""
        return EmailNotificationService()
    
    @pytest.fixture
    def sample_lot_with_score(self, valid_tiny_house_lot, perfect_score, rs60_zoning_data):
        """Create a sample lot with score for testing"""
        lot_with_score = LotWithScore(
            **valid_tiny_house_lot.dict(),
            latest_score=perfect_score,
            zoning_data=[rs60_zoning_data]
        )
        return lot_with_score
    
    @pytest.mark.asyncio
    async def test_high_score_alert_success(self, email_service, sample_lot_with_score):
        """Test successful sending of high-score alert"""
        
        with patch.object(email_service, '_can_send_email', return_value=True), \
             patch.object(email_service, '_send_email', return_value=True) as mock_send:
            
            result = await email_service.send_high_score_alert(sample_lot_with_score)
            
            assert result is True
            mock_send.assert_called_once()
            
            # Verify email content contains expected information
            call_args = mock_send.call_args
            subject, text_content, html_content = call_args[0]
            
            assert "High-Scoring Lot Found" in subject
            assert sample_lot_with_score.address in subject
            assert sample_lot_with_score.address in text_content
            assert str(sample_lot_with_score.price) in text_content
    
    @pytest.mark.asyncio
    async def test_high_score_alert_email_not_configured(self, email_service, sample_lot_with_score):
        """Test high-score alert when email is not configured"""
        
        with patch.object(email_service, '_can_send_email', return_value=False):
            
            result = await email_service.send_high_score_alert(sample_lot_with_score)
            
            assert result is False
    
    @pytest.mark.asyncio
    async def test_high_score_alert_email_failure(self, email_service, sample_lot_with_score):
        """Test high-score alert when email sending fails"""
        
        with patch.object(email_service, '_can_send_email', return_value=True), \
             patch.object(email_service, '_send_email', return_value=False):
            
            result = await email_service.send_high_score_alert(sample_lot_with_score)
            
            assert result is False
    
    @pytest.mark.asyncio
    async def test_daily_digest_success(self, email_service):
        """Test successful sending of daily digest"""
        
        # Create multiple lots with scores
        lots_with_scores = []
        for i in range(3):
            lot_data = {
                "id": i + 1,
                "address": f"12{i} Test St, Brookhaven, GA",
                "price": 150000 + (i * 10000),
                "acres": 0.2 + (i * 0.05),
                "lat": 33.8659,
                "lon": -84.3370,
                "source_url": f"https://test.com/{i}",
                "source_platform": "test",
                "created_at": datetime.now(),
                "updated_at": datetime.now(),
                "last_seen": datetime.now()
            }
            
            score_data = {
                "id": i + 1,
                "lot_id": i + 1,
                "total_score": 85.0 - (i * 10),
                "status": ScoreStatus.PASSED,
                "zoning_score": 90.0,
                "price_score": 80.0 - (i * 5),
                "size_score": 85.0,
                "location_score": 90.0,
                "va_loan_eligible": True,
                "tiny_house_eligible": True,
                "passed_checks": ["Zoning compliant", "Size adequate"],
                "failed_checks": [],
                "warnings": [],
                "estimated_total_cost": 290000 + (i * 10000),
                "estimated_build_cost": 140000,
                "created_at": datetime.now()
            }
            
            lot = LotWithScore(**lot_data, latest_score=LotScore(**score_data), zoning_data=[])
            lots_with_scores.append(lot)
        
        with patch.object(email_service, '_can_send_email', return_value=True), \
             patch.object(email_service, '_send_email', return_value=True) as mock_send:
            
            result = await email_service.send_daily_digest(lots_with_scores)
            
            assert result is True
            mock_send.assert_called_once()
            
            # Verify email content
            call_args = mock_send.call_args
            subject, text_content, html_content = call_args[0]
            
            assert "Daily Lot Digest" in subject
            assert "3 lots" in subject
            assert str(len(lots_with_scores)) in text_content
    
    @pytest.mark.asyncio
    async def test_daily_digest_empty_list(self, email_service):
        """Test daily digest with empty lot list"""
        
        result = await email_service.send_daily_digest([])
        
        assert result is False
    
    @pytest.mark.asyncio
    async def test_weekly_summary_success(self, email_service):
        """Test successful sending of weekly summary"""
        
        summary_data = {
            "week_range": "January 8-14, 2024",
            "total_lots": 25,
            "high_score_count": 5,
            "avg_score": 72.3,
            "va_eligible_count": 18,
            "top_lots": []
        }
        
        with patch.object(email_service, '_can_send_email', return_value=True), \
             patch.object(email_service, '_send_email', return_value=True) as mock_send:
            
            result = await email_service.send_weekly_summary(summary_data)
            
            assert result is True
            mock_send.assert_called_once()
            
            # Verify email content
            call_args = mock_send.call_args
            subject, text_content, html_content = call_args[0]
            
            assert "Weekly Lot Summary" in subject
            assert "January 8-14, 2024" in subject
            assert "25" in text_content  # Total lots
    
    @pytest.mark.asyncio
    async def test_send_email_smtp_success(self, email_service):
        """Test successful SMTP email sending"""
        
        with patch('aiosmtplib.send', new_callable=AsyncMock) as mock_send:
            mock_send.return_value = None  # Successful send
            
            result = await email_service._send_email(
                "Test Subject",
                "Test text content",
                "<html><body>Test HTML content</body></html>"
            )
            
            assert result is True
            mock_send.assert_called_once()
            
            # Verify message structure
            message = mock_send.call_args[0][0]
            assert message["Subject"] == "Test Subject"
            assert message["From"] == email_service.from_email
            assert message["To"] == email_service.to_email
    
    @pytest.mark.asyncio
    async def test_send_email_smtp_failure(self, email_service):
        """Test SMTP email sending failure"""
        
        with patch('aiosmtplib.send', new_callable=AsyncMock) as mock_send:
            mock_send.side_effect = Exception("SMTP connection failed")
            
            result = await email_service._send_email(
                "Test Subject",
                "Test text content"
            )
            
            assert result is False
    
    def test_can_send_email_valid_config(self, email_service):
        """Test email configuration validation with valid settings"""
        
        # Mock valid configuration
        email_service.smtp_user = "test@example.com"
        email_service.smtp_password = "password"
        email_service.to_email = "recipient@example.com"
        email_service.smtp_host = "smtp.example.com"
        email_service.smtp_port = 587
        
        assert email_service._can_send_email() is True
    
    def test_can_send_email_missing_config(self, email_service):
        """Test email configuration validation with missing settings"""
        
        # Mock missing configuration
        email_service.smtp_user = None
        email_service.smtp_password = "password"
        email_service.to_email = "recipient@example.com"
        email_service.smtp_host = "smtp.example.com"
        email_service.smtp_port = 587
        
        assert email_service._can_send_email() is False


class TestEmailTemplateGeneration:
    """Test email template generation and content"""
    
    @pytest.fixture
    def email_service(self):
        return EmailNotificationService()
    
    @pytest.fixture
    def sample_lot_with_score(self, valid_tiny_house_lot, perfect_score, rs60_zoning_data):
        """Create a sample lot with score for testing"""
        return LotWithScore(
            **valid_tiny_house_lot.dict(),
            latest_score=perfect_score,
            zoning_data=[rs60_zoning_data]
        )
    
    @pytest.mark.asyncio
    async def test_lot_alert_html_generation(self, email_service, sample_lot_with_score):
        """Test HTML generation for individual lot alerts"""
        
        html_content = await email_service._generate_lot_alert_html(sample_lot_with_score)
        
        # Verify essential elements are present
        assert sample_lot_with_score.address in html_content
        assert f"${sample_lot_with_score.price:,}" in html_content
        assert f"{sample_lot_with_score.acres:.2f} acres" in html_content
        assert "Total Score:" in html_content
        assert "VA Loan Eligible:" in html_content
        assert "Tiny House Eligible:" in html_content
        
        # Verify HTML structure
        assert "<html>" in html_content
        assert "<head>" in html_content
        assert "<style>" in html_content
        assert "<body>" in html_content
        
        # Verify styling classes
        assert "score-high" in html_content or "score-medium" in html_content or "score-low" in html_content
        assert "passed" in html_content
        
        # Verify links
        assert sample_lot_with_score.source_url in html_content
    
    @pytest.mark.asyncio
    async def test_lot_alert_text_generation(self, email_service, sample_lot_with_score):
        """Test text generation for individual lot alerts"""
        
        text_content = await email_service._generate_lot_alert_text(sample_lot_with_score)
        
        # Verify essential elements are present
        assert sample_lot_with_score.address in text_content
        assert f"${sample_lot_with_score.price:,}" in text_content
        assert f"{sample_lot_with_score.acres:.2f} acres" in text_content
        assert "Total Score:" in text_content
        assert "VA Loan Eligible:" in text_content
        assert "PASSED CHECKS:" in text_content
        
        # Verify proper formatting
        assert "HIGH-SCORING LOT FOUND!" in text_content
        assert sample_lot_with_score.source_url in text_content
        
        # Verify no HTML tags
        assert "<" not in text_content or ">" not in text_content
    
    @pytest.mark.asyncio
    async def test_digest_html_generation(self, email_service):
        """Test HTML generation for daily digest"""
        
        # Create test lots
        lots = []
        for i in range(3):
            lot_data = {
                "id": i + 1,
                "address": f"12{i} Test St",
                "price": 150000 + (i * 20000),
                "acres": 0.2,
                "lat": 33.8659,
                "lon": -84.3370,
                "source_url": f"https://test.com/{i}",
                "source_platform": "test",
                "created_at": datetime.now(),
                "updated_at": datetime.now(),
                "last_seen": datetime.now()
            }
            
            score = LotScore(
                lot_id=i + 1,
                total_score=90.0 - (i * 10),
                status=ScoreStatus.PASSED,
                zoning_score=90.0,
                price_score=85.0,
                size_score=90.0,
                location_score=85.0,
                va_loan_eligible=True,
                tiny_house_eligible=True,
                passed_checks=["Test check"],
                failed_checks=[],
                warnings=[],
                estimated_total_cost=300000,
                estimated_build_cost=140000
            )
            
            lot = LotWithScore(**lot_data, latest_score=score, zoning_data=[])
            lots.append(lot)
        
        html_content = await email_service._generate_digest_html(lots)
        
        # Verify structure
        assert "<html>" in html_content
        assert "Daily Lot Digest" in html_content
        assert "Summary" in html_content
        assert "Total Lots Evaluated: 3" in html_content
        
        # Verify lots are included and sorted by score
        assert "120 Test St" in html_content  # Highest scoring lot should be first
        assert all(lot.address in html_content for lot in lots)
        
        # Verify links are included
        assert all(lot.source_url in html_content for lot in lots)
    
    @pytest.mark.asyncio
    async def test_digest_text_generation(self, email_service):
        """Test text generation for daily digest"""
        
        # Create test lots (similar to HTML test)
        lots = []
        for i in range(2):
            lot_data = {
                "id": i + 1,
                "address": f"Test{i} St",
                "price": 160000,
                "acres": 0.25,
                "lat": 33.8659,
                "lon": -84.3370,
                "source_url": f"https://test.com/{i}",
                "source_platform": "test",
                "created_at": datetime.now(),
                "updated_at": datetime.now(),
                "last_seen": datetime.now()
            }
            
            score = LotScore(
                lot_id=i + 1,
                total_score=85.0,
                status=ScoreStatus.PASSED,
                zoning_score=90.0,
                price_score=80.0,
                size_score=85.0,
                location_score=85.0,
                va_loan_eligible=True,
                tiny_house_eligible=True,
                passed_checks=["Check passed"],
                failed_checks=[],
                warnings=[],
                estimated_total_cost=300000,
                estimated_build_cost=140000
            )
            
            lot = LotWithScore(**lot_data, latest_score=score, zoning_data=[])
            lots.append(lot)
        
        text_content = await email_service._generate_digest_text(lots)
        
        # Verify structure
        assert "DAILY LOT DIGEST" in text_content
        assert "SUMMARY:" in text_content
        assert "Total Lots Evaluated: 2" in text_content
        assert "TOP LOTS:" in text_content
        
        # Verify lots are included
        assert all(lot.address in text_content for lot in lots)
        assert all(f"${lot.price:,}" in text_content for lot in lots)
        
        # Verify no HTML
        assert "<" not in text_content
    
    @pytest.mark.asyncio
    async def test_lot_alert_with_failed_checks(self, email_service):
        """Test lot alert generation with failed checks and warnings"""
        
        # Create lot with failing score
        lot_data = {
            "id": 1,
            "address": "Failed Test St",
            "price": 600000,  # Too expensive
            "acres": 0.05,    # Too small
            "lat": 33.8659,
            "lon": -84.3370,
            "source_url": "https://test.com/failed",
            "source_platform": "test",
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "last_seen": datetime.now()
        }
        
        failing_score_data = {
            "lot_id": 1,
            "total_score": 25.0,
            "status": ScoreStatus.FAILED,
            "zoning_score": 0.0,
            "price_score": 0.0,
            "size_score": 0.0,
            "location_score": 75.0,
            "va_loan_eligible": False,
            "tiny_house_eligible": False,
            "passed_checks": ["Location is acceptable"],
            "failed_checks": [
                "Price exceeds VA loan limits", 
                "Lot size below minimum requirements"
            ],
            "warnings": ["Utilities access needs verification"],
            "estimated_total_cost": 740000,
            "estimated_build_cost": 140000
        }
        
        lot_with_score = LotWithScore(
            **lot_data, 
            latest_score=LotScore(**failing_score_data),
            zoning_data=[]
        )
        
        # Test HTML generation
        html_content = await email_service._generate_lot_alert_html(lot_with_score)
        
        assert "❌ Failed Checks:" in html_content
        assert "Price exceeds VA loan limits" in html_content
        assert "Lot size below minimum" in html_content
        assert "⚠️ Warnings:" in html_content
        assert "Utilities access needs verification" in html_content
        
        # Test text generation
        text_content = await email_service._generate_lot_alert_text(lot_with_score)
        
        assert "FAILED CHECKS:" in text_content
        assert "WARNINGS:" in text_content
        assert "VA Loan Eligible: No" in text_content
        assert "Tiny House Eligible: No" in text_content
    
    @pytest.mark.asyncio
    async def test_lot_alert_without_zoning_data(self, email_service, valid_tiny_house_lot, perfect_score):
        """Test lot alert generation when zoning data is missing"""
        
        lot_with_score = LotWithScore(
            **valid_tiny_house_lot.dict(),
            latest_score=perfect_score,
            zoning_data=[]  # No zoning data
        )
        
        html_content = await email_service._generate_lot_alert_html(lot_with_score)
        text_content = await email_service._generate_lot_alert_text(lot_with_score)
        
        # Should handle missing zoning gracefully
        assert lot_with_score.address in html_content
        assert lot_with_score.address in text_content
        
        # Should not include zoning information
        assert "Zoning:" not in text_content or "Zoning:" in text_content and "None" not in text_content


class TestErrorHandling:
    """Test error handling in email notification system"""
    
    @pytest.fixture
    def email_service(self):
        return EmailNotificationService()
    
    @pytest.mark.asyncio
    async def test_template_generation_with_invalid_data(self, email_service):
        """Test template generation with invalid or missing data"""
        
        # Create lot with minimal/invalid data
        invalid_lot = LotWithScore(
            id=1,
            address="",  # Empty address
            price=0,     # Invalid price
            acres=0,     # Invalid size
            lat=None,
            lon=None,
            source_url="",
            source_platform="",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            last_seen=datetime.now(),
            latest_score=None,  # No score
            zoning_data=[]
        )
        
        # Should handle gracefully without raising exceptions
        try:
            html_content = await email_service._generate_lot_alert_html(invalid_lot)
            text_content = await email_service._generate_lot_alert_text(invalid_lot)
            
            # Should produce some output even with invalid data
            assert isinstance(html_content, str)
            assert isinstance(text_content, str)
            
        except Exception as e:
            pytest.fail(f"Template generation should handle invalid data gracefully, but raised: {e}")
    
    @pytest.mark.asyncio
    async def test_email_sending_with_network_timeout(self, email_service):
        """Test email sending when network timeout occurs"""
        
        with patch('aiosmtplib.send', new_callable=AsyncMock) as mock_send:
            mock_send.side_effect = asyncio.TimeoutError("Network timeout")
            
            result = await email_service._send_email("Test", "Test content")
            
            assert result is False
    
    @pytest.mark.asyncio
    async def test_email_sending_with_auth_error(self, email_service):
        """Test email sending when authentication fails"""
        
        with patch('aiosmtplib.send', new_callable=AsyncMock) as mock_send:
            mock_send.side_effect = Exception("Authentication failed")
            
            result = await email_service._send_email("Test", "Test content")
            
            assert result is False
    
    @pytest.mark.asyncio
    async def test_digest_generation_with_corrupted_score_data(self, email_service):
        """Test digest generation when score data is corrupted"""
        
        # Create lot with corrupted score data
        lot_data = {
            "id": 1,
            "address": "Test St",
            "price": 150000,
            "acres": 0.2,
            "lat": 33.8659,
            "lon": -84.3370,
            "source_url": "https://test.com",
            "source_platform": "test",
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "last_seen": datetime.now()
        }
        
        # Score with invalid values
        corrupted_score = LotScore(
            lot_id=1,
            total_score=float('inf'),  # Invalid score
            status=ScoreStatus.PASSED,
            zoning_score=None,  # Missing score component
            price_score=-50.0,  # Invalid negative score
            size_score=150.0,   # Score above maximum
            location_score=75.0,
            va_loan_eligible=True,
            tiny_house_eligible=True,
            passed_checks=None,  # Should be list
            failed_checks=[],
            warnings=[],
            estimated_total_cost=None,  # Missing cost data
            estimated_build_cost=140000
        )
        
        lot = LotWithScore(**lot_data, latest_score=corrupted_score, zoning_data=[])
        
        # Should handle corrupted data gracefully
        try:
            html_content = await email_service._generate_digest_html([lot])
            text_content = await email_service._generate_digest_text([lot])
            
            assert isinstance(html_content, str)
            assert isinstance(text_content, str)
            
        except Exception as e:
            pytest.fail(f"Digest generation should handle corrupted data gracefully: {e}")


class TestNotificationPreferences:
    """Test notification preferences and filtering"""
    
    def test_notification_preferences_creation(self):
        """Test creation of notification preferences"""
        
        prefs = NotificationPreferences(
            email="user@example.com",
            min_score_threshold=75.0,
            max_price_threshold=200000,
            preferred_zoning=["RS-60", "RS-75"],
            daily_digest=True,
            instant_alerts=False
        )
        
        assert prefs.email == "user@example.com"
        assert prefs.min_score_threshold == 75.0
        assert prefs.max_price_threshold == 200000
        assert prefs.preferred_zoning == ["RS-60", "RS-75"]
        assert prefs.daily_digest is True
        assert prefs.instant_alerts is False
    
    def test_notification_preferences_defaults(self):
        """Test default notification preferences"""
        
        prefs = NotificationPreferences(email="user@example.com")
        
        assert prefs.min_score_threshold == 70.0
        assert prefs.max_price_threshold is None
        assert prefs.preferred_zoning is None
        assert prefs.daily_digest is True
        assert prefs.instant_alerts is True


class TestIntegration:
    """Test integration scenarios"""
    
    @pytest.fixture
    def email_service(self):
        return EmailNotificationService()
    
    @pytest.mark.asyncio
    async def test_complete_notification_workflow(self, email_service, sample_lot_with_score):
        """Test complete notification workflow from lot scoring to email sending"""
        
        with patch.object(email_service, '_can_send_email', return_value=True), \
             patch('aiosmtplib.send', new_callable=AsyncMock) as mock_send:
            
            # Send high-score alert
            alert_result = await email_service.send_high_score_alert(sample_lot_with_score)
            
            # Send daily digest
            digest_result = await email_service.send_daily_digest([sample_lot_with_score])
            
            assert alert_result is True
            assert digest_result is True
            assert mock_send.call_count == 2
            
            # Verify both emails were formatted correctly
            calls = mock_send.call_args_list
            
            # First call should be high-score alert
            alert_message = calls[0][0][0]
            assert "High-Scoring Lot Found" in alert_message["Subject"]
            
            # Second call should be daily digest
            digest_message = calls[1][0][0]
            assert "Daily Lot Digest" in digest_message["Subject"]
    
    @pytest.mark.asyncio 
    async def test_email_service_global_instance(self):
        """Test that global email service instance works correctly"""
        
        # Test that global instance is accessible
        assert notification_service is not None
        assert isinstance(notification_service, EmailNotificationService)
        
        # Test configuration check
        can_send = notification_service._can_send_email()
        assert isinstance(can_send, bool)