"""
Background job scheduling with performance fixes and proper session management
"""
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, and_, desc, func, text
import sys
from app.core.config import settings
from app.core.database import get_async_session
from app.models import Lot, LotScore, LotWithScore, ScoreStatus, ZoningData

logger = logging.getLogger(__name__)


class JobScheduler:
    """
    Background job scheduler with proper error handling and session management
    FIXES: Memory leaks in background jobs, async performance issues
    """
    
    def __init__(self):
        self.scheduler = AsyncIOScheduler(
            timezone='America/New_York',  # Brookhaven, GA timezone
            job_defaults={
                'coalesce': True,
                'max_instances': 1,
                'misfire_grace_time': 3600  # 1 hour grace period
            }
        )
        self.is_running = False
        
        # Add event listeners for job monitoring
        self.scheduler.add_listener(
            self._job_executed_listener,
            EVENT_JOB_EXECUTED | EVENT_JOB_ERROR
        )
    
    def start(self):
        """Start the scheduler with error handling"""
        if not self.is_running and settings.enable_background_jobs:
            try:
                self._setup_jobs()
                self.scheduler.start()
                self.is_running = True
                logger.info("Job scheduler started successfully")
            except Exception as e:
                logger.error(f"Failed to start job scheduler: {e}")
                raise
        else:
            logger.info("Background jobs disabled or already running")
    
    def stop(self):
        """Stop the scheduler gracefully"""
        if self.is_running:
            try:
                self.scheduler.shutdown(wait=True)
                self.is_running = False
                logger.info("Job scheduler stopped successfully")
            except Exception as e:
                logger.error(f"Error stopping job scheduler: {e}")
    
    def _setup_jobs(self):
        """Configure all scheduled jobs"""
        try:
            # Daily scraping job - run every day at 8 AM
            self.scheduler.add_job(
                self._safe_job_wrapper(self.daily_scraping_job),
                CronTrigger(hour=8, minute=0),
                id="daily_scraping",
                name="Daily Listing Scraping",
                replace_existing=True
            )
            
            # Daily digest email - run every day at 6 PM
            self.scheduler.add_job(
                self._safe_job_wrapper(self.daily_digest_job),
                CronTrigger(hour=18, minute=0),
                id="daily_digest",
                name="Daily Email Digest",
                replace_existing=True
            )
            
            # Weekly summary - run every Sunday at 9 AM
            self.scheduler.add_job(
                self._safe_job_wrapper(self.weekly_summary_job),
                CronTrigger(day_of_week='sun', hour=9, minute=0),
                id="weekly_summary",
                name="Weekly Summary Report",
                replace_existing=True
            )
            
            # Database cleanup - run every Sunday at 2 AM
            self.scheduler.add_job(
                self._safe_job_wrapper(self.cleanup_job),
                CronTrigger(day_of_week='sun', hour=2, minute=0),
                id="cleanup",
                name="Database Cleanup",
                replace_existing=True
            )
            
            # Health check - run every hour
            self.scheduler.add_job(
                self._safe_job_wrapper(self.health_check_job),
                IntervalTrigger(hours=1),
                id="health_check",
                name="System Health Check",
                replace_existing=True
            )
            
            # Re-score existing lots - run every 3 days at 3 AM
            self.scheduler.add_job(
                self._safe_job_wrapper(self.rescore_lots_job),
                CronTrigger(day='*/3', hour=3, minute=0),
                id="rescore_lots",
                name="Re-score Existing Lots",
                replace_existing=True
            )
            
            logger.info(f"Configured {len(self.scheduler.get_jobs())} scheduled jobs")
            
        except Exception as e:
            logger.error(f"Error setting up scheduled jobs: {e}")
            raise
    
    def _safe_job_wrapper(self, job_func):
        """Wrapper to handle job errors gracefully"""
        async def wrapper(*args, **kwargs):
            job_name = getattr(job_func, '__name__', 'unknown_job')
            correlation_id = f"job-{job_name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            
            try:
                logger.info(f"Starting job: {job_name}", extra={'correlation_id': correlation_id})
                await job_func(*args, **kwargs, correlation_id=correlation_id)
                logger.info(f"Job completed successfully: {job_name}", extra={'correlation_id': correlation_id})
                
            except Exception as e:
                logger.error(
                    f"Job failed: {job_name} - {e}", 
                    extra={'correlation_id': correlation_id},
                    exc_info=True
                )
                # Optionally send alert email about job failure
                if settings.alert_on_failures:
                    await self._send_job_failure_alert(job_name, str(e), correlation_id)
        
        return wrapper
    
    def _job_executed_listener(self, event):
        """Listen for job execution events"""
        if event.exception:
            logger.error(f"Job {event.job_id} failed: {event.exception}")
        else:
            logger.debug(f"Job {event.job_id} executed successfully")
    
    async def daily_scraping_job(self, correlation_id: str = None):
        """
        Daily job to scrape new listings and score them with proper session management
        FIXES: Memory leaks and async/sync context issues
        """
        logger.info("Starting daily scraping job", extra={'correlation_id': correlation_id})
        
        try:
            # Dynamic import to avoid circular imports
            from app.scrapers.listings_scraper import scraping_service
            from app.services.arcgis_client import gis_client
            from app.services.rules_engine import rules_engine
            from app.services.email_service import notification_service
            
            # Scrape listings from all platforms with timeout
            search_params = {
                "location": "Brookhaven_GA",
                "max_pages": 5  # More thorough daily scrape
            }
            
            try:
                listings = await asyncio.wait_for(
                    scraping_service.scrape_all_platforms(search_params),
                    timeout=1800  # 30 minute timeout
                )
            except asyncio.TimeoutError:
                logger.error("Scraping job timed out", extra={'correlation_id': correlation_id})
                return
            
            logger.info(f"Found {len(listings)} listings from scraping", 
                       extra={'correlation_id': correlation_id})
            
            processed_count = 0
            new_count = 0
            high_score_lots = []
            
            # Use async context manager for proper session management
            async with get_async_session() as session:
                for listing_data in listings:
                    try:
                        processed_count += 1
                        
                        # Check if lot already exists
                        existing_query = select(Lot).where(Lot.address == listing_data.address)
                        result = await session.exec(existing_query)
                        existing_lot = result.first()
                        
                        if existing_lot:
                            # Update existing lot data
                            existing_lot.last_seen = datetime.utcnow()
                            
                            # Check for significant price changes
                            if (listing_data.price and existing_lot.price and
                                abs(existing_lot.price - listing_data.price) > existing_lot.price * 0.1):
                                
                                logger.info(
                                    f"Price change detected for {existing_lot.address}: "
                                    f"${existing_lot.price:,} -> ${listing_data.price:,}",
                                    extra={'correlation_id': correlation_id}
                                )
                                existing_lot.price = listing_data.price
                                # Re-score on significant price changes
                                await self._score_lot_safe(
                                    session, existing_lot, high_score_lots, correlation_id
                                )
                            
                            await session.commit()
                            continue
                        
                        # Create new lot
                        lot = Lot(
                            address=listing_data.address,
                            price=listing_data.price or 0,
                            acres=listing_data.acres or 0.0,
                            source_url=listing_data.source_url,
                            source_platform=listing_data.source_platform,
                            lat=listing_data.lat,
                            lon=listing_data.lon,
                            description=listing_data.description,
                            mls_id=listing_data.mls_id
                        )
                        session.add(lot)
                        await session.commit()
                        await session.refresh(lot)
                        
                        new_count += 1
                        logger.debug(f"Created new lot: {lot.address}", 
                                   extra={'correlation_id': correlation_id})
                        
                        # Score the new lot
                        await self._score_lot_safe(session, lot, high_score_lots, correlation_id)
                        
                        # Rate limiting - be respectful
                        await asyncio.sleep(2)
                        
                    except Exception as e:
                        logger.error(
                            f"Error processing listing {listing_data.address}: {e}",
                            extra={'correlation_id': correlation_id}
                        )
                        await session.rollback()
                        continue
            
            # Send immediate notifications for high-scoring lots
            notification_tasks = []
            for lot_with_score in high_score_lots:
                task = asyncio.create_task(
                    notification_service.send_high_score_alert(lot_with_score)
                )
                notification_tasks.append(task)
            
            if notification_tasks:
                try:
                    await asyncio.gather(*notification_tasks, return_exceptions=True)
                except Exception as e:
                    logger.error(f"Error sending notifications: {e}",
                               extra={'correlation_id': correlation_id})
            
            logger.info(
                f"Daily scraping job completed: {processed_count} processed, "
                f"{new_count} new, {len(high_score_lots)} high-scoring",
                extra={'correlation_id': correlation_id}
            )
            
        except Exception as e:
            logger.error(f"Error in daily scraping job: {e}",
                        extra={'correlation_id': correlation_id}, exc_info=True)
            raise
    
    async def daily_digest_job(self, correlation_id: str = None):
        """Daily job to send digest email with optimized queries"""
        logger.info("Starting daily digest job", extra={'correlation_id': correlation_id})
        
        try:
            from app.services.email_service import notification_service
            
            today = datetime.utcnow().date()
            
            # Use optimized query to get today's lots with scores
            async with get_async_session() as session:
                # Query lots updated today with their latest scores
                query = (
                    select(Lot)
                    .options(
                        # Use selectinload to avoid N+1 queries
                        from sqlalchemy.orm import selectinload
                        selectinload(Lot.scores),
                        selectinload(Lot.zoning_data)
                    )
                    .where(func.date(Lot.last_seen) >= today)
                )
                
                result = await session.exec(query)
                today_lots = result.all()
                
                lots_with_scores = []
                
                for lot in today_lots:
                    if lot.scores:
                        # Get latest score (already loaded)
                        latest_score = max(lot.scores, key=lambda s: s.created_at)
                        
                        lots_with_scores.append(LotWithScore(
                            **lot.dict(),
                            latest_score=latest_score,
                            zoning_data=list(lot.zoning_data)
                        ))
                
                if lots_with_scores and settings.enable_notifications:
                    await notification_service.send_daily_digest(lots_with_scores)
                    logger.info(f"Sent daily digest with {len(lots_with_scores)} lots",
                               extra={'correlation_id': correlation_id})
                else:
                    logger.info("No lots to include in daily digest",
                               extra={'correlation_id': correlation_id})
                
        except Exception as e:
            logger.error(f"Error in daily digest job: {e}",
                        extra={'correlation_id': correlation_id}, exc_info=True)
    
    async def weekly_summary_job(self, correlation_id: str = None):
        """Weekly job to send summary report with optimized analytics"""
        logger.info("Starting weekly summary job", extra={'correlation_id': correlation_id})
        
        try:
            from app.services.email_service import notification_service
            
            today = datetime.utcnow()
            week_start = today - timedelta(days=7)
            
            async with get_async_session() as session:
                # Optimized query for weekly statistics
                stats_query = (
                    select(
                        func.count(Lot.id).label('total_lots'),
                        func.count(LotScore.id).label('scored_lots'),
                        func.avg(LotScore.total_score).label('avg_score'),
                        func.sum(
                            func.cast(LotScore.total_score >= 80, int)
                        ).label('high_score_count')
                    )
                    .select_from(
                        Lot.outerjoin(
                            LotScore,
                            and_(
                                Lot.id == LotScore.lot_id,
                                LotScore.created_at >= week_start
                            )
                        )
                    )
                    .where(Lot.created_at >= week_start)
                )
                
                result = await session.exec(stats_query)
                stats = result.first()
                
                summary_data = {
                    "week_range": f"{week_start.strftime('%B %d')} - {today.strftime('%B %d, %Y')}",
                    "total_lots": stats.total_lots or 0,
                    "high_score_count": stats.high_score_count or 0,
                    "avg_score": float(stats.avg_score or 0),
                    "scored_count": stats.scored_lots or 0
                }
                
                if settings.enable_notifications and settings.enable_weekly_reports:
                    await notification_service.send_weekly_summary(summary_data)
                    logger.info(
                        f"Sent weekly summary: {summary_data['total_lots']} lots, "
                        f"{summary_data['high_score_count']} high-scoring",
                        extra={'correlation_id': correlation_id}
                    )
                
        except Exception as e:
            logger.error(f"Error in weekly summary job: {e}",
                        extra={'correlation_id': correlation_id}, exc_info=True)
    
    async def cleanup_job(self, correlation_id: str = None):
        """Weekly cleanup job with proper async operations"""
        logger.info("Starting cleanup job", extra={'correlation_id': correlation_id})
        
        try:
            from app.core.database import db_manager
            
            # Use the database manager's cleanup method
            result = await db_manager.cleanup_old_data(days_to_keep=90)
            
            if 'error' not in result:
                logger.info(
                    f"Cleanup job completed: removed {result.get('deleted_lots', 0)} old lots",
                    extra={'correlation_id': correlation_id}
                )
            else:
                logger.error(f"Cleanup job failed: {result['error']}",
                           extra={'correlation_id': correlation_id})
                
        except Exception as e:
            logger.error(f"Error in cleanup job: {e}",
                        extra={'correlation_id': correlation_id}, exc_info=True)
    
    async def health_check_job(self, correlation_id: str = None):
        """Hourly health check job with proper monitoring"""
        try:
            from app.services.arcgis_client import gis_client
            from app.core.database import db_manager
            
            # Test services with timeout
            health_checks = {}
            
            # Database health
            try:
                db_healthy = await asyncio.wait_for(
                    db_manager.health_check(), timeout=30
                )
                health_checks["database"] = "healthy" if db_healthy else "unhealthy"
            except asyncio.TimeoutError:
                health_checks["database"] = "timeout"
            except Exception as e:
                health_checks["database"] = f"error: {str(e)}"
            
            # ArcGIS health
            try:
                arcgis_healthy = await asyncio.wait_for(
                    gis_client.test_connection(), timeout=30
                )
                health_checks["arcgis"] = "healthy" if arcgis_healthy else "degraded"
            except asyncio.TimeoutError:
                health_checks["arcgis"] = "timeout"
            except Exception as e:
                health_checks["arcgis"] = f"error: {str(e)}"
            
            # Log overall health status
            unhealthy_services = [
                service for service, status in health_checks.items()
                if status not in ["healthy", "configured"]
            ]
            
            if unhealthy_services:
                logger.warning(
                    f"Health check found issues: {unhealthy_services}",
                    extra={'correlation_id': correlation_id}
                )
                
                # Send alert if too many consecutive failures
                if hasattr(self, '_consecutive_failures'):
                    self._consecutive_failures += 1
                else:
                    self._consecutive_failures = 1
                
                if (self._consecutive_failures >= settings.max_consecutive_failures and 
                    settings.alert_on_failures):
                    await self._send_health_alert(health_checks, correlation_id)
            else:
                logger.info("All services healthy", extra={'correlation_id': correlation_id})
                self._consecutive_failures = 0
                
        except Exception as e:
            logger.error(f"Error in health check job: {e}",
                        extra={'correlation_id': correlation_id})
    
    async def rescore_lots_job(self, correlation_id: str = None):
        """Re-score existing lots with optimized batch processing"""
        logger.info("Starting lot re-scoring job", extra={'correlation_id': correlation_id})
        
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=7)
            rescored_count = 0
            batch_size = 25  # Process in smaller batches
            
            async with get_async_session() as session:
                # Get lots that need re-scoring with optimized query
                subquery = (
                    select(LotScore.lot_id)
                    .where(LotScore.created_at > cutoff_date)
                    .distinct()
                ).subquery()
                
                query = (
                    select(Lot)
                    .where(~Lot.id.in_(select(subquery.c.lot_id)))
                    .limit(batch_size)
                )
                
                result = await session.exec(query)
                lots_to_rescore = result.all()
                
                high_score_lots = []
                
                for lot in lots_to_rescore:
                    try:
                        await self._score_lot_safe(session, lot, high_score_lots, correlation_id)
                        rescored_count += 1
                        
                        # Rate limiting
                        await asyncio.sleep(3)
                        
                    except Exception as e:
                        logger.error(
                            f"Error re-scoring lot {lot.id}: {e}",
                            extra={'correlation_id': correlation_id}
                        )
                        continue
                
                logger.info(
                    f"Re-scoring job completed: {rescored_count} lots re-scored, "
                    f"{len(high_score_lots)} high-scoring found",
                    extra={'correlation_id': correlation_id}
                )
                
        except Exception as e:
            logger.error(f"Error in re-scoring job: {e}",
                        extra={'correlation_id': correlation_id}, exc_info=True)
    
    async def _score_lot_safe(
        self, 
        session: AsyncSession, 
        lot: Lot, 
        high_score_lots: list,
        correlation_id: str
    ):
        """
        Helper method to score a lot safely with proper error handling and timeouts
        FIXES: Memory leaks, timeout handling, proper async operations
        """
        try:
            from app.services.arcgis_client import gis_client
            from app.services.rules_engine import rules_engine
            
            # Get or update zoning data with timeout
            existing_zoning_query = select(ZoningData).where(ZoningData.lot_id == lot.id)
            result = await session.exec(existing_zoning_query)
            existing_zoning = result.first()
            
            if not existing_zoning:
                # Get zoning data from ArcGIS with timeout
                zoning_info = None
                try:
                    if lot.lat and lot.lon:
                        zoning_info = await asyncio.wait_for(
                            gis_client.get_zoning_by_coordinates(lot.lat, lot.lon),
                            timeout=30
                        )
                    else:
                        zoning_info = await asyncio.wait_for(
                            gis_client.get_zoning_by_address(lot.address),
                            timeout=30
                        )
                    
                    if zoning_info:
                        existing_zoning = ZoningData(
                            lot_id=lot.id,
                            zoning_district=zoning_info.zoning_district,
                            overlay_district=zoning_info.overlay_district,
                            lot_area_sqft=zoning_info.lot_area_sqft,
                            parcel_id=zoning_info.parcel_id,
                            raw_response=str(zoning_info.raw_data) if zoning_info.raw_data else "{}"
                        )
                        session.add(existing_zoning)
                        await session.commit()
                        await session.refresh(existing_zoning)
                
                except asyncio.TimeoutError:
                    logger.warning(f"ArcGIS timeout for lot {lot.id}",
                                 extra={'correlation_id': correlation_id})
                except Exception as e:
                    logger.error(f"Error getting zoning for lot {lot.id}: {e}",
                               extra={'correlation_id': correlation_id})
            
            # Score the lot
            scoring_result = await rules_engine.evaluate_lot(lot, existing_zoning)
            
            # Save score
            lot_score = LotScore(
                lot_id=lot.id,
                total_score=scoring_result.total_score,
                status=scoring_result.status,
                zoning_score=scoring_result.individual_scores.get('zoning', 0),
                price_score=scoring_result.individual_scores.get('budget', 0),
                size_score=scoring_result.individual_scores.get('size', 0),
                location_score=scoring_result.individual_scores.get('location', 0),
                va_loan_eligible=scoring_result.va_loan_eligible,
                tiny_house_eligible=scoring_result.tiny_house_eligible,
                passed_checks=scoring_result.passed_checks,
                failed_checks=scoring_result.failed_checks,
                warnings=scoring_result.warnings,
                estimated_total_cost=scoring_result.estimated_total_cost,
                estimated_build_cost=scoring_result.estimated_build_cost
            )
            session.add(lot_score)
            await session.commit()
            await session.refresh(lot_score)
            
            # Check if high-scoring for immediate notification
            if (scoring_result.total_score >= 80 and 
                scoring_result.status == ScoreStatus.PASSED):
                lot_with_score = LotWithScore(
                    **lot.dict(),
                    latest_score=lot_score,
                    zoning_data=[existing_zoning] if existing_zoning else []
                )
                high_score_lots.append(lot_with_score)
            
        except Exception as e:
            logger.error(f"Error scoring lot {lot.id}: {e}",
                        extra={'correlation_id': correlation_id})
            await session.rollback()
    
    async def _send_job_failure_alert(self, job_name: str, error_msg: str, correlation_id: str):
        """Send alert email for job failures"""
        try:
            from app.services.email_service import notification_service
            
            if notification_service._can_send_email():
                # This would need to be implemented in the email service
                logger.warning(f"Job failure alert would be sent for {job_name}",
                             extra={'correlation_id': correlation_id})
        except Exception as e:
            logger.error(f"Failed to send job failure alert: {e}",
                        extra={'correlation_id': correlation_id})
    
    async def _send_health_alert(self, health_checks: Dict[str, str], correlation_id: str):
        """Send health alert for consecutive failures"""
        try:
            from app.services.email_service import notification_service
            
            if notification_service._can_send_email():
                logger.warning(f"Health alert would be sent: {health_checks}",
                             extra={'correlation_id': correlation_id})
        except Exception as e:
            logger.error(f"Failed to send health alert: {e}",
                        extra={'correlation_id': correlation_id})
    
    def get_job_status(self) -> dict:
        """Get status of all scheduled jobs"""
        if not self.is_running:
            return {"scheduler_running": False, "jobs": []}
        
        jobs = []
        for job in self.scheduler.get_jobs():
            jobs.append({
                "id": job.id,
                "name": job.name,
                "next_run": job.next_run_time.isoformat() if job.next_run_time else None,
                "trigger": str(job.trigger),
                "max_instances": job.max_instances,
                "coalesce": job.coalesce
            })
        
        return {
            "scheduler_running": True,
            "job_count": len(jobs),
            "jobs": jobs
        }


# Global scheduler instance
job_scheduler = JobScheduler()