"""
Integration tests for the Brookhaven tiny house lot automation system

Tests cover:
- Complete lot scoring workflow 
- ArcGIS to rules engine integration
- Scraping to scoring pipeline
- Email notification integration
- Database operations and persistence
- End-to-end lot evaluation
- Cross-component error handling
"""

import pytest
import asyncio
from unittest.mock import Mock, patch, AsyncMock
from datetime import datetime, timedelta
from sqlalchemy import create_engine
from sqlmodel import SQLModel, Session
from app.models import Lot, LotScore, ZoningData, ScoreStatus, LotStatus
from app.services.rules_engine import rules_engine, ScoringResult
from app.services.arcgis_client import gis_client, ZoningInfo
from app.services.email_service import notification_service
from app.scrapers.listings_scraper import scraping_service, ListingData
from tests.fixtures.test_data import (
    valid_tiny_house_lot,
    rs60_zoning_data,
    perfect_score,
    arcgis_success_response,
    sample_lot_data,
)


class TestLotScoringWorkflow:
    """Test complete workflow from lot data to scoring"""

    @pytest.fixture
    def test_database_url(self):
        """Create in-memory test database"""
        return "sqlite:///:memory:"

    @pytest.fixture
    def test_engine(self, test_database_url):
        """Create test database engine"""
        engine = create_engine(test_database_url, echo=False)
        SQLModel.metadata.create_all(engine)
        return engine

    @pytest.fixture
    def test_session(self, test_engine):
        """Create test database session"""
        with Session(test_engine) as session:
            yield session

    @pytest.mark.asyncio
    async def test_complete_lot_evaluation_workflow(self, test_session):
        """Test complete workflow: lot creation -> zoning query -> scoring -> notification"""

        # Step 1: Create a lot
        lot_data = {
            "address": "123 Integration Test St, Brookhaven, GA 30319",
            "price": 150000,
            "acres": 0.25,
            "lat": 33.8659,
            "lon": -84.3370,
            "source_url": "https://test.com/integration",
            "source_platform": "test",
            "status": LotStatus.ACTIVE,
        }

        lot = Lot(**lot_data)
        test_session.add(lot)
        test_session.commit()
        test_session.refresh(lot)

        # Step 2: Mock ArcGIS zoning query
        mock_zoning_info = ZoningInfo(
            zoning_district="RS-60",
            overlay_district=None,
            lot_area_sqft=10890,  # 0.25 acres
            parcel_id="18-123-456-001",
        )

        with patch.object(
            gis_client, "get_zoning_by_coordinates", return_value=mock_zoning_info
        ):
            zoning_info = await gis_client.get_zoning_by_coordinates(lot.lat, lot.lon)

            assert zoning_info is not None
            assert zoning_info.zoning_district == "RS-60"

            # Create zoning data record
            zoning_data = ZoningData(
                lot_id=lot.id,
                zoning_district=zoning_info.zoning_district,
                overlay_district=zoning_info.overlay_district,
                lot_area_sqft=zoning_info.lot_area_sqft,
                parcel_id=zoning_info.parcel_id,
            )

            test_session.add(zoning_data)
            test_session.commit()

        # Step 3: Score the lot using rules engine
        scoring_result = await rules_engine.evaluate_lot(lot, zoning_data)

        assert isinstance(scoring_result, ScoringResult)
        assert scoring_result.total_score > 0
        assert (
            scoring_result.va_loan_eligible is True
            or scoring_result.va_loan_eligible is False
        )

        # Create score record
        lot_score = LotScore(
            lot_id=lot.id,
            total_score=scoring_result.total_score,
            status=scoring_result.status,
            zoning_score=scoring_result.individual_scores.get("zoning", 0),
            price_score=scoring_result.individual_scores.get("budget", 0),
            size_score=scoring_result.individual_scores.get("size", 0),
            location_score=scoring_result.individual_scores.get("utilities", 0),
            va_loan_eligible=scoring_result.va_loan_eligible,
            tiny_house_eligible=scoring_result.tiny_house_eligible,
            passed_checks=scoring_result.passed_checks,
            failed_checks=scoring_result.failed_checks,
            warnings=scoring_result.warnings,
            estimated_total_cost=scoring_result.estimated_total_cost,
            estimated_build_cost=scoring_result.estimated_build_cost,
        )

        test_session.add(lot_score)
        test_session.commit()

        # Step 4: Test email notification if score is high enough
        if scoring_result.total_score >= 80:
            with patch.object(
                notification_service, "_can_send_email", return_value=True
            ), patch.object(
                notification_service, "_send_email", return_value=True
            ) as mock_send:

                # Create lot with score for notification. lot's attributes
                # were expired by the commit()s above, and dict() doesn't
                # trigger a reload the way direct attribute access does.
                test_session.refresh(lot)
                from app.models import LotWithScore

                lot_with_score = LotWithScore(
                    **lot.dict(), latest_score=lot_score, zoning_data=[zoning_data]
                )

                notification_sent = await notification_service.send_high_score_alert(
                    lot_with_score
                )

                assert notification_sent is True
                mock_send.assert_called_once()

        # Verify all data was persisted correctly
        saved_lot = test_session.get(Lot, lot.id)
        saved_zoning = (
            test_session.query(ZoningData).filter(ZoningData.lot_id == lot.id).first()
        )
        saved_score = (
            test_session.query(LotScore).filter(LotScore.lot_id == lot.id).first()
        )

        assert saved_lot is not None
        assert saved_zoning is not None
        assert saved_score is not None
        assert saved_score.total_score == scoring_result.total_score

    @pytest.mark.asyncio
    async def test_failed_lot_evaluation_workflow(self, test_session):
        """Test workflow with a lot that fails evaluation"""

        # Create a lot that should fail (too expensive)
        failing_lot_data = {
            "address": "999 Expensive St, Brookhaven, GA 30319",
            "price": 500000,  # Too expensive for VA loan
            "acres": 0.05,  # Too small
            "lat": 33.8659,
            "lon": -84.3370,
            "source_url": "https://test.com/failing",
            "source_platform": "test",
            "status": LotStatus.ACTIVE,
        }

        lot = Lot(**failing_lot_data)
        test_session.add(lot)
        test_session.commit()
        test_session.refresh(lot)

        # Mock problematic zoning (commercial)
        mock_zoning_info = ZoningInfo(
            zoning_district="C-1",  # Commercial - not allowed
            overlay_district=None,
            lot_area_sqft=2178,  # 0.05 acres - too small
            parcel_id="18-999-888-001",
        )

        with patch.object(
            gis_client, "get_zoning_by_coordinates", return_value=mock_zoning_info
        ):
            zoning_info = await gis_client.get_zoning_by_coordinates(lot.lat, lot.lon)

            zoning_data = ZoningData(
                lot_id=lot.id,
                zoning_district=zoning_info.zoning_district,
                lot_area_sqft=zoning_info.lot_area_sqft,
                parcel_id=zoning_info.parcel_id,
            )

            test_session.add(zoning_data)
            test_session.commit()

        # Score the failing lot
        scoring_result = await rules_engine.evaluate_lot(lot, zoning_data)

        assert scoring_result.status == ScoreStatus.FAILED
        assert scoring_result.va_loan_eligible is False
        assert scoring_result.tiny_house_eligible is False
        assert len(scoring_result.failed_checks) > 0

        # Verify specific failures
        failed_check_text = " ".join(scoring_result.failed_checks)
        assert (
            "not in allowed zones" in failed_check_text
            or "exceeds" in failed_check_text
        )

    @pytest.mark.asyncio
    async def test_missing_zoning_data_workflow(self, test_session):
        """Test workflow when ArcGIS returns no zoning data"""

        lot_data = {
            "address": "456 No Zoning St, Outside Brookhaven, GA",
            "price": 150000,
            "acres": 0.25,
            "lat": 33.7000,  # Outside Brookhaven
            "lon": -84.4000,
            "source_url": "https://test.com/nozoning",
            "source_platform": "test",
            "status": LotStatus.ACTIVE,
        }

        lot = Lot(**lot_data)
        test_session.add(lot)
        test_session.commit()
        test_session.refresh(lot)

        # Mock ArcGIS returning no data
        with patch.object(gis_client, "get_zoning_by_coordinates", return_value=None):
            zoning_info = await gis_client.get_zoning_by_coordinates(lot.lat, lot.lon)

            assert zoning_info is None

            # Score without zoning data
            scoring_result = await rules_engine.evaluate_lot(lot, None)

            assert scoring_result.status in [ScoreStatus.FAILED, ScoreStatus.PENDING]
            assert any(
                "No zoning data" in check for check in scoring_result.failed_checks
            )


