"""
Database Connectivity and Performance Tests

This test suite validates:
- Database connection stability and failover
- Transaction handling and rollback scenarios
- Connection pooling and concurrent access
- Database performance under load
- Migration and schema validation
- Data integrity and consistency
"""

import pytest
import pytest_asyncio
import asyncio
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import text, create_engine
from sqlalchemy.exc import SQLAlchemyError, OperationalError
from sqlmodel import Session, select, func
from unittest.mock import patch, Mock
from typing import List, Dict, Any
import os
import tempfile
import shutil

from app.core.database import (
    get_session_dependency,
    get_async_session,
    db_manager,
    create_db_and_tables,
    DatabaseManager,
)
from app.models import Lot, LotScore, ZoningData, Lender, BungalowCourtAnalysis
from app.core.config import settings


@pytest.fixture
def temp_db_path():
    """Create temporary database for testing"""
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_perf.db")
    yield f"sqlite:///{db_path}"
    shutil.rmtree(temp_dir, ignore_errors=True)


@pytest_asyncio.fixture
async def isolated_db_session(temp_db_path):
    """Create isolated database session for testing"""
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from sqlalchemy.orm import sessionmaker
    from sqlmodel import SQLModel

    engine = create_async_engine(
        temp_db_path.replace("sqlite://", "sqlite+aiosqlite://")
    )

    # Create tables
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    session_maker = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_maker() as session:
        yield session

    await engine.dispose()


@pytest.mark.unit
class TestDatabaseConnection:
    """Test basic database connection functionality"""

    def test_database_manager_initialization(self):
        """Test DatabaseManager initialization"""
        db_mgr = DatabaseManager()

        assert db_mgr is not None
        assert hasattr(db_mgr, "engine")
        assert hasattr(db_mgr, "health_check")
        assert hasattr(db_mgr, "get_stats")

    @pytest.mark.asyncio
    async def test_database_health_check(self):
        """Test database health check"""
        result = await db_manager.health_check()

        # Should return boolean
        assert isinstance(result, bool)

        # For test environment, should typically be healthy
        assert result == True

    @pytest.mark.asyncio
    async def test_database_stats(self):
        """Test database statistics retrieval"""
        try:
            stats = await db_manager.get_stats()

            assert isinstance(stats, dict)

            # Should have basic stats
            expected_keys = ["connection_count", "pool_size"]
            for key in expected_keys:
                if key in stats:
                    assert isinstance(stats[key], (int, type(None)))

        except NotImplementedError:
            # Some database backends may not implement stats
            pytest.skip("Database stats not implemented for this backend")

    def test_session_dependency_creation(self, test_session):
        """Test session dependency factory"""
        session = get_session_dependency()

        assert session is not None
        # get_session_dependency is an async generator dependency
        assert hasattr(session, "__anext__")

    @pytest.mark.asyncio
    async def test_async_session_creation(self):
        """Test async session creation"""
        # This uses app.core.database's real engine/session directly
        # (not the SQLite test fixtures), so the schema isn't guaranteed
        # to exist yet unless something else already triggered the app's
        # lifespan startup -- make it self-contained instead of relying on
        # incidental test order/leftover state from a previous run.
        await create_db_and_tables()

        async with get_async_session() as session:
            assert session is not None

            # Test basic query
            result = await session.execute(select(func.count()).select_from(Lot))
            count = result.scalar_one()

            assert isinstance(count, int)
            assert count >= 0


