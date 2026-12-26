"""
Performance and Load Testing Suite

This test suite validates:
- API response times under normal and heavy load
- Database performance with large datasets
- Memory usage and leak detection
- Concurrent user simulation
- Resource utilization monitoring
- Scalability testing
"""

import asyncio
import concurrent.futures
import gc
import queue
import statistics
import threading
import time
from typing import Any, Dict, List
from unittest.mock import patch

import psutil
import pytest
from fastapi.testclient import TestClient

from app.core.database import get_session_dependency
from main import app


@pytest.fixture
def client(async_test_session):
    """Create test client with test database session"""

    def get_test_session():
        return async_test_session

    app.dependency_overrides[get_session_dependency] = get_test_session

    # The real job scheduler binds an AsyncIOScheduler to the event loop
    # active when it's first started. TestClient tears down its event loop
    # on exit, so starting it again in a later test fails with "Event loop
    # is closed". The background job scheduler isn't under test here, so
    # stub it out for the lifespan handler's start()/stop() calls.
    with patch("app.jobs.scheduler.job_scheduler.start"), patch(
        "app.jobs.scheduler.job_scheduler.stop"
    ):
        with TestClient(app) as test_client:
            # The rate limiter's storage is a module-level singleton shared
            # by every test in this process; reset it so earlier tests
            # don't exhaust the limit for tests that aren't themselves
            # testing rate limiting.
            app.state.limiter.reset()
            yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def performance_monitor():
    """Monitor system performance during tests"""
    import os

    process = psutil.Process(os.getpid())

    start_stats = {
        "cpu_percent": process.cpu_percent(),
        "memory_mb": process.memory_info().rss / 1024 / 1024,
        "threads": process.num_threads(),
        "fds": process.num_fds() if hasattr(process, "num_fds") else 0,
    }

    yield start_stats

    end_stats = {
        "cpu_percent": process.cpu_percent(),
        "memory_mb": process.memory_info().rss / 1024 / 1024,
        "threads": process.num_threads(),
        "fds": process.num_fds() if hasattr(process, "num_fds") else 0,
    }

    # Calculate differences
    memory_diff = end_stats["memory_mb"] - start_stats["memory_mb"]
    if memory_diff > 50:  # More than 50MB increase
        import warnings

        warnings.warn(f"High memory increase: {memory_diff:.1f}MB")


class PerformanceTracker:
    """Track performance metrics during tests"""

    def __init__(self):
        self.response_times = []
        self.errors = []
        self.start_time = None
        self.end_time = None

    def start(self):
        self.start_time = time.time()

    def stop(self):
        self.end_time = time.time()

    def add_response_time(self, response_time):
        self.response_times.append(response_time)

    def add_error(self, error):
        self.errors.append(error)

    @property
    def total_duration(self):
        if self.start_time and self.end_time:
            return self.end_time - self.start_time
        return 0

    @property
    def avg_response_time(self):
        return statistics.mean(self.response_times) if self.response_times else 0

    @property
    def p95_response_time(self):
        if self.response_times:
            sorted_times = sorted(self.response_times)
            p95_index = int(len(sorted_times) * 0.95)
            return sorted_times[p95_index]
        return 0

    @property
    def error_rate(self):
        total_requests = len(self.response_times) + len(self.errors)
        return len(self.errors) / total_requests if total_requests > 0 else 0