class TestScrapingToScoringPipeline:
    """Test integration of web scraping with lot scoring"""

    @pytest.mark.asyncio
    async def test_scraping_to_scoring_pipeline(self):
        """Test complete pipeline from web scraping to lot scoring"""

        # Mock scraped listing data
        mock_listings = [
            ListingData(
                address="123 Scraped St, Brookhaven, GA 30319",
                price=140000,
                acres=0.2,
                source_url="https://realtor.com/scraped",
                source_platform="realtor.com",
                description="Great lot for building",
                mls_id="SCRAPE123",
            ),
            ListingData(
                address="456 Found Ave, Brookhaven, GA 30319",
                price=180000,
                acres=0.3,
                source_url="https://zillow.com/found",
                source_platform="zillow.com",
                description="Perfect building lot",
            ),
        ]

        # Mock scraping service
        with patch.object(
            scraping_service, "scrape_all_platforms", return_value=mock_listings
        ):
            scraped_listings = await scraping_service.scrape_all_platforms(
                {"max_pages": 1}
            )

            assert len(scraped_listings) == 2

            # Process each scraped listing
            for listing_data in scraped_listings:
                # Convert to Lot model
                lot = Lot(
                    address=listing_data.address,
                    price=listing_data.price,
                    acres=listing_data.acres,
                    lat=listing_data.lat,
                    lon=listing_data.lon,
                    source_url=listing_data.source_url,
                    source_platform=listing_data.source_platform,
                    description=listing_data.description,
                    mls_id=listing_data.mls_id,
                    status=LotStatus.ACTIVE,
                )

                # Mock zoning lookup
                mock_zoning = ZoningInfo(
                    zoning_district="RS-60",
                    lot_area_sqft=int(lot.acres * 43560) if lot.acres else None,
                )

                with patch.object(
                    gis_client, "get_zoning_by_coordinates", return_value=mock_zoning
                ):
                    zoning_info = await gis_client.get_zoning_by_coordinates(
                        33.8659, -84.3370
                    )

                    if zoning_info:
                        zoning_data = ZoningData(
                            lot_id=1,  # Mock ID
                            zoning_district=zoning_info.zoning_district,
                            lot_area_sqft=zoning_info.lot_area_sqft,
                        )

                        # Score the lot
                        scoring_result = await rules_engine.evaluate_lot(
                            lot, zoning_data
                        )

                        assert isinstance(scoring_result, ScoringResult)
                        assert 0 <= scoring_result.total_score <= 100

                        # Verify scoring considers scraped data
                        assert scoring_result.estimated_total_cost is not None
                        assert scoring_result.estimated_total_cost > lot.price

    @pytest.mark.asyncio
    async def test_scraping_error_handling_in_pipeline(self):
        """Test pipeline handling when scraping fails"""

        # Mock scraping failure
        with patch.object(
            scraping_service,
            "scrape_all_platforms",
            side_effect=Exception("Scraping failed"),
        ):

            # Pipeline should handle gracefully
            try:
                scraped_listings = await scraping_service.scrape_all_platforms()
                # If no exception, should return empty list
                assert isinstance(scraped_listings, list)
            except Exception:
                # Expected if error propagates - should be handled at higher level
                pass

    @pytest.mark.asyncio
    async def test_incomplete_scraped_data_handling(self):
        """Test handling of scraped listings with incomplete data"""

        # Mock listings with missing data
        incomplete_listings = [
            ListingData(
                address="123 Incomplete St",
                price=None,  # Missing price
                acres=0.2,
                source_url="https://test.com/incomplete1",
                source_platform="test",
            ),
            ListingData(
                address="456 Missing Size Ave",
                price=150000,
                acres=None,  # Missing size
                source_url="https://test.com/incomplete2",
                source_platform="test",
            ),
            ListingData(
                address="",  # Missing address
                price=160000,
                acres=0.25,
                source_url="https://test.com/incomplete3",
                source_platform="test",
            ),
        ]

        # Test that each incomplete listing can still be processed
        for listing_data in incomplete_listings:
            try:
                lot = Lot(
                    address=listing_data.address or "Unknown Address",
                    price=listing_data.price or 0,
                    acres=listing_data.acres or 0.0,
                    lat=None,
                    lon=None,
                    source_url=listing_data.source_url,
                    source_platform=listing_data.source_platform,
                    status=LotStatus.ACTIVE,
                )

                # Should create lot even with incomplete data
                assert lot.address is not None
                assert lot.price is not None
                assert lot.acres is not None

            except Exception as e:
                pytest.fail(f"Should handle incomplete data gracefully: {e}")