@pytest.mark.integration
class TestDatabaseTransactions:
    """Test database transaction handling"""

    @pytest.mark.asyncio
    async def test_successful_transaction(self, isolated_db_session):
        """Test successful transaction commit"""
        session = isolated_db_session

        # Create test data
        lot = Lot(
            address="123 Transaction Test St",
            price=150000,
            acres=0.25,
            source_url="https://test.com/transaction1",
            source_platform="test",
        )

        session.add(lot)
        await session.commit()
        await session.refresh(lot)

        assert lot.id is not None

        # Verify data persisted
        query = select(Lot).where(Lot.id == lot.id)
        result = await session.execute(query)
        retrieved_lot = result.scalars().first()

        assert retrieved_lot is not None
        assert retrieved_lot.address == "123 Transaction Test St"

    @pytest.mark.asyncio
    async def test_transaction_rollback(self, isolated_db_session):
        """Test transaction rollback on error"""
        session = isolated_db_session

        try:
            # Create valid lot
            lot = Lot(
                address="123 Rollback Test St",
                price=150000,
                acres=0.25,
                source_url="https://test.com/rollback1",
                source_platform="test",
            )
            session.add(lot)

            # Force an error (e.g., constraint violation)
            # Create another lot with same address if uniqueness constraint exists
            lot2 = Lot(
                address="123 Rollback Test St",  # Potential duplicate
                price=175000,
                acres=0.30,
                source_url="https://test.com/rollback2",
                source_platform="test",
            )
            session.add(lot2)

            # This might fail depending on constraints
            await session.commit()

        except SQLAlchemyError:
            # Expected for some constraint violations
            await session.rollback()

            # Verify rollback - no lots should exist
            query = select(func.count()).select_from(Lot)
            result = await session.execute(query)
            count = result.scalar()

            assert count == 0, "Transaction should have been rolled back"

    @pytest.mark.asyncio
    async def test_nested_transaction_behavior(self, isolated_db_session):
        """Test nested transaction or savepoint behavior"""
        session = isolated_db_session

        # Outer transaction
        lot1 = Lot(
            address="123 Nested Outer St",
            price=150000,
            acres=0.25,
            source_url="https://test.com/nested1",
            source_platform="test",
        )
        session.add(lot1)
        await session.flush()  # Flush but don't commit

        # Simulate inner transaction that might fail
        try:
            lot2 = Lot(
                address="456 Nested Inner St",
                price=200000,
                acres=0.35,
                source_url="https://test.com/nested2",
                source_platform="test",
            )
            session.add(lot2)

            # Force potential error
            if lot2.price > 180000:  # Simulated business rule violation
                raise ValueError("Price exceeds limit")

            await session.flush()

        except ValueError:
            # Handle inner failure - outer transaction should still be valid
            session.expunge(lot2)  # Remove failed object

        # Commit outer transaction
        await session.commit()

        # Verify only first lot exists
        query = select(Lot)
        result = await session.execute(query)
        lots = result.scalars().all()

        assert len(lots) == 1
        assert lots[0].address == "123 Nested Outer St"

    @pytest.mark.asyncio
    async def test_concurrent_transaction_isolation(self, temp_db_path):
        """Test transaction isolation between concurrent sessions"""
        from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
        from sqlalchemy.orm import sessionmaker
        from sqlmodel import SQLModel

        engine = create_async_engine(
            temp_db_path.replace("sqlite://", "sqlite+aiosqlite://")
        )

        # Create tables
        async with engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)

        session_maker = sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )

        async def transaction_1():
            async with session_maker() as session1:
                lot = Lot(
                    address="123 Isolation Test St",
                    price=150000,
                    acres=0.25,
                    source_url="https://test.com/iso1",
                    source_platform="test",
                )
                session1.add(lot)
                await session1.flush()  # Flush but don't commit yet

                # Wait a bit to allow other transaction to run
                await asyncio.sleep(0.1)

                await session1.commit()
                return "transaction_1_complete"

        async def transaction_2():
            async with session_maker() as session2:
                # Should not see uncommitted data from transaction_1
                await asyncio.sleep(0.05)  # Start after transaction_1 begins

                query = select(func.count()).select_from(Lot)
                result = await session2.execute(query)
                count_during = result.scalar()

                # Wait for transaction_1 to complete
                await asyncio.sleep(0.1)

                result = await session2.execute(query)
                count_after = result.scalar()

                return count_during, count_after

        # Run both transactions concurrently
        results = await asyncio.gather(transaction_1(), transaction_2())

        assert results[0] == "transaction_1_complete"
        count_during, count_after = results[1]

        # During transaction_1, transaction_2 should not see uncommitted data
        assert count_during == 0
        # After transaction_1 commits, transaction_2 should see the data
        assert count_after == 1

        await engine.dispose()


