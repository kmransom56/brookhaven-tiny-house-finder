"""
Database configuration and connection management with performance fixes
"""

import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlmodel import Session, SQLModel, create_engine, text

from app.core.config import settings

logger = logging.getLogger(__name__)

# Build engine kwargs; SQLite doesn't support connection pooling params
_engine_kwargs = dict(
    echo=settings.debug,
    future=True,
)
if "sqlite" in settings.database_url:
    _engine_kwargs["connect_args"] = {
        "check_same_thread": False,
        "timeout": settings.database_query_timeout,
        "isolation_level": None,
    }
else:
    _engine_kwargs.update(
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout,
        pool_recycle=settings.database_pool_recycle,
        pool_pre_ping=True,
    )

engine = create_async_engine(settings.database_url, **_engine_kwargs)

# Create async session maker
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=True,
    autocommit=False,
)


async def create_db_and_tables():
    """Create database tables with proper error handling"""
    try:
        # Import all models to ensure they're registered with SQLModel.metadata
        # before create_all() runs below. Required for its side effect, not the names.
        from app.models import Lot, LotScore, ZoningData  # noqa: F401

        async with engine.begin() as conn:
            # Create all tables
            await conn.run_sync(SQLModel.metadata.create_all)
            await conn.run_sync(_ensure_lot_schema_columns)

            # Create performance indexes (one statement at a time for aiosqlite)
            for idx_stmt in [
                "CREATE INDEX IF NOT EXISTS idx_lot_address ON lot(address)",
                "CREATE INDEX IF NOT EXISTS idx_lot_price ON lot(price)",
                "CREATE INDEX IF NOT EXISTS idx_lot_last_seen ON lot(last_seen)",
                "CREATE INDEX IF NOT EXISTS idx_lot_created_at ON lot(created_at)",
                "CREATE INDEX IF NOT EXISTS idx_lot_lat_lon ON lot(lat, lon)",
                "CREATE INDEX IF NOT EXISTS idx_lot_parcel_id ON lot(parcel_id)",
                "CREATE INDEX IF NOT EXISTS idx_zoning_lot_id ON zoningdata(lot_id)",
                "CREATE INDEX IF NOT EXISTS idx_zoning_district ON zoningdata(zoning_district)",
                "CREATE INDEX IF NOT EXISTS idx_zoning_parcel_id ON zoningdata(parcel_id)",
                "CREATE INDEX IF NOT EXISTS idx_score_lot_id ON lotscore(lot_id)",
                "CREATE INDEX IF NOT EXISTS idx_score_total_score ON lotscore(total_score)",
                "CREATE INDEX IF NOT EXISTS idx_score_status ON lotscore(status)",
                "CREATE INDEX IF NOT EXISTS idx_score_created_at ON lotscore(created_at)",
                "CREATE INDEX IF NOT EXISTS idx_score_va_eligible ON lotscore(va_loan_eligible)",
                "CREATE INDEX IF NOT EXISTS idx_score_tiny_eligible "
                "ON lotscore(tiny_house_eligible)",
            ]:
                await conn.execute(text(idx_stmt))

        logger.info("Database tables and indexes created successfully")

    except Exception as e:
        logger.error(f"Error creating database tables: {e}")
        raise


@asynccontextmanager
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Get async database session with proper error handling and cleanup
    FIXES: Session management context issues
    """
    session = AsyncSessionLocal()
    try:
        yield session
        await session.commit()
    except Exception as e:
        await session.rollback()
        logger.error(f"Database session error: {e}")
        raise
    finally:
        await session.close()


async def get_session_dependency() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency for getting database sessions"""
    async with get_async_session() as session:
        yield session


# Synchronous session for background tasks that need it
# Keep sync engine for compatibility with some background tasks
sync_engine = create_engine(
    settings.database_url.replace("+aiosqlite", ""),  # Remove async driver
    echo=settings.debug,
    connect_args=(
        {"check_same_thread": False} if "sqlite" in settings.database_url else {}
    ),
    pool_pre_ping=True,
)