@pytest.mark.performance
class TestAPIResponseTimes:
    """Test API response time performance"""

    def test_health_endpoint_performance(self, client):
        """Test health endpoint response time"""
        times = []

        for _ in range(10):
            start = time.time()
            response = client.get("/api/v1/health")
            end = time.time()

            assert response.status_code == 200
            response_time = end - start
            times.append(response_time)

        avg_time = statistics.mean(times)
        max_time = max(times)

        # Response time assertions
        assert avg_time < 0.5, f"Average response time too high: {avg_time:.3f}s"
        assert max_time < 1.0, f"Max response time too high: {max_time:.3f}s"

        print(f"Health endpoint - Avg: {avg_time:.3f}s, Max: {max_time:.3f}s")

    def test_lots_listing_performance(self, client, test_session, sample_lots):
        """Test lots listing performance with data"""
        # Add sample data
        for lot in sample_lots[:50]:  # Add 50 lots for testing
            test_session.add(lot)
        test_session.commit()

        times = []

        for _ in range(5):
            start = time.time()
            response = client.get("/api/v1/lots?limit=20")
            end = time.time()

            assert response.status_code == 200
            response_time = end - start
            times.append(response_time)

        avg_time = statistics.mean(times)

        # Should handle 20 records quickly
        assert avg_time < 2.0, f"Lots listing too slow: {avg_time:.3f}s"

        print(f"Lots listing - Avg: {avg_time:.3f}s")

    def test_scoring_endpoint_performance(self, client):
        """Test lot scoring performance"""
        test_data = {
            "address": "123 Performance Test St",
            "price": 150000,
            "acres": 0.25,
            "source_url": "https://performance.test.com",
        }

        times = []

        # Test scoring performance
        for i in range(3):  # Limited runs due to database writes
            test_data["address"] = f"{123 + i} Performance Test St"

            start = time.time()
            response = client.post("/api/v1/lots/score-address", json=test_data)
            end = time.time()

            # Accept various response codes (may timeout on ArcGIS)
            assert response.status_code in [200, 500, 503]

            response_time = end - start
            times.append(response_time)

        avg_time = statistics.mean(times)

        # Scoring can be slower due to external API calls
        assert avg_time < 30.0, f"Scoring too slow: {avg_time:.3f}s"

        print(f"Scoring endpoint - Avg: {avg_time:.3f}s")


@pytest.mark.performance
class TestConcurrentLoad:
    """Test performance under concurrent load"""

    def test_concurrent_health_checks(self, client):
        """Test concurrent health check performance"""
        tracker = PerformanceTracker()

        def make_request():
            try:
                start = time.time()
                response = client.get("/api/v1/health")
                end = time.time()

                if response.status_code in (200, 429):
                    # 429 (rate limited) is an expected outcome, not an
                    # error, when 50 concurrent requests legitimately
                    # exceed the API's per-minute rate limit.
                    tracker.add_response_time(end - start)
                else:
                    tracker.add_error(f"Status: {response.status_code}")
            except Exception as e:
                tracker.add_error(str(e))

        # Run concurrent requests
        tracker.start()

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(make_request) for _ in range(50)]
            concurrent.futures.wait(futures)

        tracker.stop()

        # Performance assertions
        assert (
            tracker.error_rate < 0.1
        ), f"Error rate too high: {tracker.error_rate:.2%}"
        assert (
            tracker.avg_response_time < 1.0
        ), f"Avg response time: {tracker.avg_response_time:.3f}s"
        assert (
            tracker.p95_response_time < 2.0
        ), f"P95 response time: {tracker.p95_response_time:.3f}s"

        print(
            f"Concurrent health checks - Requests: {len(tracker.response_times)}, "
            f"Errors: {len(tracker.errors)}, "
            f"Avg: {tracker.avg_response_time:.3f}s, "
            f"P95: {tracker.p95_response_time:.3f}s"
        )

    def test_mixed_endpoint_load(self, client):
        """Test mixed load across different endpoints"""
        endpoints = [
            ("/api/v1/health", "GET", None),
            ("/api/v1/health/detailed", "GET", None),
            ("/api/v1/lots", "GET", None),
            ("/api/v1/report/summary", "GET", None),
        ]

        tracker = PerformanceTracker()
        request_queue = queue.Queue()

        # Fill queue with requests
        for _ in range(100):
            endpoint, method, data = endpoints[_ % len(endpoints)]
            request_queue.put((endpoint, method, data))

        def worker():
            while not request_queue.empty():
                try:
                    endpoint, method, data = request_queue.get(timeout=1)

                    start = time.time()
                    if method == "GET":
                        response = client.get(endpoint)
                    else:
                        response = client.post(endpoint, json=data)
                    end = time.time()

                    if response.status_code in [
                        200,
                        404,
                        429,
                    ]:  # 404 ok for some endpoints; 429 expected under this load
                        tracker.add_response_time(end - start)
                    else:
                        tracker.add_error(f"{endpoint}: {response.status_code}")

                    request_queue.task_done()

                except queue.Empty:
                    break
                except Exception as e:
                    tracker.add_error(str(e))

        # Run with multiple workers
        tracker.start()

        threads = []
        for _ in range(5):
            t = threading.Thread(target=worker)
            t.start()
            threads.append(t)

        for t in threads:
            t.join()

        tracker.stop()

        # Performance assertions
        assert (
            tracker.error_rate < 0.15
        ), f"Error rate too high: {tracker.error_rate:.2%}"
        assert (
            tracker.avg_response_time < 2.0
        ), f"Avg response time: {tracker.avg_response_time:.3f}s"

        print(
            f"Mixed load - Requests: {len(tracker.response_times)}, "
            f"Errors: {len(tracker.errors)}, "
            f"Error rate: {tracker.error_rate:.2%}, "
            f"Avg: {tracker.avg_response_time:.3f}s"
        )


