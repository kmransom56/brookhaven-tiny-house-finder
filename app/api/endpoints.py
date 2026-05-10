"""
FastAPI endpoints with security fixes, performance improvements, and proper error handling
"""
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlmodel import select, and_, desc, func, text
from typing import List, Optional, Dict
import logging
from datetime import datetime, timedelta
import time
import asyncio

from app.core.database import get_session_dependency
from app.models import (
    Lot, LotCreate, LotUpdate, LotRead, LotWithScore, LotWithZoning,
    ZoningData, LotScore, ScoreReport, ScoreStatus
)
from app.api.validators import (
    AddressScoreRequest, CoordinateScoreRequest, LotQueryParams,
    ScrapingJobRequest, TestEmailRequest, HealthCheckResponse, ErrorResponse
)
from app.services.arcgis_client import gis_client
from app.services.rules_engine import rules_engine
from app.services.email_service import notification_service
from app.scrapers.listings_scraper import scraping_service

# Import bungalow court endpoints
from app.api.bungalow_endpoints import router as bungalow_router
from app.api.project_tracker import router as project_router

logger = logging.getLogger(__name__)

router = APIRouter()

# Include sub-routers
router.include_router(bungalow_router)
router.include_router(project_router)


def get_correlation_id(request: Request) -> str:
    """Get correlation ID from request"""
    return getattr(request.state, 'correlation_id', 'N/A')


@router.get("/health", response_model=HealthCheckResponse, tags=["Health"])
async def health_check(request: Request):
    """Basic health check endpoint with proper error handling"""
    correlation_id = get_correlation_id(request)
    
    try:
        # Test database connection
        from app.core.database import db_manager
        db_healthy = await db_manager.health_check()
        
        # Test ArcGIS connection with timeout
        try:
            arcgis_healthy = await asyncio.wait_for(
                gis_client.test_connection(), timeout=10
            )
        except asyncio.TimeoutError:
            logger.warning(f"ArcGIS health check timed out", extra={'correlation_id': correlation_id})
            arcgis_healthy = False
        
        return HealthCheckResponse(
            status="healthy" if db_healthy and arcgis_healthy else "degraded",
            timestamp=time.time(),
            correlation_id=correlation_id,
            services={
                "database": "healthy" if db_healthy else "unhealthy",
                "arcgis": "healthy" if arcgis_healthy else "degraded",
                "email": "configured" if notification_service._can_send_email() else "not_configured"
            },
            version="1.0.0"
        )
    except Exception as e:
        logger.error(f"Health check failed: {e}", extra={'correlation_id': correlation_id})
        raise HTTPException(status_code=503, detail="Service unhealthy")


@router.get("/health/detailed", tags=["Health"])
async def detailed_health_check(request: Request):
    """Detailed health check with component status and metrics"""
    correlation_id = get_correlation_id(request)
    
    health_status = {
        "status": "healthy",
        "timestamp": time.time(),
        "correlation_id": correlation_id,
        "services": {},
        "metrics": {}
    }
    
    try:
        # Database health and metrics
        from app.core.database import db_manager
        
        start_time = time.time()
        db_healthy = await db_manager.health_check()
        db_response_time = (time.time() - start_time) * 1000
        
        if db_healthy:
            db_stats = await db_manager.get_stats()
            health_status["services"]["database"] = {
                "status": "healthy",
                "response_time_ms": db_response_time,
                "stats": db_stats
            }
        else:
            health_status["services"]["database"] = {
                "status": "unhealthy",
                "response_time_ms": db_response_time
            }
            health_status["status"] = "degraded"
        
        # ArcGIS health
        try:
            start_time = time.time()
            arcgis_healthy = await asyncio.wait_for(
                gis_client.test_connection(), timeout=15
            )
            arcgis_response_time = (time.time() - start_time) * 1000
            
            health_status["services"]["arcgis"] = {
                "status": "healthy" if arcgis_healthy else "degraded",
                "response_time_ms": arcgis_response_time,
                "circuit_breaker_state": gis_client.circuit_breaker.state,
                "failure_count": gis_client.circuit_breaker.failure_count
            }
            
            if not arcgis_healthy and health_status["status"] == "healthy":
                health_status["status"] = "degraded"
                
        except asyncio.TimeoutError:
            health_status["services"]["arcgis"] = {
                "status": "timeout",
                "circuit_breaker_state": gis_client.circuit_breaker.state
            }
            if health_status["status"] == "healthy":
                health_status["status"] = "degraded"
        except Exception as e:
            health_status["services"]["arcgis"] = {
                "status": "error",
                "error": str(e)
            }
            if health_status["status"] == "healthy":
                health_status["status"] = "degraded"
        
        # Job scheduler health
        from app.jobs.scheduler import job_scheduler
        scheduler_status = job_scheduler.get_job_status()
        health_status["services"]["scheduler"] = {
            "status": "running" if scheduler_status.get("scheduler_running") else "stopped",
            "jobs": len(scheduler_status.get("jobs", [])),
            "details": scheduler_status
        }
        
        # Email service health
        health_status["services"]["email"] = {
            "status": "configured" if notification_service._can_send_email() else "not_configured"
        }
        
        # Return appropriate HTTP status
        if health_status["status"] == "healthy":
            return health_status
        else:
            return JSONResponse(
                status_code=503 if health_status["status"] == "unhealthy" else 200,
                content=health_status
            )
        
    except Exception as e:
        logger.error(f"Detailed health check failed: {e}", extra={'correlation_id': correlation_id})
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "error": str(e),
                "correlation_id": correlation_id,
                "timestamp": time.time()
            }
        )


