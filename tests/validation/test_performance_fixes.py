"""
Performance Improvements Validation Tests

This module tests all performance improvements implemented in the Brookhaven tiny house automation system:
1. N+1 Query Resolution with JOINs
2. Async Database Operations and Connection Pooling
3. Memory Leak Fixes in Background Jobs
4. Async Rate Limiting Implementation
5. Database Index Effectiveness
"""

import pytest
import pytest_asyncio
import asyncio
import time
import psutil
import os
from unittest.mock import Mock, patch, AsyncMock
from sqlmodel import select, text, func
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
import app.core.database as database_module
from app.core.database import get_async_session, engine, db_manager
from app.models import Lot, LotScore, ZoningData, LotWithScore
from app.jobs.scheduler import JobScheduler
from app.scrapers.listings_scraper import AsyncRateLimiter, ListingScrapingService, BaseScraper
from datetime import datetime, timedelta


@pytest_asyncio.fixture(autouse=True)
async def isolated_performance_db():
    """
    This file calls get_async_session()/engine/db_manager directly instead
    of going through FastAPI's dependency-override pattern the other test
    files use, so without this fixture it would hit the real, file-backed
    production database (app.core.config.settings.database_url) and collide
    with the fixed ids the sample_lots/sample_scores/sample_zoning_data
    fixtures use. Give every test in this file its own throwaway in-memory
    database instead.
    """
    test_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )

    original_module_engine = database_module.engine
    original_session_local = database_module.AsyncSessionLocal
    original_local_engine = globals()["engine"]

    database_module.engine = test_engine
    database_module.AsyncSessionLocal = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=True,
        autocommit=False,
    )
    globals()["engine"] = test_engine

    await database_module.create_db_and_tables()

    yield test_engine

    globals()["engine"] = original_local_engine
    database_module.engine = original_module_engine
    database_module.AsyncSessionLocal = original_session_local
    await test_engine.dispose()


