"""
Main FastAPI application for Tiny House Lot Finder with security and performance fixes
"""

import asyncio
import logging
import sys
import uuid
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Depends
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
import os
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
import uvicorn
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
import time

from app.core.config import settings
from app.core.database import create_db_and_tables
from app.api.endpoints import router
from app.jobs.scheduler import job_scheduler


# Configure structured logging with correlation IDs
class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Middleware to add correlation ID to each request for tracing"""

    async def dispatch(self, request: Request, call_next):
        # Generate or extract correlation ID
        correlation_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))

        # Add to request state
        request.state.correlation_id = correlation_id

        # Add to response headers
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation_id

        return response


# Custom logging formatter with correlation ID
class CorrelationFormatter(logging.Formatter):
    """Custom formatter to include correlation ID in logs"""

    def format(self, record):
        # Try to get correlation ID from current request context
        correlation_id = getattr(record, "correlation_id", "N/A")
        record.correlation_id = correlation_id
        return super().format(record)


# Configure logging with correlation ID support
_log_fmt = "%(asctime)s - %(name)s - %(levelname)s - [%(correlation_id)s] - %(message)s"
_formatter = CorrelationFormatter(_log_fmt)
_stream_handler = logging.StreamHandler(sys.stdout)
_stream_handler.setFormatter(_formatter)
_file_handler = logging.FileHandler("tiny_house_finder.log")
_file_handler.setFormatter(_formatter)

logging.basicConfig(
    level=logging.INFO,
    handlers=[_stream_handler, _file_handler],
)

logger = logging.getLogger(__name__)

# Rate limiting with better configuration
limiter = Limiter(key_func=get_remote_address, default_limits=["100/hour", "20/minute"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager with proper error handling"""
    # Startup
    logger.info("Starting Tiny House Lot Finder application")

    try:
        # Initialize database
        await create_db_and_tables()
        logger.info("Database initialized")

        # Start job scheduler
        job_scheduler.start()
        logger.info("Job scheduler started")

        # Health check on startup
        from app.services.arcgis_client import gis_client

        arcgis_healthy = await asyncio.wait_for(
            gis_client.test_connection(), timeout=3.0
        )
        logger.info(
            f"ArcGIS service health check: {'PASS' if arcgis_healthy else 'FAIL'}"
        )

        yield

    except Exception as e:
        logger.error(f"Failed to start application: {e}")
        raise
    finally:
        # Shutdown
        logger.info("Shutting down application")
        try:
            job_scheduler.stop()
            logger.info("Job scheduler stopped")
        except Exception as e:
            logger.error(f"Error during shutdown: {e}")


# Create FastAPI application
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Automated system for finding and scoring tiny house lots in Brookhaven, GA",
    lifespan=lifespan,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
)

# Mount static files
static_path = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_path):
    app.mount("/static", StaticFiles(directory=static_path), name="static")

# Add correlation ID middleware first
app.add_middleware(CorrelationIdMiddleware)

# Add rate limiting
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# SECURITY FIX: Proper CORS configuration instead of wildcard
# Only allow specific origins in production
if settings.debug:
    # Development: Allow localhost
    allowed_origins = [
        "http://localhost:3000",
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8000",
    ]
else:
    # Production: Only allow specific domains
    allowed_origins = settings.allowed_origins or []

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,  # Changed to False for security
    allow_methods=["GET", "POST", "PUT", "DELETE"],  # Specific methods only
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Correlation-ID",
    ],  # Specific headers only
    expose_headers=["X-Correlation-ID"],
)

# Trusted host middleware for production
if not settings.debug:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.allowed_hosts or ["localhost", "127.0.0.1"],
    )