@router.post("/lots/score-address", response_model=LotWithScore, tags=["Scoring"])
async def score_lot_by_address(
    request: AddressScoreRequest,
    background_tasks: BackgroundTasks,
    http_request: Request,
    session: AsyncSession = Depends(get_session_dependency)
):
    """
    Score a lot by address with comprehensive input validation
    FIXES: Input validation, async database operations, proper error handling
    """
    correlation_id = get_correlation_id(http_request)
    
    try:
        logger.info(f"Scoring lot by address: {request.address}", extra={'correlation_id': correlation_id})
        
        # Create lot record
        lot = Lot(
            address=request.address,
            price=request.price,
            acres=request.acres,
            source_url=request.source_url,
            source_platform="manual",
            lat=None,
            lon=None
        )
        
        session.add(lot)
        await session.commit()
        await session.refresh(lot)
        
        logger.info(f"Created lot record {lot.id} for manual scoring", extra={'correlation_id': correlation_id})
        
        # Get zoning data with timeout
        zoning_data = None
        try:
            zoning_info = await asyncio.wait_for(
                gis_client.get_zoning_by_address(request.address),
                timeout=30
            )
            
            if zoning_info:
                zoning_data = ZoningData(
                    lot_id=lot.id,
                    zoning_district=zoning_info.zoning_district,
                    overlay_district=zoning_info.overlay_district,
                    lot_area_sqft=zoning_info.lot_area_sqft,
                    parcel_id=zoning_info.parcel_id,
                    raw_response=str(zoning_info.raw_data) if zoning_info.raw_data else "{}"
                )
                session.add(zoning_data)
                await session.commit()
                await session.refresh(zoning_data)
                
                logger.info(f"Retrieved zoning data: {zoning_info.zoning_district}", 
                          extra={'correlation_id': correlation_id})
        
        except asyncio.TimeoutError:
            logger.warning(f"ArcGIS query timed out for address: {request.address}",
                         extra={'correlation_id': correlation_id})
        except Exception as e:
            logger.error(f"Error getting zoning data: {e}", extra={'correlation_id': correlation_id})
        
        # Score the lot
        scoring_result = await rules_engine.evaluate_lot(lot, zoning_data)
        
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
        
        logger.info(f"Scored lot {lot.id}: {scoring_result.total_score:.1f}",
                   extra={'correlation_id': correlation_id})
        
        # Prepare response
        lot_with_score = LotWithScore(
            **lot.dict(),
            latest_score=lot_score,
            zoning_data=[zoning_data] if zoning_data else []
        )
        
        # Send notification if high-scoring
        if (scoring_result.total_score >= 80 and 
            scoring_result.status == ScoreStatus.PASSED):
            background_tasks.add_task(
                notification_service.send_high_score_alert, 
                lot_with_score
            )
        
        return lot_with_score
        
    except Exception as e:
        logger.error(f"Error scoring lot by address: {e}", 
                    extra={'correlation_id': correlation_id}, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": "Failed to score lot by address",
                "correlation_id": correlation_id
            }
        )