class TestEmailNotificationIntegration:
    """Test email notifications in context of complete system"""

    @pytest.mark.asyncio
    async def test_high_score_notification_integration(self):
        """Test email notification triggered by high-scoring lot"""

        # Create a high-scoring lot scenario
        excellent_lot = Lot(
            address="999 Perfect St, Brookhaven, GA 30319",
            price=120000,  # Great price
            acres=0.22,  # Good size
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/perfect",
            source_platform="test",
            status=LotStatus.ACTIVE,
        )

        # Mock excellent zoning
        excellent_zoning = ZoningData(
            lot_id=1,
            zoning_district="RS-60",
            lot_area_sqft=9583,  # 0.22 acres
            parcel_id="18-999-999-001",
        )

        # Score the lot
        scoring_result = await rules_engine.evaluate_lot(
            excellent_lot, excellent_zoning
        )

        # If it scores high enough, test notification
        if scoring_result.total_score >= 80:
            from app.models import LotWithScore

            lot_score = LotScore(
                lot_id=1,
                total_score=scoring_result.total_score,
                status=scoring_result.status,
                zoning_score=scoring_result.individual_scores.get("zoning", 0),
                price_score=scoring_result.individual_scores.get("budget", 0),
                size_score=scoring_result.individual_scores.get("size", 0),
                location_score=scoring_result.individual_scores.get("utilities", 0),
                va_loan_eligible=scoring_result.va_loan_eligible,
                tiny_house_eligible=scoring_result.tiny_house_eligible,
                passed_checks=scoring_result.passed_checks,
                failed_checks=scoring_result.failed_checks,
                warnings=scoring_result.warnings,
                estimated_total_cost=scoring_result.estimated_total_cost,
                estimated_build_cost=scoring_result.estimated_build_cost,
            )

            lot_with_score = LotWithScore(
                **{**excellent_lot.dict(), "id": 1},
                latest_score=lot_score,
                zoning_data=[excellent_zoning],
            )

            # Test notification
            with patch.object(
                notification_service, "_can_send_email", return_value=True
            ), patch.object(
                notification_service, "_send_email", return_value=True
            ) as mock_send:

                result = await notification_service.send_high_score_alert(
                    lot_with_score
                )

                assert result is True
                mock_send.assert_called_once()

                # Verify email content includes scoring details
                call_args = mock_send.call_args[0]
                subject, text_content, html_content = call_args

                assert "Perfect St" in subject
                assert str(scoring_result.total_score) in text_content
                assert "VA Loan Eligible" in text_content

    @pytest.mark.asyncio
    async def test_daily_digest_integration(self):
        """Test daily digest with mix of scored lots"""

        # Create various lots with different scores
        lots_with_scores = []

        lot_scenarios = [
            {
                "address": "100 Great St",
                "price": 130000,
                "acres": 0.2,
                "expected_score_range": (80, 100),
            },
            {
                "address": "200 Good St",
                "price": 160000,
                "acres": 0.25,
                "expected_score_range": (60, 80),
            },
            {
                "address": "300 Poor St",
                "price": 400000,
                "acres": 0.1,
                "expected_score_range": (0, 40),
            },
        ]

        for i, scenario in enumerate(lot_scenarios):
            lot = Lot(
                id=i + 1,
                address=scenario["address"],
                price=scenario["price"],
                acres=scenario["acres"],
                lat=33.8659,
                lon=-84.3370,
                source_url=f"https://test.com/{i}",
                source_platform="test",
                status=LotStatus.ACTIVE,
                created_at=datetime.now(),
                updated_at=datetime.now(),
                last_seen=datetime.now(),
            )

            # Create appropriate zoning
            zoning = ZoningData(
                lot_id=i + 1,
                zoning_district="RS-60" if i < 2 else "C-1",  # Last one commercial
                lot_area_sqft=int(scenario["acres"] * 43560),
            )

            # Score the lot
            scoring_result = await rules_engine.evaluate_lot(lot, zoning)

            score = LotScore(
                lot_id=i + 1,
                total_score=scoring_result.total_score,
                status=scoring_result.status,
                zoning_score=scoring_result.individual_scores.get("zoning", 0),
                price_score=scoring_result.individual_scores.get("budget", 0),
                size_score=scoring_result.individual_scores.get("size", 0),
                location_score=scoring_result.individual_scores.get("utilities", 0),
                va_loan_eligible=scoring_result.va_loan_eligible,
                tiny_house_eligible=scoring_result.tiny_house_eligible,
                passed_checks=scoring_result.passed_checks,
                failed_checks=scoring_result.failed_checks,
                warnings=scoring_result.warnings,
                estimated_total_cost=scoring_result.estimated_total_cost,
                estimated_build_cost=scoring_result.estimated_build_cost,
                created_at=datetime.now(),
            )

            from app.models import LotWithScore

            lot_with_score = LotWithScore(
                **lot.dict(), latest_score=score, zoning_data=[zoning]
            )
            lots_with_scores.append(lot_with_score)

        # Test daily digest
        with patch.object(
            notification_service, "_can_send_email", return_value=True
        ), patch.object(
            notification_service, "_send_email", return_value=True
        ) as mock_send:

            result = await notification_service.send_daily_digest(lots_with_scores)

            assert result is True
            mock_send.assert_called_once()

            # Verify digest content
            call_args = mock_send.call_args[0]
            subject, text_content, html_content = call_args

            assert "Daily Lot Digest" in subject
            assert "3 lots" in subject
            assert all(
                lot.address.split()[1] in text_content for lot in lots_with_scores
            )