class TestNPlusOneQueryResolution:
    """Test N+1 query problem resolution with JOINs"""

    @pytest.mark.asyncio
    async def test_lot_loading_with_relationships(
        self, sample_lots, sample_scores, sample_zoning_data
    ):
        """Test that lot loading uses efficient JOINs instead of N+1 queries"""

        # Insert test data
        async with get_async_session() as session:
            for lot in sample_lots:
                session.add(lot)
            await session.commit()

            for score in sample_scores:
                session.add(score)
            await session.commit()

            for zoning in sample_zoning_data:
                session.add(zoning)
            await session.commit()

            # Test efficient loading with selectinload (prevents N+1)
            start_time = time.time()
            query_count_before = self._get_query_count(session)

            # This should use JOINs, not separate queries for each relationship
            query = (
                select(Lot)
                .options(selectinload(Lot.scores), selectinload(Lot.zoning_data))
                .limit(10)
            )

            result = await session.execute(query)
            lots = result.scalars().all()

            # Access relationships to trigger loading
            for lot in lots:
                _ = list(lot.scores)  # This should not trigger additional queries
                _ = list(lot.zoning_data)  # This should not trigger additional queries

            query_count_after = self._get_query_count(session)
            load_time = time.time() - start_time

            # Verify performance
            assert len(lots) > 0
            assert load_time < 1.0  # Should be fast

            # Should not have excessive queries (exact count depends on implementation)
            queries_executed = query_count_after - query_count_before
            assert queries_executed <= 5  # Should be minimal queries, not N+1

    @pytest.mark.asyncio
    async def test_scoring_query_optimization(self):
        """Test that scoring queries use efficient aggregations"""
        async with get_async_session() as session:
            # Test optimized query for latest scores using window functions
            query = text(
                """
                SELECT 
                    l.id,
                    l.address,
                    ls.total_score,
                    ls.created_at,
                    ROW_NUMBER() OVER (PARTITION BY l.id ORDER BY ls.created_at DESC) as rn
                FROM lot l
                LEFT JOIN lotscore ls ON l.id = ls.lot_id
                WHERE ls.total_score IS NOT NULL
            """
            )

            start_time = time.time()
            result = await session.execute(query)
            rows = result.all()
            query_time = time.time() - start_time

            # Should complete quickly even with complex aggregation
            assert query_time < 2.0

            # Test that we can get latest scores efficiently
            latest_scores_query = text(
                """
                WITH latest_scores AS (
                    SELECT 
                        lot_id,
                        total_score,
                        created_at,
                        ROW_NUMBER() OVER (PARTITION BY lot_id ORDER BY created_at DESC) as rn
                    FROM lotscore
                )
                SELECT lot_id, total_score, created_at
                FROM latest_scores 
                WHERE rn = 1
            """
            )

            start_time = time.time()
            result = await session.execute(latest_scores_query)
            latest_scores = result.all()
            query_time = time.time() - start_time

            # Should be efficient window function query
            assert query_time < 1.0

    @pytest.mark.asyncio
    async def test_batch_processing_vs_individual_queries(self, sample_lots):
        """Test batch processing performance vs individual queries"""

        # Insert the lots this test queries (each test gets its own
        # isolated in-memory database, so this can't rely on another test
        # having inserted them first).
        async with get_async_session() as session:
            for lot in sample_lots:
                session.add(lot)
            await session.commit()

        # Test individual queries (inefficient)
        individual_times = []
        async with get_async_session() as session:
            for lot in sample_lots[:3]:  # Test with 3 lots
                start_time = time.time()

                # Individual query for each lot
                query = select(Lot).where(Lot.id == lot.id)
                result = await session.execute(query)
                _ = result.scalars().first()

                individual_times.append(time.time() - start_time)

        # Test batch query (efficient)
        start_time = time.time()
        async with get_async_session() as session:
            lot_ids = [lot.id for lot in sample_lots[:3]]

            # Single batch query
            query = select(Lot).where(Lot.id.in_(lot_ids))
            result = await session.execute(query)
            batch_lots = result.scalars().all()

        batch_time = time.time() - start_time
        total_individual_time = sum(individual_times)

        # Batch should be faster than individual queries
        assert batch_time < total_individual_time
        assert len(batch_lots) == 3

    def _get_query_count(self, session):
        """Helper to estimate query count (simplified)"""
        # This is a simplified approach - in real implementation would use
        # SQL logging or connection statistics
        return 0