def get_sync_session():
    """Get synchronous database session for background jobs"""
    with Session(sync_engine) as session:
        try:
            yield session
        except Exception as e:
            session.rollback()
            logger.error(f"Sync database session error: {e}")
            raise
        finally:
            session.close()


class DatabaseManager:
    """Database manager with health monitoring and connection management"""

    def __init__(self):
        self.engine = engine
        self.async_session_maker = AsyncSessionLocal

    async def health_check(self) -> bool:
        """Check database connectivity"""
        try:
            async with get_async_session() as session:
                from sqlmodel import text

                result = await session.execute(text("SELECT 1"))
                return result.scalar() == 1
        except Exception as e:
            logger.error(f"Database health check failed: {e}")
            return False

    async def get_stats(self) -> dict:
        """Get database statistics"""
        try:
            async with get_async_session() as session:
                from sqlmodel import text

                # Get table counts
                lot_count = await session.execute(text("SELECT COUNT(*) FROM lot"))
                score_count = await session.execute(
                    text("SELECT COUNT(*) FROM lotscore")
                )

                # Get recent activity
                recent_lots = await session.execute(
                    text(
                        """
                    SELECT COUNT(*) FROM lot
                    WHERE last_seen >= datetime('now', '-24 hours')
                """
                    )
                )

                pool = engine.pool
                pool_stats = {}
                if hasattr(pool, "size") and hasattr(pool, "checkedout"):
                    pool_stats = {
                        "engine_pool_size": pool.size(),
                        "engine_pool_checked_out": pool.checkedout(),
                    }

                return {
                    "total_lots": lot_count.scalar() or 0,
                    "total_scores": score_count.scalar() or 0,
                    "recent_lots_24h": recent_lots.scalar() or 0,
                    **pool_stats,
                }
        except Exception as e:
            logger.error(f"Error getting database stats: {e}")
            return {}

    async def cleanup_old_data(self, days_to_keep: int = 90):
        """Clean up old data to prevent database bloat"""
        try:
            async with get_async_session() as session:
                from datetime import datetime, timedelta

                from sqlmodel import text

                cutoff_date = datetime.utcnow() - timedelta(days=days_to_keep)

                # Clean up old lots that haven't been seen recently
                result = await session.execute(
                    text(
                        """
                    DELETE FROM lot
                    WHERE last_seen < :cutoff_date
                    AND created_at < :cutoff_date
                """
                    ),
                    {"cutoff_date": cutoff_date},
                )

                deleted_count = result.rowcount
                logger.info(f"Cleaned up {deleted_count} old lot records")

                return {"deleted_lots": deleted_count}

        except Exception as e:
            logger.error(f"Error cleaning up old data: {e}")
            return {"error": str(e)}


# Global database manager instance
db_manager = DatabaseManager()


def _ensure_lot_schema_columns(connection):
    """Add new Lot columns for existing SQLite databases."""
    if "sqlite" not in settings.database_url:
        return
    columns = {
        "source_urls": "TEXT",
        "parcel_id": "TEXT",
        "city": "TEXT",
        "county": "TEXT",
        "state": "TEXT",
        "zip_code": "TEXT",
        "is_tax_sale": "BOOLEAN DEFAULT 0",
        "is_county_owned": "BOOLEAN DEFAULT 0",
    }
    existing = {
        row[1] for row in connection.execute(text("PRAGMA table_info(lot)")).fetchall()
    }
    for name, col_type in columns.items():
        if name not in existing:
            connection.execute(text(f"ALTER TABLE lot ADD COLUMN {name} {col_type}"))

    if "source_urls" in existing or "source_urls" in columns:
        connection.execute(
            text("UPDATE lot SET source_urls = '[]' WHERE source_urls IS NULL")
        )