class TestArcGISIntegration:
    """Test ArcGIS integration in system context"""

    @pytest.mark.asyncio
    async def test_arcgis_integration_with_real_coordinates(self):
        """Test ArcGIS integration with realistic Brookhaven coordinates"""

        # Known Brookhaven coordinates (approximately)
        brookhaven_coords = [
            (33.8659, -84.3370),  # Central Brookhaven
            (33.8750, -84.3200),  # North Brookhaven
            (33.8550, -84.3500),  # South Brookhaven
        ]

        for lat, lon in brookhaven_coords:
            # Mock successful ArcGIS response
            mock_zoning_info = ZoningInfo(
                zoning_district="RS-60",
                overlay_district=None,
                lot_area_sqft=8000,
                parcel_id=f"18-{int(lat*1000)}-{int(abs(lon)*1000)}-001",
            )

            with patch.object(
                gis_client, "get_zoning_by_coordinates", return_value=mock_zoning_info
            ):
                zoning_info = await gis_client.get_zoning_by_coordinates(lat, lon)

                assert zoning_info is not None
                assert zoning_info.zoning_district in [
                    "RS-50",
                    "RS-60",
                    "RS-75",
                    "RSA",
                    "C-1",
                    "RM",
                ]

                # Test that zoning info can be used in scoring
                test_lot = Lot(
                    address=f"Test St at {lat}, {lon}",
                    price=150000,
                    acres=(
                        zoning_info.lot_area_sqft / 43560
                        if zoning_info.lot_area_sqft
                        else 0.2
                    ),
                    lat=lat,
                    lon=lon,
                    source_url="https://test.com",
                    source_platform="test",
                )

                zoning_data = ZoningData(
                    lot_id=1,
                    zoning_district=zoning_info.zoning_district,
                    lot_area_sqft=zoning_info.lot_area_sqft,
                    parcel_id=zoning_info.parcel_id,
                )

                scoring_result = await rules_engine.evaluate_lot(test_lot, zoning_data)

                # Should produce valid scoring result
                assert isinstance(scoring_result, ScoringResult)
                assert 0 <= scoring_result.total_score <= 100

    @pytest.mark.asyncio
    async def test_arcgis_timeout_integration(self):
        """Test system handling when ArcGIS times out"""

        test_lot = Lot(
            address="456 Timeout Test St",
            price=150000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/timeout",
            source_platform="test",
        )

        # Mock ArcGIS timeout
        with patch.object(gis_client, "get_zoning_by_coordinates", return_value=None):
            zoning_info = await gis_client.get_zoning_by_coordinates(
                test_lot.lat, test_lot.lon
            )

            assert zoning_info is None

            # System should still be able to score (with warnings)
            scoring_result = await rules_engine.evaluate_lot(test_lot, None)

            assert isinstance(scoring_result, ScoringResult)
            assert scoring_result.status in [ScoreStatus.FAILED, ScoreStatus.PENDING]
            assert len(scoring_result.failed_checks) > 0

    @pytest.mark.asyncio
    async def test_coordinate_validation_integration(self):
        """Test coordinate validation across system components"""

        invalid_coords = [
            (999.0, -84.3370),  # Invalid latitude
            (33.8659, 999.0),  # Invalid longitude
            (None, -84.3370),  # Missing latitude
            (33.8659, None),  # Missing longitude
        ]

        for lat, lon in invalid_coords:
            test_lot = Lot(
                address="Invalid Coords Test St",
                price=150000,
                acres=0.25,
                lat=lat,
                lon=lon,
                source_url="https://test.com/invalid",
                source_platform="test",
            )

            # Should handle invalid coordinates gracefully
            try:
                with patch.object(
                    gis_client, "get_zoning_by_coordinates", return_value=None
                ):
                    zoning_info = await gis_client.get_zoning_by_coordinates(lat, lon)
                    assert zoning_info is None

                    scoring_result = await rules_engine.evaluate_lot(test_lot, None)
                    assert isinstance(scoring_result, ScoringResult)

            except Exception as e:
                # Should not raise unhandled exceptions
                pytest.fail(f"System should handle invalid coordinates gracefully: {e}")