@pytest.mark.performance
class TestDatabasePerformance:
    """Test database performance characteristics"""

    def test_bulk_data_insertion_performance(self, test_session):
        """Test performance of bulk data insertion"""
        from app.models import Lot

        batch_sizes = [10, 50, 100]

        for batch_size in batch_sizes:
            lots = []

            start_time = time.time()

            for i in range(batch_size):
                lot = Lot(
                    address=f"Bulk Test {batch_size} #{i}",
                    price=150000 + (i * 100),
                    acres=0.25 + (i * 0.01),
                    source_url=f"https://bulk.com/batch{batch_size}/lot{i}",
                    source_platform="performance_test",
                    lat=33.8659 + (i * 0.001),
                    lon=-84.3370 - (i * 0.001),
                )
                lots.append(lot)
                test_session.add(lot)

            test_session.commit()

            insertion_time = time.time() - start_time
            time_per_record = insertion_time / batch_size

            print(
                f"Batch size {batch_size}: {insertion_time:.3f}s total, "
                f"{time_per_record:.4f}s per record"
            )

            # Performance thresholds
            assert (
                time_per_record < 0.1
            ), f"Insertion too slow: {time_per_record:.4f}s per record"

    def test_complex_query_performance(self, test_session, sample_lots, sample_scores):
        """Test complex query performance"""
        # Add substantial test data
        for lot in sample_lots:
            test_session.add(lot)
        test_session.flush()

        for score in sample_scores:
            test_session.add(score)
        test_session.commit()

        from sqlmodel import func, select

        from app.models import Lot, LotScore

        # Test various complex queries
        queries = [
            # Simple aggregation
            select(func.count()).select_from(Lot),
            # Join with filtering
            select(Lot.address, LotScore.total_score)
            .join(LotScore, Lot.id == LotScore.lot_id)
            .where(LotScore.total_score > 70),
            # Aggregation with grouping
            select(func.avg(LotScore.total_score)).where(LotScore.status == "passed"),
        ]

        for i, query in enumerate(queries):
            start_time = time.time()
            result = test_session.exec(query)

            if hasattr(result, "all"):
                data = result.all()
            else:
                data = result.first()

            query_time = time.time() - start_time

            print(f"Query {i+1}: {query_time:.4f}s")

            # Query should be fast
            assert query_time < 1.0, f"Query {i+1} too slow: {query_time:.4f}s"

    def test_concurrent_database_access(self, test_session):
        """Test concurrent database access performance"""
        from app.models import Lot

        # A SQLAlchemy Session is not thread-safe: letting multiple worker
        # threads call .add()/.commit() on the SAME test_session
        # concurrently races on its internal unit-of-work state (observed
        # as intermittent "Session.add() operation is not currently
        # supported within the execution stage of the flush process"
        # warnings/errors, and a flaky error-rate assertion below).
        # test_session is also bound to a single checked-out connection
        # shared by this whole test run, so serialize access to it rather
        # than giving each worker its own session/connection.
        session_lock = threading.Lock()

        def database_worker(worker_id):
            results = []

            for i in range(10):
                try:
                    start = time.time()

                    # Create a lot
                    lot = Lot(
                        address=f"Concurrent Worker {worker_id} Lot {i}",
                        price=150000,
                        acres=0.25,
                        source_url=f"https://worker{worker_id}.com/lot{i}",
                        source_platform="concurrent_test",
                    )
                    with session_lock:
                        test_session.add(lot)
                        test_session.commit()
                        test_session.refresh(lot)

                        # Query data
                        from sqlmodel import func, select

                        count_query = select(func.count()).select_from(Lot)
                        count_result = test_session.exec(count_query)
                        count = count_result.first()

                    end = time.time()
                    results.append(end - start)

                except Exception as e:
                    results.append(f"Error: {e}")

            return results

        # Run concurrent database operations
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(database_worker, i) for i in range(3)]
            results = [future.result() for future in futures]

        # Analyze results
        all_times = []
        errors = 0

        for worker_results in results:
            for result in worker_results:
                if isinstance(result, str):  # Error
                    errors += 1
                else:
                    all_times.append(result)

        if all_times:
            avg_time = statistics.mean(all_times)
            max_time = max(all_times)

            print(
                f"Concurrent DB access - Operations: {len(all_times)}, "
                f"Errors: {errors}, "
                f"Avg: {avg_time:.3f}s, "
                f"Max: {max_time:.3f}s"
            )

            assert avg_time < 2.0, f"Concurrent DB operations too slow: {avg_time:.3f}s"
            assert errors < len(all_times) * 0.1, f"Too many DB errors: {errors}"