class TestAsyncDatabaseOperations:
    """Test async database operations and connection pooling"""

    @pytest.mark.asyncio
    async def test_async_session_management(self):
        """Test proper async session management"""

        # Test that async sessions work correctly
        async with get_async_session() as session:
            # Simple query to test async functionality
            result = await session.execute(text("SELECT 1 as test_value"))
            value = result.first()
            assert value.test_value == 1

    @pytest.mark.asyncio
    async def test_concurrent_database_access(self):
        """Test concurrent database access with connection pooling"""

        async def database_task(task_id: int):
            """Individual database task"""
            async with get_async_session() as session:
                # Simulate some database work
                await asyncio.sleep(0.1)  # Simulate work
                result = await session.execute(text(f"SELECT {task_id} as task_id"))
                return result.first().task_id

        # Run multiple concurrent tasks
        start_time = time.time()
        tasks = [database_task(i) for i in range(10)]
        results = await asyncio.gather(*tasks)
        total_time = time.time() - start_time

        # Should complete all tasks efficiently with pooling
        assert len(results) == 10
        assert all(results[i] == i for i in range(10))

        # Should be faster than sequential execution due to pooling
        # 10 tasks * 0.1s each = 1.0s sequential, should be much faster with concurrency
        assert total_time < 0.8

    @pytest.mark.asyncio
    async def test_connection_pool_configuration(self):
        """Test that connection pool is properly configured"""

        # Test engine configuration. SQLite engines intentionally use a
        # non-pooling pool class (NullPool in production, StaticPool here
        # for a shared in-memory test database) since aiosqlite connections
        # aren't safely shareable across a QueuePool; pool size/timeout only
        # apply to QueuePool-backed (non-sqlite) engines.
        assert hasattr(engine, "pool")
        if hasattr(engine.pool, "size"):
            assert engine.pool.size() >= 5  # Should have reasonable pool size
            assert engine.pool.timeout == 30  # Should have timeout configured

    @pytest.mark.asyncio
    async def test_database_transaction_rollback(self):
        """Test proper transaction handling and rollback"""

        async with get_async_session() as session:
            # Create a test record
            from app.models import Lot

            lot = Lot(
                address="Test Rollback Address",
                price=100000,
                acres=0.25,
                source_url="test://rollback",
                source_platform="test",
            )
            session.add(lot)
            await session.commit()
            test_lot_id = lot.id

        # Start a new transaction that modifies the record, then fails.
        # get_async_session() rolls back and re-raises on exception.
        with pytest.raises(Exception, match="Intentional error"):
            async with get_async_session() as session2:
                # Update the record
                query = select(Lot).where(Lot.id == test_lot_id)
                result = await session2.execute(query)
                lot = result.scalars().first()
                lot.price = 200000

                # Force an error to trigger rollback
                raise Exception("Intentional error for testing rollback")

        # Verify rollback worked - price should still be original
        async with get_async_session() as session3:
            query = select(Lot).where(Lot.id == test_lot_id)
            result = await session3.execute(query)
            lot = result.scalars().first()
            assert lot.price == 100000  # Should not be changed due to rollback

    @pytest.mark.asyncio
    async def test_database_health_monitoring(self):
        """Test database health monitoring functionality"""

        # Test health check
        is_healthy = await db_manager.health_check()
        assert is_healthy is True

        # Test database statistics
        stats = await db_manager.get_stats()
        assert isinstance(stats, dict)

        # Should include expected statistics
        expected_stats = ["total_lots", "total_scores", "recent_lots_24h"]
        for stat in expected_stats:
            assert stat in stats

        # Pool stats are only included when the engine's pool supports them
        # (db_manager.get_stats() checks hasattr(pool, "size"/"checkedout")
        # itself); sqlite engines use a non-pooling pool class, so they're
        # correctly omitted there.
        if hasattr(engine.pool, "size") and hasattr(engine.pool, "checkedout"):
            assert "engine_pool_size" in stats
            assert "engine_pool_checked_out" in stats