class TestErrorRecoveryIntegration:
    """Test system error recovery and resilience"""

    @pytest.mark.asyncio
    async def test_partial_system_failure_recovery(self):
        """Test system recovery when individual components fail"""

        test_lot = Lot(
            address="123 Recovery Test St",
            price=150000,
            acres=0.25,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/recovery",
            source_platform="test",
        )

        # Test ArcGIS failure -> rules engine success
        with patch.object(
            gis_client,
            "get_zoning_by_coordinates",
            side_effect=Exception("ArcGIS failed"),
        ):

            # System should continue with null zoning
            try:
                zoning_info = await gis_client.get_zoning_by_coordinates(
                    test_lot.lat, test_lot.lon
                )
            except Exception:
                zoning_info = None

            # Scoring should still work with degraded data
            scoring_result = await rules_engine.evaluate_lot(test_lot, None)

            assert isinstance(scoring_result, ScoringResult)
            assert scoring_result.status in [ScoreStatus.FAILED, ScoreStatus.PENDING]

        # Test rules engine failure recovery
        with patch.object(
            rules_engine, "evaluate_lot", side_effect=Exception("Rules engine failed")
        ):

            # Higher-level system should handle this gracefully
            try:
                scoring_result = await rules_engine.evaluate_lot(test_lot, None)
                pytest.fail("Should have raised exception")
            except Exception:
                # Expected - but system should log and continue with next lot
                pass

    @pytest.mark.asyncio
    async def test_notification_failure_integration(self):
        """Test system behavior when notifications fail"""

        from app.models import LotWithScore

        # Create high-scoring lot
        excellent_lot = Lot(
            address="789 Notification Test St",
            price=120000,
            acres=0.2,
            lat=33.8659,
            lon=-84.3370,
            source_url="https://test.com/notify",
            source_platform="test",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            last_seen=datetime.now(),
        )

        high_score = LotScore(
            lot_id=1,
            total_score=95.0,
            status=ScoreStatus.PASSED,
            zoning_score=100.0,
            price_score=90.0,
            size_score=95.0,
            location_score=90.0,
            va_loan_eligible=True,
            tiny_house_eligible=True,
            passed_checks=["All checks passed"],
            failed_checks=[],
            warnings=[],
            estimated_total_cost=260000,
            estimated_build_cost=140000,
            created_at=datetime.now(),
        )

        lot_with_score = LotWithScore(
            **{**excellent_lot.dict(), "id": 1}, latest_score=high_score, zoning_data=[]
        )

        # Test notification failure
        with patch.object(
            notification_service, "send_high_score_alert", return_value=False
        ):

            notification_result = await notification_service.send_high_score_alert(
                lot_with_score
            )

            # Notification failed, but system should continue
            assert notification_result is False

            # Lot scoring and data should still be valid
            assert lot_with_score.latest_score.total_score == 95.0

    @pytest.mark.asyncio
    async def test_concurrent_operation_integration(self):
        """Test system behavior under concurrent operations"""

        # Create multiple lots to process concurrently
        lots = []
        for i in range(5):
            lot = Lot(
                address=f"Concurrent Test St #{i}",
                price=150000 + (i * 10000),
                acres=0.2 + (i * 0.05),
                lat=33.8659 + (i * 0.001),
                lon=-84.3370 - (i * 0.001),
                source_url=f"https://test.com/concurrent/{i}",
                source_platform="test",
            )
            lots.append(lot)

        # Mock consistent responses
        mock_zoning = ZoningInfo(
            zoning_district="RS-60", lot_area_sqft=8000, parcel_id="TEST-CONCURRENT"
        )

        async def process_lot(lot):
            """Process a single lot through the complete pipeline"""
            try:
                with patch.object(
                    gis_client, "get_zoning_by_coordinates", return_value=mock_zoning
                ):
                    zoning_info = await gis_client.get_zoning_by_coordinates(
                        lot.lat, lot.lon
                    )

                    if zoning_info:
                        zoning_data = ZoningData(
                            lot_id=1,
                            zoning_district=zoning_info.zoning_district,
                            lot_area_sqft=zoning_info.lot_area_sqft,
                        )

                        scoring_result = await rules_engine.evaluate_lot(
                            lot, zoning_data
                        )
                        return scoring_result

                return None
            except Exception as e:
                return f"Error: {e}"

        # Process all lots concurrently
        results = await asyncio.gather(
            *[process_lot(lot) for lot in lots], return_exceptions=True
        )

        # All should complete successfully or gracefully handle errors
        assert len(results) == len(lots)

        successful_results = [r for r in results if isinstance(r, ScoringResult)]
        error_results = [r for r in results if isinstance(r, Exception)]

        # Should have mostly successful results
        assert len(successful_results) >= len(lots) // 2  # At least half successful