@router.post("/lots/score-coordinates", response_model=LotWithScore, tags=["Scoring"])
async def score_lot_by_coordinates(
    request: CoordinateScoreRequest,
    background_tasks: BackgroundTasks,
    http_request: Request,
    session: AsyncSession = Depends(get_session_dependency)
):
    """Score a lot by coordinates with validation and proper async handling"""
    correlation_id = get_correlation_id(http_request)
    
    try:
        logger.info(f"Scoring lot by coordinates: {request.lat}, {request.lon}",
                   extra={'correlation_id': correlation_id})
        
        # Reverse geocode to get address if not provided
        address = request.address
        if not address or address == "Unknown Address":
            try:
                from geopy.geocoders import Nominatim
                import functools
                from app.core.config import settings as app_settings
                geolocator = Nominatim(user_agent=app_settings.user_agent, timeout=10)
                loop = asyncio.get_event_loop()
                location = await loop.run_in_executor(
                    None,
                    functools.partial(geolocator.reverse, f"{request.lat}, {request.lon}")
                )
                if location and location.address:
                    address = location.address
            except Exception as e:
                logger.warning(f"Reverse geocoding failed: {e}",
                             extra={'correlation_id': correlation_id})
        
        # Create lot record
        lot = Lot(
            address=address,
            price=request.price,
            acres=request.acres,
            source_url=request.source_url,
            source_platform="manual",
            lat=request.lat,
            lon=request.lon
        )
        
        session.add(lot)
        await session.commit()
        await session.refresh(lot)
        
        # Get zoning data with timeout
        zoning_data = None
        try:
            zoning_info = await asyncio.wait_for(
                gis_client.get_zoning_by_coordinates(request.lat, request.lon),
                timeout=30
            )
            
            if zoning_info:
                zoning_data = ZoningData(
                    lot_id=lot.id,
                    zoning_district=zoning_info.zoning_district,
                    overlay_district=zoning_info.overlay_district,
                    lot_area_sqft=zoning_info.lot_area_sqft,
                    parcel_id=zoning_info.parcel_id,
                    raw_response=str(zoning_info.raw_data) if zoning_info.raw_data else "{}"
                )
                session.add(zoning_data)
                await session.commit()
                await session.refresh(zoning_data)
        
        except asyncio.TimeoutError:
            logger.warning(f"ArcGIS query timed out for coordinates",
                         extra={'correlation_id': correlation_id})
        except Exception as e:
            logger.error(f"Error getting zoning data: {e}", extra={'correlation_id': correlation_id})
        
        # Score the lot
        scoring_result = await rules_engine.evaluate_lot(lot, zoning_data)
        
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
        
        # Prepare response
        lot_with_score = LotWithScore(
            **lot.dict(),
            latest_score=lot_score,
            zoning_data=[zoning_data] if zoning_data else []
        )
        
        # Send notification if high-scoring
        if scoring_result.total_score >= 80:
            background_tasks.add_task(
                notification_service.send_high_score_alert, 
                lot_with_score
            )
        
        return lot_with_score
        
    except Exception as e:
        logger.error(f"Error scoring lot by coordinates: {e}",
                    extra={'correlation_id': correlation_id}, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": "Failed to score lot by coordinates",
                "correlation_id": correlation_id
            }
        )