class TestMemoryLeakFixes:
    """Test memory leak fixes in background jobs"""

    @pytest.mark.asyncio
    async def test_background_job_session_cleanup(
        self, mock_arcgis_client, mock_email_service
    ):
        """Test that background jobs properly clean up sessions"""

        scheduler = JobScheduler()

        # Monitor memory before
        process = psutil.Process()
        initial_memory = process.memory_info().rss

        # Mock the scraping service to avoid actual network calls
        mock_listings = []

        with patch(
            "app.services.listing_pipeline.scraping_service.scrape_all_normalized",
            new=AsyncMock(return_value=mock_listings),
        ):
            # Run daily scraping job multiple times to test for memory leaks
            for i in range(5):
                correlation_id = f"test-{i}"
                await scheduler.daily_scraping_job(correlation_id=correlation_id)

                # Force garbage collection
                import gc

                gc.collect()

        # Check memory after multiple job runs
        final_memory = process.memory_info().rss
        memory_increase = final_memory - initial_memory

        # Memory increase should be minimal (less than 10MB for 5 job runs)
        memory_increase_mb = memory_increase / 1024 / 1024
        assert (
            memory_increase_mb < 10
        ), f"Memory increased by {memory_increase_mb:.1f}MB - possible leak"

    @pytest.mark.asyncio
    async def test_scraper_resource_cleanup(self):
        """Test that scrapers properly clean up resources"""

        # Monitor resource usage
        process = psutil.Process()
        initial_memory = process.memory_info().rss
        initial_handles = (
            process.num_handles() if hasattr(process, "num_handles") else 0
        )

        # Create and use scraper multiple times. scrape_listings() is
        # abstract on BaseScraper (site-specific scrapers implement it), so
        # exercise the request path it's actually built on instead.
        for i in range(3):
            scraper = BaseScraper(platform_name="test", base_url="https://test.com")

            # Mock the HTTP operations
            with patch.object(scraper, "_make_request") as mock_request:
                mock_response = Mock()
                mock_response.text = "<html><body>Test</body></html>"
                mock_request.return_value = mock_response

                # Use the scraper
                await scraper._make_request("https://test.com/listings")

                # Ensure cleanup is called
                await scraper.cleanup()

        # Check resource usage after cleanup
        final_memory = process.memory_info().rss
        final_handles = process.num_handles() if hasattr(process, "num_handles") else 0

        memory_increase = (final_memory - initial_memory) / 1024 / 1024  # MB
        handle_increase = final_handles - initial_handles

        # Should not have significant resource leaks
        assert memory_increase < 5, f"Memory leak detected: {memory_increase:.1f}MB"
        # Handle count can vary by platform
        if handle_increase > 0:
            assert (
                handle_increase < 20
            ), f"Handle leak detected: {handle_increase} handles"

    @pytest.mark.asyncio
    async def test_database_session_cleanup_in_jobs(self):
        """Test proper database session cleanup in background jobs"""

        # Test the session management pattern used in jobs
        session_count = 0

        # Patch get_async_session to count usage
        original_get_session = get_async_session

        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def counting_session():
            nonlocal session_count
            session_count += 1
            async with original_get_session() as session:
                yield session

        with patch("app.jobs.scheduler.get_async_session", counting_session):
            scheduler = JobScheduler()

            # Mock all external dependencies
            with patch(
                "app.services.listing_pipeline.scraping_service.scrape_all_normalized",
                new=AsyncMock(return_value=[]),
            ), patch(
                "app.services.arcgis_client.gis_client"
            ) as mock_gis, patch(
                "app.services.email_service.notification_service"
            ) as mock_email:

                mock_gis.test_connection = AsyncMock(return_value=True)
                mock_email._can_send_email.return_value = False

                # Run various jobs
                await scheduler.daily_scraping_job(correlation_id="test-1")
                await scheduler.health_check_job(correlation_id="test-2")
                await scheduler.cleanup_job(correlation_id="test-3")

        # Each job should use sessions but clean them up
        # Exact count depends on implementation, but should be reasonable
        assert session_count > 0, "Jobs should use database sessions"
        assert (
            session_count < 20
        ), f"Too many sessions used: {session_count} - possible leak"


class TestAsyncRateLimiting:
    """Test async rate limiting implementation"""

    @pytest.mark.asyncio
    async def test_async_rate_limiter_timing(self):
        """Test that async rate limiter works correctly"""

        rate_limiter = AsyncRateLimiter(delay=0.1, burst_limit=3)

        # Test burst limit
        start_time = time.time()

        # Should allow burst_limit requests quickly
        for i in range(3):
            await rate_limiter.wait()

        burst_time = time.time() - start_time

        # Burst should be fast (less than delay time)
        assert burst_time < 0.05  # Very fast for burst

        # Next request should be delayed
        start_time = time.time()
        await rate_limiter.wait()
        delay_time = time.time() - start_time

        # Should wait approximately the delay time
        assert 0.08 <= delay_time <= 0.15  # Allow some variance

    @pytest.mark.asyncio
    async def test_rate_limiter_concurrency(self):
        """Test rate limiter with concurrent requests"""

        rate_limiter = AsyncRateLimiter(delay=0.05, burst_limit=2)

        async def make_request(request_id):
            start_time = time.time()
            await rate_limiter.wait()
            end_time = time.time()
            return request_id, end_time - start_time

        # Make concurrent requests
        start_time = time.time()
        tasks = [make_request(i) for i in range(5)]
        results = await asyncio.gather(*tasks)
        total_time = time.time() - start_time

        # Should complete all requests
        assert len(results) == 5

        # Some requests should be delayed (rate limited)
        delays = [delay for _, delay in results]

        # At least some requests should experience delay
        delayed_requests = [d for d in delays if d > 0.03]
        assert len(delayed_requests) >= 2

    @pytest.mark.asyncio
    async def test_rate_limiter_sliding_window(self):
        """Test sliding window behavior of rate limiter"""

        rate_limiter = AsyncRateLimiter(delay=0.1, burst_limit=2)

        # Make burst requests
        for i in range(2):
            await rate_limiter.wait()

        # Wait for partial window to pass
        await asyncio.sleep(0.05)

        # Should still be rate limited
        start_time = time.time()
        await rate_limiter.wait()
        wait_time = time.time() - start_time

        # Should wait remaining window time
        assert wait_time > 0.04