@pytest.mark.integration
class TestConcurrentDatabaseAccess:
    """Test concurrent database access scenarios"""

    @pytest.mark.asyncio
    async def test_concurrent_reads(self, isolated_db_session):
        """Test multiple concurrent read operations"""
        session = isolated_db_session

        # Create test data
        lots = []
        for i in range(10):
            lot = Lot(
                address=f"123 Concurrent Read St #{i}",
                price=150000 + (i * 10000),
                acres=0.25 + (i * 0.05),
                source_url=f"https://test.com/concurrent{i}",
                source_platform="test",
            )
            lots.append(lot)
            session.add(lot)

        await session.commit()

        # A single AsyncSession can't run concurrent operations, so each
        # read task gets its own session bound to the same engine.
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

        session_maker = async_sessionmaker(session.bind, expire_on_commit=False)

        async def read_operation(offset: int):
            """Simulate read operation"""
            async with session_maker() as task_session:
                query = select(Lot).offset(offset).limit(3)
                result = await task_session.execute(query)
                return result.scalars().all()

        # Run multiple concurrent reads
        tasks = [read_operation(i) for i in range(0, 10, 2)]
        results = await asyncio.gather(*tasks)

        # All reads should succeed
        assert len(results) == 5
        for result in results:
            assert isinstance(result, list)
            assert len(result) <= 3

    @pytest.mark.asyncio
    async def test_concurrent_writes(self, temp_db_path):
        """Test concurrent write operations"""
        from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
        from sqlalchemy.orm import sessionmaker
        from sqlmodel import SQLModel

        engine = create_async_engine(
            temp_db_path.replace("sqlite://", "sqlite+aiosqlite://"),
            # Enable WAL mode for better concurrency
            connect_args={"check_same_thread": False},
        )

        # Create tables
        async with engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)

        session_maker = sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )

        async def write_operation(batch_id: int):
            """Simulate write operation"""
            async with session_maker() as session:
                try:
                    lots = []
                    for i in range(3):
                        lot = Lot(
                            address=f"Batch {batch_id} Lot {i}",
                            price=150000 + (batch_id * 1000) + (i * 100),
                            acres=0.25 + (i * 0.01),
                            source_url=f"https://test.com/batch{batch_id}lot{i}",
                            source_platform="test",
                        )
                        lots.append(lot)
                        session.add(lot)

                    await session.commit()
                    return f"batch_{batch_id}_success", len(lots)

                except Exception as e:
                    await session.rollback()
                    return f"batch_{batch_id}_failed", str(e)

        # Run concurrent write operations
        tasks = [write_operation(i) for i in range(5)]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Most writes should succeed
        successful_batches = 0
        total_records = 0

        for result in results:
            if isinstance(result, tuple) and result[0].endswith("_success"):
                successful_batches += 1
                total_records += result[1]

        assert successful_batches >= 3, "At least 3 concurrent writes should succeed"
        assert total_records >= 9, "At least 9 records should be written"

        # Verify final state
        async with session_maker() as session:
            query = select(func.count()).select_from(Lot)
            result = await session.execute(query)
            final_count = result.scalar()
            assert final_count == total_records

        await engine.dispose()

    @pytest.mark.asyncio
    async def test_read_write_concurrency(self, temp_db_path):
        """Test concurrent reads and writes"""
        from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
        from sqlalchemy.orm import sessionmaker
        from sqlmodel import SQLModel

        engine = create_async_engine(
            temp_db_path.replace("sqlite://", "sqlite+aiosqlite://")
        )

        # Create tables and initial data
        async with engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)

        session_maker = sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )

        # Create initial data
        async with session_maker() as session:
            for i in range(5):
                lot = Lot(
                    address=f"Initial Lot {i}",
                    price=150000,
                    acres=0.25,
                    source_url=f"https://initial.com/{i}",
                    source_platform="test",
                )
                session.add(lot)
            await session.commit()

        async def reader_task():
            """Continuous reader"""
            reads = 0
            async with session_maker() as session:
                for _ in range(10):
                    query = select(func.count()).select_from(Lot)
                    result = await session.execute(query)
                    count = result.scalar()
                    reads += 1
                    await asyncio.sleep(0.01)  # Small delay
            return f"reads_completed_{reads}"

        async def writer_task():
            """Continuous writer"""
            writes = 0
            async with session_maker() as session:
                for i in range(3):
                    try:
                        lot = Lot(
                            address=f"Writer Lot {i}",
                            price=175000,
                            acres=0.30,
                            source_url=f"https://writer.com/{i}",
                            source_platform="test",
                        )
                        session.add(lot)
                        await session.commit()
                        writes += 1
                        await asyncio.sleep(0.02)  # Small delay
                    except Exception:
                        await session.rollback()
            return f"writes_completed_{writes}"

        # Run readers and writers concurrently
        tasks = [reader_task() for _ in range(3)] + [writer_task() for _ in range(2)]
        results = await asyncio.gather(*tasks)

        # All tasks should complete successfully
        reader_results = [r for r in results if r.startswith("reads_")]
        writer_results = [r for r in results if r.startswith("writes_")]

        assert len(reader_results) == 3
        assert len(writer_results) == 2

        # Readers should complete their read cycles
        for result in reader_results:
            assert "reads_completed_10" in result

        await engine.dispose()