# Security headers middleware
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to all responses"""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)

        # Add security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        if not settings.debug:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )

        return response


app.add_middleware(SecurityHeadersMiddleware)

# Include API routes
app.include_router(router, prefix="/api/v1")


@app.get("/")
@limiter.limit("30/minute")
async def root(request: Request):
    """Serve the main frontend application"""
    static_path = os.path.join(os.path.dirname(__file__), "static", "index.html")
    if os.path.exists(static_path):
        with open(static_path, "r", encoding="utf-8") as f:
            html_content = f.read()
        return HTMLResponse(content=html_content)
    else:
        # Fallback to API info if no frontend
        return {
            "app": settings.app_name,
            "version": settings.app_version,
            "status": "running",
            "docs": "/docs" if settings.debug else "disabled",
            "api": "/api/v1",
            "correlation_id": getattr(request.state, "correlation_id", "N/A"),
            "timestamp": time.time(),
            "frontend": "Frontend not found - static files not available",
        }


@app.get("/status")
@limiter.limit("60/minute")
async def status(request: Request):
    """Application status endpoint with comprehensive health checks"""
    from app.core.database import get_async_session
    from sqlmodel import text
    from app.models import Lot
    from app.services.arcgis_client import gis_client

    correlation_id = getattr(request.state, "correlation_id", "N/A")

    try:
        health_checks = {}
        overall_status = "healthy"

        # Database health check
        try:
            async with get_async_session() as session:
                # Test basic connectivity
                await session.execute(text("SELECT 1"))

                # Get some basic stats
                lot_count_result = await session.execute(
                    text("SELECT COUNT(*) FROM lot")
                )
                lot_count = lot_count_result.scalar() or 0

                health_checks["database"] = {
                    "status": "healthy",
                    "total_lots": lot_count,
                    "response_time_ms": None,  # Could add timing here
                }
        except Exception as e:
            logger.error(
                f"Database health check failed: {e}",
                extra={"correlation_id": correlation_id},
            )
            health_checks["database"] = {
                "status": "unhealthy",
                "error": str(e),
                "total_lots": 0,
            }
            overall_status = "degraded"

        # ArcGIS service health check
        try:
            start_time = time.time()
            arcgis_healthy = await asyncio.wait_for(
                gis_client.test_connection(), timeout=3.0
            )
            response_time = (time.time() - start_time) * 1000

            health_checks["arcgis"] = {
                "status": "healthy" if arcgis_healthy else "degraded",
                "response_time_ms": response_time,
                "circuit_breaker_state": gis_client.circuit_breaker.state,
            }

            if not arcgis_healthy and overall_status == "healthy":
                overall_status = "degraded"

        except Exception as e:
            logger.error(
                f"ArcGIS health check failed: {e}",
                extra={"correlation_id": correlation_id},
            )
            health_checks["arcgis"] = {
                "status": "unhealthy",
                "error": str(e),
                "circuit_breaker_state": getattr(
                    gis_client.circuit_breaker, "state", "UNKNOWN"
                ),
            }
            if overall_status == "healthy":
                overall_status = "degraded"

        # Email service health check
        from app.services.email_service import notification_service

        email_configured = notification_service._can_send_email()
        health_checks["email"] = {
            "status": "configured" if email_configured else "not_configured"
        }

        # Job scheduler health check
        scheduler_status = job_scheduler.get_job_status()
        health_checks["scheduler"] = {
            "status": (
                "running" if scheduler_status.get("scheduler_running") else "stopped"
            ),
            "jobs": len(scheduler_status.get("jobs", [])),
            "details": scheduler_status,
        }

        # Response
        status_response = {
            "status": overall_status,
            "timestamp": time.time(),
            "correlation_id": correlation_id,
            "services": health_checks,
            "version": settings.app_version,
        }

        # Return appropriate HTTP status code
        if overall_status == "healthy":
            return status_response
        else:
            return JSONResponse(
                status_code=503 if overall_status == "unhealthy" else 200,
                content=status_response,
            )

    except Exception as e:
        logger.error(
            f"Status check failed: {e}", extra={"correlation_id": correlation_id}
        )
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "error": str(e) if settings.debug else "Internal server error",
                "correlation_id": correlation_id,
                "timestamp": time.time(),
            },
        )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """
    Handle HTTP exceptions with correlation ID.

    Registered on Starlette's base HTTPException (fastapi.HTTPException is
    a subclass of it) so this also covers 404s Starlette's router raises
    for unmatched routes, not just HTTPExceptions raised inside endpoints.
    """
    correlation_id = getattr(request.state, "correlation_id", "N/A")

    logger.warning(
        f"HTTP {exc.status_code}: {exc.detail} - Path: {request.url.path}",
        extra={"correlation_id": correlation_id},
    )

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": exc.detail,
            "status_code": exc.status_code,
            "correlation_id": correlation_id,
            "timestamp": time.time(),
        },
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler with correlation ID and security"""
    correlation_id = getattr(request.state, "correlation_id", "N/A")

    logger.error(
        f"Unhandled exception: {exc}",
        exc_info=True,
        extra={"correlation_id": correlation_id},
    )

    # Don't expose internal errors in production
    error_detail = str(exc) if settings.debug else "An unexpected error occurred"

    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "detail": error_detail,
            "correlation_id": correlation_id,
            "timestamp": time.time(),
        },
    )


# Rate limit exceeded handler
@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    """Handle rate limit exceeded"""
    correlation_id = getattr(request.state, "correlation_id", "N/A")

    logger.warning(
        f"Rate limit exceeded for {request.client.host} - Path: {request.url.path}",
        extra={"correlation_id": correlation_id},
    )

    return JSONResponse(
        status_code=429,
        content={
            "error": "Rate limit exceeded",
            "detail": f"Too many requests: {exc.detail}",
            "correlation_id": correlation_id,
            "retry_after": 60,  # seconds
        },
        headers={"Retry-After": "60"},
    )


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.debug,
        log_level="info",
        access_log=True,
    )