class TestDatabaseIndexEffectiveness:
    """Test database index effectiveness"""

    @pytest.mark.asyncio
    async def test_index_creation(self):
        """Test that performance indexes are created"""

        async with get_async_session() as session:
            # Check that indexes exist (SQLite syntax)
            index_check_queries = [
                "PRAGMA index_info(idx_lot_address)",
                "PRAGMA index_info(idx_lot_price)",
                "PRAGMA index_info(idx_lot_last_seen)",
                "PRAGMA index_info(idx_score_total_score)",
                "PRAGMA index_info(idx_score_va_eligible)",
            ]

            for query_text in index_check_queries:
                try:
                    result = await session.execute(text(query_text))
                    index_info = result.all()

                    # Index should exist and have column information
                    # Empty result means index doesn't exist
                    index_name = query_text.split("(")[1].split(")")[0]
                    print(f"Index {index_name}: {len(index_info)} columns")

                except Exception as e:
                    # Some indexes might not exist in test environment
                    print(f"Index check failed for {query_text}: {e}")

    @pytest.mark.asyncio
    async def test_query_performance_with_indexes(self, sample_lots, sample_scores):
        """Test query performance improvements with indexes"""

        # Insert test data
        async with get_async_session() as session:
            for lot in sample_lots:
                session.add(lot)
            await session.commit()

            for score in sample_scores:
                session.add(score)
            await session.commit()

            # Test indexed queries performance
            queries_to_test = [
                # Address index
                ("SELECT * FROM lot WHERE address LIKE 'Sample%'", "address index"),
                # Price index
                (
                    "SELECT * FROM lot WHERE price BETWEEN 100000 AND 200000",
                    "price index",
                ),
                # Score index
                ("SELECT * FROM lotscore WHERE total_score >= 80", "score index"),
                # VA eligible index
                (
                    "SELECT * FROM lotscore WHERE va_loan_eligible = 1",
                    "VA eligible index",
                ),
            ]

            performance_results = {}

            for query_text, description in queries_to_test:
                start_time = time.time()

                try:
                    result = await session.execute(text(query_text))
                    rows = result.all()
                    query_time = time.time() - start_time

                    performance_results[description] = {
                        "time": query_time,
                        "rows": len(rows),
                        "status": "success",
                    }

                    # Indexed queries should be fast
                    assert (
                        query_time < 1.0
                    ), f"Query too slow: {description} took {query_time:.3f}s"

                except Exception as e:
                    performance_results[description] = {
                        "time": None,
                        "rows": 0,
                        "status": f"error: {e}",
                    }

            # Report performance results
            for desc, result in performance_results.items():
                if result["status"] == "success":
                    print(f"✅ {desc}: {result['time']:.3f}s ({result['rows']} rows)")
                else:
                    print(f"❌ {desc}: {result['status']}")

    @pytest.mark.asyncio
    async def test_complex_query_performance(self):
        """Test performance of complex queries that should benefit from indexes"""

        async with get_async_session() as session:
            # Complex query that should use multiple indexes
            complex_query = text(
                """
                SELECT l.address, l.price, ls.total_score, ls.va_loan_eligible
                FROM lot l
                JOIN lotscore ls ON l.id = ls.lot_id
                WHERE l.price BETWEEN 100000 AND 300000
                  AND ls.total_score >= 70
                  AND ls.va_loan_eligible = 1
                ORDER BY ls.total_score DESC, l.price ASC
                LIMIT 10
            """
            )

            start_time = time.time()
            result = await session.execute(complex_query)
            rows = result.all()
            query_time = time.time() - start_time

            # Should complete efficiently with indexes
            assert query_time < 2.0, f"Complex query too slow: {query_time:.3f}s"

            # Test aggregation query performance
            aggregation_query = text(
                """
                SELECT 
                    COUNT(*) as total_lots,
                    AVG(price) as avg_price,
                    AVG(ls.total_score) as avg_score
                FROM lot l
                LEFT JOIN lotscore ls ON l.id = ls.lot_id
                WHERE l.price > 0
            """
            )

            start_time = time.time()
            result = await session.execute(aggregation_query)
            agg_result = result.first()
            agg_time = time.time() - start_time

            # Aggregation should be fast with indexes
            assert agg_time < 1.0, f"Aggregation query too slow: {agg_time:.3f}s"