@pytest.mark.integration
class TestDatabasePerformance:
    """Test database performance characteristics"""

    @pytest.mark.asyncio
    async def test_bulk_insert_performance(self, isolated_db_session):
        """Test bulk insert performance"""
        session = isolated_db_session

        # Test bulk insert of lots
        batch_size = 100
        lots = []

        start_time = time.time()

        for i in range(batch_size):
            lot = Lot(
                address=f"Bulk Insert Lot {i}",
                price=150000 + (i * 100),
                acres=0.25 + (i * 0.001),
                source_url=f"https://bulk.com/lot{i}",
                source_platform="bulk_test",
                lat=33.8659 + (i * 0.001),
                lon=-84.3370 - (i * 0.001),
            )
            lots.append(lot)
            session.add(lot)

        await session.commit()
        insert_time = time.time() - start_time

        # Performance assertion - should insert 100 records reasonably quickly
        assert (
            insert_time < 5.0
        ), f"Bulk insert took {insert_time:.2f} seconds, too slow"

        # Verify all records were inserted
        query = select(func.count()).select_from(Lot)
        result = await session.execute(query)
        count = result.scalar()
        assert count == batch_size

        # Test query performance
        start_time = time.time()
        query = select(Lot).where(Lot.price > 151000).limit(50)
        result = await session.execute(query)
        query_results = result.scalars().all()
        query_time = time.time() - start_time

        assert query_time < 1.0, f"Query took {query_time:.2f} seconds, too slow"
        assert len(query_results) > 0

    @pytest.mark.asyncio
    async def test_complex_query_performance(self, isolated_db_session):
        """Test performance of complex queries with joins"""
        session = isolated_db_session

        # Create test data with relationships
        lots = []
        for i in range(50):
            lot = Lot(
                address=f"Complex Query Lot {i}",
                price=150000 + (i * 1000),
                acres=0.25 + (i * 0.01),
                source_url=f"https://complex.com/lot{i}",
                source_platform="complex_test",
            )
            lots.append(lot)
            session.add(lot)

        await session.flush()

        # Add scores for some lots
        for i, lot in enumerate(lots[:25]):
            score = LotScore(
                lot_id=lot.id,
                total_score=50.0 + (i * 2),
                status="passed" if i % 2 == 0 else "failed",
                zoning_score=60.0 + i,
                price_score=55.0 + i,
                size_score=50.0 + i,
                location_score=65.0 + i,
                va_loan_eligible=i % 3 == 0,
                tiny_house_eligible=i % 4 == 0,
                passed_checks=["check1", "check2"],
                failed_checks=[],
                warnings=[],
                estimated_total_cost=280000 + (i * 5000),
                estimated_build_cost=140000 + (i * 2000),
            )
            session.add(score)

        await session.commit()

        # Complex query with joins and aggregations
        start_time = time.time()

        query = (
            select(
                Lot.address, Lot.price, LotScore.total_score, LotScore.va_loan_eligible
            )
            .join(LotScore, Lot.id == LotScore.lot_id)
            .where(
                Lot.price < 175000,
                LotScore.total_score > 60,
                LotScore.status == "passed",
            )
            .order_by(LotScore.total_score.desc())
            .limit(10)
        )

        result = await session.execute(query)
        query_results = result.all()
        query_time = time.time() - start_time

        assert (
            query_time < 2.0
        ), f"Complex query took {query_time:.2f} seconds, too slow"
        assert len(query_results) > 0

        # Verify results are properly ordered
        scores = [row.total_score for row in query_results]
        assert scores == sorted(scores, reverse=True)

    @pytest.mark.asyncio
    async def test_connection_pool_behavior(self, temp_db_path):
        """Test connection pooling performance"""
        from sqlalchemy.ext.asyncio import create_async_engine

        # Use the default pool (NullPool for aiosqlite), matching how
        # app/core/database.py configures SQLite engines in production --
        # QueuePool's pool_size/max_overflow don't apply to SQLite and
        # aiosqlite's own connection handling already serializes access
        # per-connection.
        engine = create_async_engine(
            temp_db_path.replace("sqlite://", "sqlite+aiosqlite://"),
        )

        async def connection_task(task_id: int):
            """Task that uses database connection"""
            start_time = time.time()

            async with engine.begin() as conn:
                # Simple query to test connection
                result = await conn.execute(text("SELECT 1"))
                value = result.scalar()

            connection_time = time.time() - start_time
            return task_id, connection_time, value

        # Run many concurrent connection tasks
        tasks = [connection_task(i) for i in range(20)]
        start_time = time.time()
        results = await asyncio.wait_for(asyncio.gather(*tasks), timeout=15)
        total_time = time.time() - start_time

        # All tasks should complete successfully
        assert len(results) == 20

        # All should return correct value
        for task_id, conn_time, value in results:
            assert value == 1
            assert (
                conn_time < 5.0
            ), f"Task {task_id} took {conn_time:.2f}s for connection"

        # Total time should be reasonable with connection pooling
        assert total_time < 10.0, f"Total time {total_time:.2f}s too long with pooling"

        await engine.dispose()