@router.get("/lots", response_model=List[LotWithScore], tags=["Lots"])
async def get_lots(
    query_params: LotQueryParams = Depends(),
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency)
):
    """
    Get lots with filtering and proper JOIN queries to avoid N+1 problem
    FIXES: N+1 query problems by using proper JOINs and selectinload
    """
    correlation_id = get_correlation_id(http_request)
    
    try:
        # Build query with proper joins to avoid N+1 problem
        query = (
            select(Lot)
            .options(
                selectinload(Lot.zoning_data),
                selectinload(Lot.scores)
            )
        )
        
        # Apply filters
        filters = []
        
        if query_params.max_price:
            filters.append(Lot.price <= query_params.max_price)
        
        if query_params.min_acres:
            filters.append(Lot.acres >= query_params.min_acres)
            
        if query_params.max_acres:
            filters.append(Lot.acres <= query_params.max_acres)
        
        if filters:
            query = query.where(and_(*filters))
        
        # Apply pagination
        query = query.offset(query_params.offset).limit(query_params.limit)
        
        # Execute query
        result = await session.execute(query)
        lots = result.all()
        
        # Prepare response with scores
        lots_with_scores = []
        
        for lot in lots:
            # Get latest score (already loaded via selectinload)
            latest_score = None
            if lot.scores:
                latest_score = max(lot.scores, key=lambda s: s.created_at)
                
                # Apply score filters
                if query_params.min_score and latest_score.total_score < query_params.min_score:
                    continue
                
                if query_params.va_eligible_only and not latest_score.va_loan_eligible:
                    continue
                    
                if query_params.tiny_house_eligible_only and not latest_score.tiny_house_eligible:
                    continue
            
            # Apply zoning filter
            if query_params.zoning_districts:
                if not any(zd.zoning_district in query_params.zoning_districts for zd in lot.zoning_data):
                    continue
            
            lots_with_scores.append(LotWithScore(
                **lot.dict(),
                latest_score=latest_score,
                zoning_data=list(lot.zoning_data)
            ))
        
        logger.info(f"Retrieved {len(lots_with_scores)} lots with filters",
                   extra={'correlation_id': correlation_id})
        
        return lots_with_scores
        
    except Exception as e:
        logger.error(f"Error getting lots: {e}",
                    extra={'correlation_id': correlation_id}, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": "Failed to retrieve lots",
                "correlation_id": correlation_id
            }
        )


@router.get("/lots/top-scored", response_model=List[LotWithScore], tags=["Lots"])
async def get_top_scored_lots(
    limit: int = Query(20, le=100),
    min_score: float = Query(70.0, ge=0, le=100),
    http_request: Request = None,
    session: AsyncSession = Depends(get_session_dependency)
):
    """Get top-scored lots"""
    correlation_id = get_correlation_id(http_request)
    
    try:
        from sqlmodel import text as sql_text

        top_rows = (await session.execute(
            sql_text(
                "SELECT DISTINCT l.id FROM lot l "
                "JOIN lotscore ls ON l.id = ls.lot_id "
                "WHERE ls.total_score >= :min_score "
                "ORDER BY ls.total_score DESC LIMIT :lim"
            ),
            {"min_score": min_score, "lim": limit}
        )).all()

        lots_with_scores = []
        if top_rows:
            top_ids = [row[0] for row in top_rows]
            query = (
                select(Lot)
                .where(Lot.id.in_(top_ids))
                .options(
                    selectinload(Lot.scores),
                    selectinload(Lot.zoning_data)
                )
            )
            result = await session.execute(query)
            top_lots = result.scalars().all()

            for lot in top_lots:
                if lot.scores:
                    latest_score = max(lot.scores, key=lambda s: s.created_at)
                    lots_with_scores.append(LotWithScore(
                        **lot.dict(),
                        latest_score=latest_score,
                        zoning_data=list(lot.zoning_data)
                    ))

            lots_with_scores.sort(
                key=lambda x: x.latest_score.total_score if x.latest_score else 0,
                reverse=True
            )

        return lots_with_scores
        
    except Exception as e:
        logger.error(f"Error getting top-scored lots: {e}",
                    extra={'correlation_id': correlation_id}, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": "Failed to retrieve top-scored lots",
                "correlation_id": correlation_id
            }
        )


@router.get("/lots/{lot_id}", response_model=LotWithScore, tags=["Lots"])
async def get_lot_with_score(
    lot_id: int,
    http_request: Request,
    session: AsyncSession = Depends(get_session_dependency)
):
    """Get a specific lot with optimized query"""
    correlation_id = get_correlation_id(http_request)
    
    try:
        query = (
            select(Lot)
            .options(
                selectinload(Lot.zoning_data),
                selectinload(Lot.scores)
            )
            .where(Lot.id == lot_id)
        )
        
        result = await session.execute(query)
        lot = result.scalars().first()
        
        if not lot:
            raise HTTPException(status_code=404, detail="Lot not found")
        
        latest_score = None
        if lot.scores:
            latest_score = max(lot.scores, key=lambda s: s.created_at)
        
        return LotWithScore(
            **lot.dict(),
            latest_score=latest_score,
            zoning_data=list(lot.zoning_data)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting lot {lot_id}: {e}",
                    extra={'correlation_id': correlation_id}, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": f"Failed to retrieve lot {lot_id}",
                "correlation_id": correlation_id
            }
        )