@pytest.mark.performance
class TestMemoryUsageAndLeaks:
    """Test memory usage and potential leaks"""

    def test_memory_usage_stability(self, client, performance_monitor):
        """Test memory usage remains stable during operations"""
        # Get initial memory
        import os

        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024

        # Perform many operations
        for i in range(100):
            response = client.get("/api/v1/health")
            # 429 (rate limited) is expected once 100 sequential requests
            # exceed the API's per-minute rate limit; the memory-leak check
            # below only needs the round trip to have happened.
            assert response.status_code in (200, 429)

            # Check memory every 20 iterations
            if i % 20 == 0:
                current_memory = process.memory_info().rss / 1024 / 1024
                memory_increase = current_memory - initial_memory

                # Memory shouldn't grow excessively
                assert (
                    memory_increase < 100
                ), f"Memory leak detected: +{memory_increase:.1f}MB"

        # Final memory check
        final_memory = process.memory_info().rss / 1024 / 1024
        total_increase = final_memory - initial_memory

        print(
            f"Memory usage - Initial: {initial_memory:.1f}MB, "
            f"Final: {final_memory:.1f}MB, "
            f"Increase: {total_increase:.1f}MB"
        )

        # Should not have significant memory growth
        assert total_increase < 50, f"Excessive memory growth: {total_increase:.1f}MB"

    def test_garbage_collection_effectiveness(self):
        """Test garbage collection effectiveness"""
        import gc

        # Force garbage collection and get initial stats
        gc.collect()
        initial_objects = len(gc.get_objects())

        # Create many temporary objects
        temp_data = []
        for i in range(1000):
            temp_data.append({"id": i, "data": "x" * 100, "nested": {"value": i * 2}})

        # Clear references
        temp_data.clear()
        temp_data = None

        # Force garbage collection
        collected = gc.collect()
        final_objects = len(gc.get_objects())

        object_increase = final_objects - initial_objects

        print(
            f"GC - Initial objects: {initial_objects}, "
            f"Final: {final_objects}, "
            f"Collected: {collected}, "
            f"Net increase: {object_increase}"
        )

        # Should have collected most temporary objects
        assert (
            object_increase < 100
        ), f"Poor garbage collection: {object_increase} objects remain"