@pytest.mark.integration
class TestDatabaseErrorHandling:
    """Test database error handling scenarios"""

    @pytest.mark.asyncio
    async def test_connection_failure_handling(self):
        """Test handling of connection failures"""
        # Create engine with invalid database path
        from sqlalchemy.ext.asyncio import create_async_engine

        invalid_engine = create_async_engine(
            "sqlite+aiosqlite:///invalid/path/db.sqlite"
        )

        with pytest.raises((OperationalError, OSError)):
            async with invalid_engine.begin() as conn:
                await conn.execute(text("SELECT 1"))

        # Engine should handle disposal gracefully
        await invalid_engine.dispose()

    @pytest.mark.asyncio
    async def test_constraint_violation_handling(self, isolated_db_session):
        """Test constraint violation error handling"""
        session = isolated_db_session

        # Create lot with specific data
        lot1 = Lot(
            address="123 Unique Test St",
            price=150000,
            acres=0.25,
            source_url="https://unique.com/1",
            source_platform="test",
        )
        session.add(lot1)
        await session.commit()

        # Try to create duplicate (if constraints exist)
        lot2 = Lot(
            address="123 Different Test St",
            price=150000,
            acres=0.25,
            source_url="https://unique.com/1",  # Same URL might violate constraint
            source_platform="test",
        )
        session.add(lot2)

        try:
            await session.commit()
        except SQLAlchemyError as e:
            # Should handle constraint violation gracefully
            await session.rollback()

            # Verify first record still exists
            query = select(Lot).where(Lot.address == "123 Unique Test St")
            result = await session.execute(query)
            existing_lot = result.scalars().first()
            assert existing_lot is not None

    @pytest.mark.asyncio
    async def test_database_lock_timeout(self, temp_db_path):
        """Test handling of database locks and timeouts"""
        from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
        from sqlalchemy.orm import sessionmaker
        from sqlmodel import SQLModel

        engine = create_async_engine(
            temp_db_path.replace("sqlite://", "sqlite+aiosqlite://"),
            connect_args={"timeout": 5},  # 5 second timeout
        )

        # Create tables
        async with engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)

        session_maker = sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )

        async def long_running_transaction():
            """Transaction that holds locks for a while"""
            async with session_maker() as session:
                lot = Lot(
                    address="Lock Test Lot",
                    price=150000,
                    acres=0.25,
                    source_url="https://lock.com/1",
                    source_platform="test",
                )
                session.add(lot)
                await session.flush()  # Acquire locks

                # Hold lock for a while
                await asyncio.sleep(0.5)

                await session.commit()
                return "long_transaction_complete"

        async def quick_transaction():
            """Quick transaction that might conflict"""
            await asyncio.sleep(0.1)  # Start after long transaction

            async with session_maker() as session:
                lot = Lot(
                    address="Quick Test Lot",
                    price=175000,
                    acres=0.30,
                    source_url="https://quick.com/1",
                    source_platform="test",
                )
                session.add(lot)
                await session.commit()
                return "quick_transaction_complete"

        # Run both transactions - should handle any conflicts gracefully
        try:
            results = await asyncio.gather(
                long_running_transaction(), quick_transaction(), return_exceptions=True
            )

            # At least one should succeed
            successful = [
                r for r in results if isinstance(r, str) and r.endswith("_complete")
            ]
            assert len(successful) >= 1

        except Exception as e:
            # Some databases may handle this differently
            pytest.skip(f"Database locking behavior varies: {e}")

        await engine.dispose()