@router.get("/report/summary", response_model=ScoreReport, tags=["Reports"])
async def get_score_summary(
    http_request: Request,
    session: AsyncSession = Depends(get_session_dependency)
):
    """Get scoring summary with optimized queries"""
    correlation_id = get_correlation_id(http_request)
    
    try:
        from sqlmodel import text as sql_text

        total_lots = (await session.execute(
            sql_text("SELECT COUNT(*) FROM lot")
        )).scalar() or 0

        passed_lots = (await session.execute(
            sql_text("SELECT COUNT(*) FROM lotscore WHERE status = 'passed'")
        )).scalar() or 0

        failed_lots = (await session.execute(
            sql_text("SELECT COUNT(*) FROM lotscore WHERE status = 'failed'")
        )).scalar() or 0

        pending_lots = (await session.execute(
            sql_text("SELECT COUNT(*) FROM lotscore WHERE status = 'pending'")
        )).scalar() or 0

        avg_score = (await session.execute(
            sql_text("SELECT AVG(total_score) FROM lotscore")
        )).scalar() or 0.0

        top_lots_with_scores = []
        top_rows = (await session.execute(
            sql_text(
                "SELECT DISTINCT l.id FROM lot l "
                "JOIN lotscore ls ON l.id = ls.lot_id "
                "WHERE ls.total_score >= 70 "
                "ORDER BY ls.total_score DESC LIMIT 10"
            )
        )).all()

        if top_rows:
            top_ids = [row[0] for row in top_rows]
            top_query = (
                select(Lot)
                .where(Lot.id.in_(top_ids))
                .options(
                    selectinload(Lot.scores),
                    selectinload(Lot.zoning_data)
                )
            )
            top_result = await session.execute(top_query)
            top_lots = top_result.scalars().all()

            for lot in top_lots:
                if lot.scores:
                    latest_score = max(lot.scores, key=lambda s: s.created_at)
                    top_lots_with_scores.append(LotWithScore(
                        **lot.dict(),
                        latest_score=latest_score,
                        zoning_data=list(lot.zoning_data)
                    ))

            top_lots_with_scores.sort(
                key=lambda x: x.latest_score.total_score if x.latest_score else 0,
                reverse=True
            )

        return ScoreReport(
            total_lots=total_lots,
            passed_lots=passed_lots,
            failed_lots=failed_lots,
            pending_lots=pending_lots,
            average_score=float(avg_score),
            top_lots=top_lots_with_scores
        )
        
    except Exception as e:
        logger.error(f"Error generating score summary: {e}",
                    extra={'correlation_id': correlation_id}, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": "Failed to generate score summary",
                "correlation_id": correlation_id
            }
        )


@router.post("/scraping/run", tags=["Scraping"])
async def run_scraping_job(
    request: ScrapingJobRequest,
    background_tasks: BackgroundTasks,
    http_request: Request
):
    """Manually trigger scraping job with validation"""
    correlation_id = get_correlation_id(http_request)
    
    try:
        logger.info(f"Starting manual scraping job: {request.max_pages} pages",
                   extra={'correlation_id': correlation_id})
        
        background_tasks.add_task(
            run_scraping_and_scoring,
            request.max_pages,
            request.platforms,
            correlation_id
        )
        
        return {
            "message": "Scraping job started",
            "max_pages": request.max_pages,
            "platforms": request.platforms or ["all"],
            "correlation_id": correlation_id
        }
        
    except Exception as e:
        logger.error(f"Error starting scraping job: {e}",
                    extra={'correlation_id': correlation_id})
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": "Failed to start scraping job",
                "correlation_id": correlation_id
            }
        )


@router.post("/notifications/test", tags=["Notifications"])
async def test_email_notification(
    request: TestEmailRequest,
    background_tasks: BackgroundTasks,
    http_request: Request
):
    """Test email notification system with validation"""
    correlation_id = get_correlation_id(http_request)
    
    try:
        if not notification_service._can_send_email():
            raise HTTPException(
                status_code=400, 
                detail="Email not configured"
            )
        
        # Create test data based on email type
        if request.email_type == "weekly_summary":
            test_summary = {
                "week_range": f"Test - {datetime.now().strftime('%B %d, %Y')}",
                "total_lots": 5,
                "high_score_count": 2,
                "avg_score": 75.5,
                "correlation_id": correlation_id
            }
            background_tasks.add_task(
                notification_service.send_weekly_summary, 
                test_summary
            )
        
        return {
            "message": f"Test {request.email_type} email queued for sending",
            "correlation_id": correlation_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error sending test notification: {e}",
                    extra={'correlation_id': correlation_id})
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "message": "Failed to send test notification",
                "correlation_id": correlation_id
            }
        )