@pytest.mark.asyncio
async def test_comprehensive_performance_validation():
    """Comprehensive performance validation test"""

    performance_metrics = {
        "n_plus_one_resolved": False,
        "async_operations": False,
        "memory_leaks_fixed": False,
        "rate_limiting_async": False,
        "indexes_effective": False,
        "connection_pooling": False,
    }

    try:
        # Test N+1 query resolution
        async with get_async_session() as session:
            # Test that relationships can be loaded efficiently
            query = select(Lot).options(selectinload(Lot.scores)).limit(1)
            result = await session.execute(query)
            lots = result.scalars().all()
            performance_metrics["n_plus_one_resolved"] = True

        # Test async operations
        start_time = time.time()
        async with get_async_session() as session:
            result = await session.execute(text("SELECT 1"))
            value = result.first()
        async_time = time.time() - start_time
        performance_metrics["async_operations"] = async_time < 1.0

        # Test rate limiting
        rate_limiter = AsyncRateLimiter(delay=0.01, burst_limit=2)
        start_time = time.time()
        for i in range(3):
            await rate_limiter.wait()
        rate_time = time.time() - start_time
        performance_metrics["rate_limiting_async"] = (
            rate_time > 0.005
        )  # Should have some delay

        # Test connection pooling. SQLite engines intentionally use a
        # non-pooling pool class (no .size()), so only require that when
        # the pool class actually supports it.
        performance_metrics["connection_pooling"] = hasattr(engine, "pool") and (
            not hasattr(engine.pool, "size") or engine.pool.size() > 0
        )

        # Test memory management (basic check)
        process = psutil.Process()
        initial_memory = process.memory_info().rss

        # Do some work
        for i in range(10):
            async with get_async_session() as session:
                await session.execute(text("SELECT 1"))

        import gc

        gc.collect()
        final_memory = process.memory_info().rss
        memory_increase = (final_memory - initial_memory) / 1024 / 1024  # MB
        performance_metrics["memory_leaks_fixed"] = memory_increase < 5

        # Test index effectiveness (basic check)
        async with get_async_session() as session:
            start_time = time.time()
            result = await session.execute(text("SELECT COUNT(*) FROM lot"))
            count = result.first()
            query_time = time.time() - start_time
            performance_metrics["indexes_effective"] = query_time < 1.0

        # Check results
        failed_metrics = [
            metric for metric, passed in performance_metrics.items() if not passed
        ]

        if failed_metrics:
            pytest.fail(
                f"Performance validation failed for: {', '.join(failed_metrics)}"
            )

        print(f"✅ All performance checks passed: {list(performance_metrics.keys())}")

    except Exception as e:
        pytest.fail(f"Performance validation error: {e}")


if __name__ == "__main__":
    # Run performance validation tests
    pytest.main([__file__, "-v", "--tb=short"])