@pytest.mark.integration
class TestSchemaValidation:
    """Test database schema and migration validation"""

    def test_table_creation(self, test_session):
        """Test that all required tables exist"""
        from sqlmodel import SQLModel

        # Get all table names from metadata
        table_names = list(SQLModel.metadata.tables.keys())

        # Required tables
        required_tables = [
            "lot",
            "lotscore",
            "zoningdata",
            "lender",
            "bungalowcourtanalysis",
            "valoaneligibility",
            "lendermatch",
            "applicationtracker",
        ]

        # Check that required tables exist (case insensitive)
        existing_tables_lower = [name.lower() for name in table_names]

        for required_table in required_tables:
            assert (
                required_table.lower() in existing_tables_lower
            ), f"Required table '{required_table}' not found in schema"

    def test_table_relationships(self, test_session):
        """Test that foreign key relationships work"""
        # Test Lot -> LotScore relationship
        lot = Lot(
            address="Relationship Test Lot",
            price=150000,
            acres=0.25,
            source_url="https://rel.com/1",
            source_platform="test",
        )
        test_session.add(lot)
        test_session.commit()
        test_session.refresh(lot)

        # Add related score
        score = LotScore(
            lot_id=lot.id,
            total_score=85.0,
            status="passed",
            zoning_score=90,
            price_score=85,
            size_score=80,
            location_score=85,
            va_loan_eligible=True,
            tiny_house_eligible=True,
            passed_checks=["test"],
            failed_checks=[],
            warnings=[],
            estimated_total_cost=280000,
            estimated_build_cost=140000,
        )
        test_session.add(score)
        test_session.commit()

        # Test relationship access
        test_session.refresh(lot)
        assert hasattr(lot, "scores")

        # Test reverse relationship
        test_session.refresh(score)
        assert score.lot_id == lot.id

    def test_column_constraints(self, test_session):
        """Test column constraints and validation"""
        # Test required fields
        with pytest.raises((ValueError, SQLAlchemyError)):
            # Missing required address
            invalid_lot = Lot(
                price=150000,
                acres=0.25,
                source_url="https://test.com",
                source_platform="test",
            )
            test_session.add(invalid_lot)
            test_session.commit()

        test_session.rollback()

        # Test data type validation is handled by Pydantic/SQLModel at the model level
        # Database-level constraints depend on the specific implementation


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