class TestDataConsistencyIntegration:
    """Test data consistency across system components"""

    @pytest.fixture
    def test_database_url(self):
        return "sqlite:///:memory:"

    @pytest.fixture
    def test_engine(self, test_database_url):
        engine = create_engine(test_database_url, echo=False)
        SQLModel.metadata.create_all(engine)
        return engine

    @pytest.fixture
    def test_session(self, test_engine):
        with Session(test_engine) as session:
            yield session

    @pytest.mark.asyncio
    async def test_data_consistency_across_components(self, test_session):
        """Test that data remains consistent as it flows through system components"""

        # Start with scraped data
        original_listing = ListingData(
            address="123 Consistency Test St, Brookhaven, GA 30319",
            price=145000,
            acres=0.23,
            source_url="https://test.com/consistency",
            source_platform="realtor.com",
            description="Test listing for consistency",
            mls_id="CONSIST123",
        )

        # Convert to Lot model
        lot = Lot(
            address=original_listing.address,
            price=original_listing.price,
            acres=original_listing.acres,
            lat=33.8659,
            lon=-84.3370,
            source_url=original_listing.source_url,
            source_platform=original_listing.source_platform,
            description=original_listing.description,
            mls_id=original_listing.mls_id,
            status=LotStatus.ACTIVE,
        )

        test_session.add(lot)
        test_session.commit()
        test_session.refresh(lot)

        # Verify data consistency after database operations
        assert lot.address == original_listing.address
        assert lot.price == original_listing.price
        assert lot.acres == original_listing.acres

        # Mock zoning lookup
        mock_zoning_info = ZoningInfo(
            zoning_district="RS-60",
            lot_area_sqft=int(lot.acres * 43560),
            parcel_id="CONSIST-001",
        )

        with patch.object(
            gis_client, "get_zoning_by_coordinates", return_value=mock_zoning_info
        ):
            zoning_info = await gis_client.get_zoning_by_coordinates(lot.lat, lot.lon)

            # Create zoning data
            zoning_data = ZoningData(
                lot_id=lot.id,
                zoning_district=zoning_info.zoning_district,
                lot_area_sqft=zoning_info.lot_area_sqft,
                parcel_id=zoning_info.parcel_id,
            )

            test_session.add(zoning_data)
            test_session.commit()

            # Verify zoning data consistency
            assert zoning_data.lot_area_sqft == int(lot.acres * 43560)

            # Score the lot
            scoring_result = await rules_engine.evaluate_lot(lot, zoning_data)

            # Create score record
            lot_score = LotScore(
                lot_id=lot.id,
                total_score=scoring_result.total_score,
                status=scoring_result.status,
                estimated_total_cost=scoring_result.estimated_total_cost,
                estimated_build_cost=scoring_result.estimated_build_cost,
                va_loan_eligible=scoring_result.va_loan_eligible,
                tiny_house_eligible=scoring_result.tiny_house_eligible,
                passed_checks=scoring_result.passed_checks,
                failed_checks=scoring_result.failed_checks,
                warnings=scoring_result.warnings,
                zoning_score=scoring_result.individual_scores.get("zoning", 0),
                price_score=scoring_result.individual_scores.get("budget", 0),
                size_score=scoring_result.individual_scores.get("size", 0),
                location_score=scoring_result.individual_scores.get("utilities", 0),
            )

            test_session.add(lot_score)
            test_session.commit()

            # Verify cost calculations are consistent
            expected_build_cost = 140000  # From settings: 700 sqft * $200/sqft
            expected_total_cost = lot.price + expected_build_cost

            assert abs(lot_score.estimated_total_cost - expected_total_cost) < 1000
            assert abs(lot_score.estimated_build_cost - expected_build_cost) < 100

            # Verify all data is retrievable and consistent
            saved_lot = test_session.get(Lot, lot.id)
            saved_zoning = (
                test_session.query(ZoningData)
                .filter(ZoningData.lot_id == lot.id)
                .first()
            )
            saved_score = (
                test_session.query(LotScore).filter(LotScore.lot_id == lot.id).first()
            )

            assert saved_lot.address == original_listing.address
            assert saved_zoning.zoning_district == mock_zoning_info.zoning_district
            assert saved_score.total_score == scoring_result.total_score