@pytest.mark.performance
class TestResourceUtilization:
    """Test system resource utilization"""

    def test_cpu_usage_under_load(self, client):
        """Test CPU usage under load"""
        import os

        process = psutil.Process(os.getpid())

        # Baseline CPU usage
        baseline_cpu = process.cpu_percent(interval=1)

        # Create load
        start_time = time.time()
        request_count = 0

        while time.time() - start_time < 5:  # 5 second test
            response = client.get("/api/v1/health")
            assert response.status_code == 200
            request_count += 1

        # Check CPU usage during load
        load_cpu = process.cpu_percent()

        print(
            f"CPU usage - Baseline: {baseline_cpu:.1f}%, "
            f"Under load: {load_cpu:.1f}%, "
            f"Requests: {request_count}"
        )

        # CPU usage should be reasonable
        assert load_cpu < 80, f"CPU usage too high: {load_cpu:.1f}%"

    def test_file_descriptor_usage(self, client):
        """Test file descriptor usage"""
        import os

        process = psutil.Process(os.getpid())

        if hasattr(process, "num_fds"):
            initial_fds = process.num_fds()

            # Make many requests
            for _ in range(50):
                response = client.get("/api/v1/health")
                # 429 (rate limited) is expected once 50 sequential
                # requests exceed the API's per-minute rate limit; the
                # fd-leak check below only needs the round trip to happen.
                assert response.status_code in (200, 429)

            final_fds = process.num_fds()
            fd_increase = final_fds - initial_fds

            print(
                f"File descriptors - Initial: {initial_fds}, "
                f"Final: {final_fds}, "
                f"Increase: {fd_increase}"
            )

            # Should not leak file descriptors
            assert fd_increase < 10, f"File descriptor leak: +{fd_increase}"
        else:
            pytest.skip("File descriptor count not available on this platform")


@pytest.mark.performance
class TestScalabilityLimits:
    """Test scalability limits and thresholds"""

    def test_maximum_concurrent_requests(self, client):
        """Test maximum number of concurrent requests handled"""
        max_workers_to_test = [5, 10, 20]

        for max_workers in max_workers_to_test:
            tracker = PerformanceTracker()

            def make_concurrent_request():
                try:
                    start = time.time()
                    response = client.get("/api/v1/health")
                    end = time.time()

                    if response.status_code in (200, 429):
                        # 429 (rate limited) is expected once concurrent
                        # requests exceed the API's per-minute rate limit.
                        tracker.add_response_time(end - start)
                    else:
                        tracker.add_error(f"Status: {response.status_code}")
                except Exception as e:
                    tracker.add_error(str(e))

            # Test with current worker count
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=max_workers
            ) as executor:
                futures = [
                    executor.submit(make_concurrent_request)
                    for _ in range(max_workers * 5)
                ]
                concurrent.futures.wait(futures)

            success_rate = len(tracker.response_times) / (
                len(tracker.response_times) + len(tracker.errors)
            )

            print(
                f"Workers: {max_workers}, "
                f"Success rate: {success_rate:.2%}, "
                f"Avg time: {tracker.avg_response_time:.3f}s"
            )

            # Should maintain reasonable success rate
            assert (
                success_rate > 0.8
            ), f"Success rate too low with {max_workers} workers: {success_rate:.2%}"

            # Response time shouldn't degrade too much
            if tracker.avg_response_time > 0:
                assert (
                    tracker.avg_response_time < 3.0
                ), f"Response time degraded: {tracker.avg_response_time:.3f}s"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short", "-m", "performance"])