async def run_scraping_and_scoring(
    max_pages: int = 3,
    platforms: Optional[List[str]] = None,
    correlation_id: str = "background"
):
    """
    Background task to run scraping and scoring with proper session management
    FIXES: Memory leaks in background jobs with proper session management
    """
    try:
        logger.info(f"Starting scraping and scoring job",
                   extra={'correlation_id': correlation_id})
        
        # Scrape listings
        search_params = {
            "location": "Brookhaven_GA",
            "max_pages": max_pages,
            "platforms": platforms
        }
        
        listings = await scraping_service.scrape_all_platforms(search_params)
        logger.info(f"Found {len(listings)} new listings",
                   extra={'correlation_id': correlation_id})
        
        # Process listings with proper async session management
        high_score_lots = []
        processed_count = 0
        
        from app.core.database import get_async_session
        
        async with get_async_session() as session:
            for listing_data in listings:
                try:
                    # Check if lot already exists
                    existing_query = select(Lot).where(Lot.address == listing_data.address)
                    result = await session.execute(existing_query)
                    existing_lot = result.first()
                    
                    if existing_lot:
                        # Update last seen
                        existing_lot.last_seen = datetime.utcnow()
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
                    
                    # Score the lot
                    await score_lot_background(session, lot, high_score_lots, correlation_id)
                    processed_count += 1
                    
                    # Add delay to be respectful
                    await asyncio.sleep(1)
                    
                except Exception as e:
                    logger.error(f"Error processing listing: {e}",
                               extra={'correlation_id': correlation_id})
                    await session.rollback()
        
        # Send notifications for high-scoring lots
        for lot_with_score in high_score_lots:
            try:
                await notification_service.send_high_score_alert(lot_with_score)
            except Exception as e:
                logger.error(f"Failed to send high-score alert: {e}",
                           extra={'correlation_id': correlation_id})
        
        logger.info(
            f"Scraping job completed: {processed_count} lots processed, {len(high_score_lots)} high-scoring",
            extra={'correlation_id': correlation_id}
        )
        
    except Exception as e:
        logger.error(f"Error in scraping and scoring job: {e}",
                    extra={'correlation_id': correlation_id}, exc_info=True)


async def score_lot_background(
    session: AsyncSession, 
    lot: Lot, 
    high_score_lots: list,
    correlation_id: str
):
    """Helper to score a lot in background job"""
    try:
        # Get zoning data with timeout
        zoning_data = None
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
                from app.core.config import settings as app_settings
                allowed = [z.upper() for z in app_settings.allowed_zoning]
                if zoning_info.zoning_district.upper() not in allowed:
                    logger.info(
                        f"Skipping lot {lot.id}: zone {zoning_info.zoning_district} not in {allowed}",
                        extra={'correlation_id': correlation_id}
                    )
                    await session.delete(lot)
                    await session.commit()
                    return

                zoning_data = ZoningData(
                    lot_id=lot.id,
                    zoning_district=zoning_info.zoning_district,
                    overlay_district=zoning_info.overlay_district,
                    lot_area_sqft=zoning_info.lot_area_sqft,
                    parcel_id=zoning_info.parcel_id,
                    raw_response=str(zoning_info.raw_data) if zoning_info.raw_data else "{}"
                )
                session.add(zoning_data)
                await session.commit()
                await session.refresh(zoning_data)
        
        except asyncio.TimeoutError:
            logger.warning(f"ArcGIS query timed out for lot {lot.id}",
                         extra={'correlation_id': correlation_id})
        
        # Score the lot
        scoring_result = await rules_engine.evaluate_lot(lot, zoning_data)
        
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
        
        # Check if high-scoring for notifications
        if (scoring_result.total_score >= 80 and 
            scoring_result.status == ScoreStatus.PASSED):
            lot_with_score = LotWithScore(
                **lot.dict(),
                latest_score=lot_score,
                zoning_data=[zoning_data] if zoning_data else []
            )
            high_score_lots.append(lot_with_score)
        
    except Exception as e:
        logger.error(f"Error scoring lot {lot.id}: {e}",
                    extra={'correlation_id': correlation_id})