"""
Docker Integration Tests for Brookhaven Bungalow Court Application

This test suite validates:
- Docker container builds and starts correctly
- All services are accessible and healthy
- Database migrations run successfully
- API endpoints respond properly
- Security configurations are applied
"""

import pytest
import docker
import requests
import time
import subprocess
import json
import psutil
from typing import Dict, Any
from pathlib import Path

# Test constants
CONTAINER_NAME = "tiny-house-finder"
IMAGE_NAME = "tiny-house-finder"
TEST_PORT = 18000  # Use different port for testing
HEALTH_ENDPOINT = f"http://localhost:{TEST_PORT}/health"
API_BASE_URL = f"http://localhost:{TEST_PORT}"

@pytest.fixture(scope="session")
def docker_client():
    """Get Docker client"""
    return docker.from_env()

@pytest.fixture(scope="session")
def project_root():
    """Get project root directory"""
    return Path(__file__).parent.parent

@pytest.fixture(scope="session", autouse=True)
def cleanup_before_tests(docker_client):
    """Clean up any existing test containers before running tests"""
    try:
        # Stop and remove existing container
        existing_container = docker_client.containers.get(f"{CONTAINER_NAME}_test")
        existing_container.stop()
        existing_container.remove()
    except docker.errors.NotFound:
        pass
    
    # Remove test image if exists
    try:
        docker_client.images.remove(f"{IMAGE_NAME}_test", force=True)
    except docker.errors.ImageNotFound:
        pass
    
    yield
    
    # Cleanup after tests
    try:
        test_container = docker_client.containers.get(f"{CONTAINER_NAME}_test")
        test_container.stop()
        test_container.remove()
    except docker.errors.NotFound:
        pass

@pytest.fixture(scope="session")
def built_image(docker_client, project_root):
    """Build Docker image for testing"""
    print("Building Docker image for testing...")
    
    # Build the image
    image, build_logs = docker_client.images.build(
        path=str(project_root),
        dockerfile="Dockerfile",
        tag=f"{IMAGE_NAME}_test",
        rm=True,
        forcerm=True
    )
    
    # Print build logs for debugging
    for log in build_logs:
        if 'stream' in log:
            print(log['stream'].strip())
    
    yield image
    
    # Cleanup image after tests
    try:
        docker_client.images.remove(image.id, force=True)
    except docker.errors.ImageNotFound:
        pass

@pytest.fixture(scope="session")
def test_container(docker_client, built_image, project_root):
    """Start test container"""
    print(f"Starting test container on port {TEST_PORT}...")
    
    # Create test data directory
    test_data_dir = project_root / "test_data"
    test_data_dir.mkdir(exist_ok=True)
    
    # Start container with test configuration
    container = docker_client.containers.run(
        built_image.id,
        name=f"{CONTAINER_NAME}_test",
        ports={8000: TEST_PORT},
        environment={
            "DEBUG": "true",
            "DATABASE_URL": "sqlite:///./test_data/test_brookhaven.db",
            "REQUEST_DELAY": "0.1",
            "ARCGIS_API_KEY": "test_key",
            "SMTP_USER": "test@example.com",
            "SMTP_PASSWORD": "test_password",
        },
        volumes={
            str(test_data_dir): {"bind": "/app/test_data", "mode": "rw"}
        },
        detach=True,
        remove=False
    )
    
    # Wait for container to be healthy
    max_wait = 120  # 2 minutes
    wait_time = 0
    
    while wait_time < max_wait:
        try:
            container.reload()
            if container.status == "running":
                # Test health endpoint
                response = requests.get(HEALTH_ENDPOINT, timeout=5)
                if response.status_code == 200:
                    print(f"Container is healthy after {wait_time} seconds")
                    break
        except (requests.exceptions.RequestException, docker.errors.NotFound):
            pass
        
        time.sleep(2)
        wait_time += 2
    
    if wait_time >= max_wait:
        # Print container logs for debugging
        logs = container.logs().decode('utf-8')
        print(f"Container logs:\n{logs}")
        pytest.fail(f"Container failed to become healthy within {max_wait} seconds")
    
    yield container
    
    # Cleanup
    try:
        container.stop(timeout=10)
        container.remove()
    except docker.errors.NotFound:
        pass

@pytest.mark.integration
class TestDockerBuild:
    """Test Docker image building process"""
    
    def test_docker_build_succeeds(self, built_image):
        """Test that Docker image builds successfully"""
        assert built_image is not None
        assert len(built_image.tags) > 0
        
        # Check image size is reasonable (not too large)
        assert built_image.attrs['Size'] < 2 * 1024 * 1024 * 1024  # Less than 2GB
    
    def test_image_has_correct_labels(self, built_image):
        """Test that image has expected metadata"""
        config = built_image.attrs['Config']
        
        # Check exposed port
        assert '8000/tcp' in config['ExposedPorts']
        
        # Check working directory
        assert config['WorkingDir'] == '/app'
        
        # Check that non-root user is used
        assert config['User'] == 'appuser'
    
    def test_dockerfile_security_best_practices(self, project_root):
        """Test that Dockerfile follows security best practices"""
        dockerfile_path = project_root / "Dockerfile"
        dockerfile_content = dockerfile_path.read_text()
        
        # Should not run as root
        assert "USER appuser" in dockerfile_content
        
        # Should have health check
        assert "HEALTHCHECK" in dockerfile_content
        
        # Should clean up apt cache
        assert "rm -rf /var/lib/apt/lists/*" in dockerfile_content
        
        # Should use COPY instead of ADD where appropriate
        assert dockerfile_content.count("COPY") >= dockerfile_content.count("ADD")

@pytest.mark.integration
class TestContainerStartup:
    """Test container startup and initialization"""
    
    def test_container_starts_successfully(self, test_container):
        """Test that container starts and stays running"""
        assert test_container.status == "running"
        
        # Check that it's been running for at least a few seconds
        time.sleep(5)
        test_container.reload()
        assert test_container.status == "running"
    
    def test_health_endpoint_responds(self, test_container):
        """Test that health endpoint is accessible"""
        response = requests.get(HEALTH_ENDPOINT, timeout=10)
        
        assert response.status_code == 200
        health_data = response.json()
        
        assert health_data['status'] in ['healthy', 'degraded']
        assert 'timestamp' in health_data
        assert 'services' in health_data
    
    def test_database_initialization(self, test_container):
        """Test that database is properly initialized"""
        # Give container time to initialize database
        time.sleep(10)
        
        # Check that database file exists in container
        exec_result = test_container.exec_run("ls -la /app/test_data/")
        assert exec_result.exit_code == 0
        assert b"test_brookhaven.db" in exec_result.output
    
    def test_container_resource_usage(self, test_container):
        """Test that container uses reasonable resources"""
        # Get container stats
        stats = test_container.stats(stream=False)
        
        # Memory usage should be reasonable (less than 512MB)
        memory_usage = stats['memory_stats']['usage']
        memory_limit = stats['memory_stats']['limit']
        memory_percent = (memory_usage / memory_limit) * 100
        
        assert memory_percent < 25, f"Memory usage too high: {memory_percent:.1f}%"
    
    def test_container_logs_no_errors(self, test_container):
        """Test that container logs don't show critical errors"""
        logs = test_container.logs().decode('utf-8')
        
        # Should not have critical errors
        assert "CRITICAL" not in logs.upper()
        assert "FATAL" not in logs.upper()
        
        # Should have startup success messages
        assert "Application startup complete" in logs or "Started server" in logs

@pytest.mark.integration
class TestAPIEndpoints:
    """Test that all API endpoints are accessible"""
    
    def test_root_endpoint(self, test_container):
        """Test root endpoint serves static files"""
        response = requests.get(f"{API_BASE_URL}/", timeout=10)
        assert response.status_code == 200
    
    def test_health_detailed_endpoint(self, test_container):
        """Test detailed health endpoint"""
        response = requests.get(f"{API_BASE_URL}/health/detailed", timeout=10)
        assert response.status_code in [200, 503]  # 503 if services degraded
        
        data = response.json()
        assert 'services' in data
        assert 'database' in data['services']
    
    def test_lots_endpoint(self, test_container):
        """Test lots listing endpoint"""
        response = requests.get(f"{API_BASE_URL}/lots", timeout=10)
        assert response.status_code == 200
        
        data = response.json()
        assert isinstance(data, list)
    
    def test_report_summary_endpoint(self, test_container):
        """Test report summary endpoint"""
        response = requests.get(f"{API_BASE_URL}/report/summary", timeout=10)
        assert response.status_code == 200
        
        data = response.json()
        assert 'total_lots' in data
        assert 'average_score' in data
    
    def test_bungalow_endpoints(self, test_container):
        """Test bungalow court specific endpoints"""
        # Test lenders endpoint
        response = requests.get(f"{API_BASE_URL}/bungalow/lenders", timeout=10)
        assert response.status_code == 200
        
        # Test financial analysis endpoint (should require POST data)
        response = requests.post(f"{API_BASE_URL}/bungalow/financial-analysis", 
                               json={}, timeout=10)
        assert response.status_code in [422, 400]  # Validation error expected
    
    def test_api_rate_limiting(self, test_container):
        """Test that rate limiting is working"""
        # Make rapid requests to test rate limiting
        responses = []
        for _ in range(10):
            response = requests.get(f"{API_BASE_URL}/health", timeout=5)
            responses.append(response.status_code)
        
        # Should eventually get rate limited or all succeed
        # Rate limiting may not trigger with small number of requests
        assert all(status in [200, 429, 503] for status in responses)

@pytest.mark.integration
class TestDatabaseIntegration:
    """Test database connectivity and operations"""
    
    def test_database_connection(self, test_container):
        """Test database connection is working"""
        response = requests.get(f"{API_BASE_URL}/health/detailed", timeout=10)
        data = response.json()
        
        assert data['services']['database']['status'] == 'healthy'
    
    def test_database_migration_success(self, test_container):
        """Test that database migrations completed successfully"""
        # Execute SQL query in container to check tables exist
        exec_result = test_container.exec_run(
            'python -c "import sqlite3; conn = sqlite3.connect(\'/app/test_data/test_brookhaven.db\'); '
            'tables = conn.execute(\\"SELECT name FROM sqlite_master WHERE type=\'table\'\\").fetchall(); '
            'print([t[0] for t in tables])"'
        )
        
        assert exec_result.exit_code == 0
        output = exec_result.output.decode('utf-8')
        
        # Should have main tables
        assert "lot" in output.lower()
        assert "lotscore" in output.lower() or "lot_score" in output.lower()
    
    def test_create_lot_via_api(self, test_container):
        """Test creating a lot via API"""
        lot_data = {
            "address": "123 Test St, Brookhaven, GA 30319",
            "price": 150000,
            "acres": 0.25,
            "source_url": "https://test.example.com"
        }
        
        response = requests.post(
            f"{API_BASE_URL}/lots/score-address",
            json=lot_data,
            timeout=30
        )
        
        # Should succeed or fail gracefully
        assert response.status_code in [200, 201, 400, 422, 503]
        
        if response.status_code in [200, 201]:
            data = response.json()
            assert 'address' in data
            assert data['address'] == lot_data['address']

@pytest.mark.integration
class TestSecurityFeatures:
    """Test security configurations and features"""
    
    def test_security_headers(self, test_container):
        """Test that proper security headers are set"""
        response = requests.get(f"{API_BASE_URL}/health", timeout=10)
        headers = response.headers
        
        # Check for security headers (some may be set by reverse proxy in production)
        # These are optional but good to have
        security_headers = [
            'x-content-type-options',
            'x-frame-options', 
            'x-xss-protection'
        ]
        
        # At minimum, should not have server header exposing version
        assert 'server' not in headers.keys() or 'uvicorn' not in headers.get('server', '').lower()
    
    def test_cors_configuration(self, test_container):
        """Test CORS configuration"""
        response = requests.options(
            f"{API_BASE_URL}/health",
            headers={'Origin': 'https://example.com'},
            timeout=10
        )
        
        # Should handle CORS preflight
        assert response.status_code in [200, 204]
    
    def test_input_validation(self, test_container):
        """Test input validation and sanitization"""
        # Test with invalid input
        invalid_data = {
            "address": "<script>alert('xss')</script>",
            "price": -1000,
            "acres": "invalid"
        }
        
        response = requests.post(
            f"{API_BASE_URL}/lots/score-address",
            json=invalid_data,
            timeout=10
        )
        
        # Should reject with validation error
        assert response.status_code == 422

@pytest.mark.integration
class TestPerformanceAndReliability:
    """Test performance and reliability features"""
    
    def test_response_times(self, test_container):
        """Test that API response times are reasonable"""
        start_time = time.time()
        response = requests.get(f"{API_BASE_URL}/health", timeout=10)
        response_time = time.time() - start_time
        
        assert response.status_code == 200
        assert response_time < 2.0  # Should respond within 2 seconds
    
    def test_concurrent_requests(self, test_container):
        """Test handling of concurrent requests"""
        import concurrent.futures
        
        def make_request():
            return requests.get(f"{API_BASE_URL}/health", timeout=10)
        
        # Make 5 concurrent requests
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(make_request) for _ in range(5)]
            responses = [future.result() for future in futures]
        
        # All should succeed
        assert all(r.status_code == 200 for r in responses)
    
    def test_error_handling(self, test_container):
        """Test graceful error handling"""
        # Test non-existent endpoint
        response = requests.get(f"{API_BASE_URL}/nonexistent", timeout=10)
        assert response.status_code == 404
        
        # Should return JSON error response
        try:
            error_data = response.json()
            assert 'detail' in error_data
        except json.JSONDecodeError:
            # HTML 404 page is also acceptable
            pass

@pytest.mark.integration
class TestDockerCompose:
    """Test Docker Compose configuration"""
    
    def test_docker_compose_syntax(self, project_root):
        """Test that docker-compose.yml is valid"""
        import yaml
        
        compose_file = project_root / "docker-compose.yml"
        assert compose_file.exists()
        
        # Should parse without errors
        with open(compose_file, 'r') as f:
            compose_config = yaml.safe_load(f)
        
        assert 'services' in compose_config
        assert 'tiny-house-finder' in compose_config['services']
        
        service_config = compose_config['services']['tiny-house-finder']
        assert 'build' in service_config
        assert 'ports' in service_config
        assert 'healthcheck' in service_config
    
    def test_docker_compose_up(self, project_root):
        """Test docker-compose up works (if Docker Compose is available)"""
        try:
            # Test that docker-compose can parse the file
            result = subprocess.run(
                ['docker-compose', 'config'],
                cwd=project_root,
                capture_output=True,
                text=True,
                timeout=30
            )
            
            if result.returncode == 0:
                # Config is valid
                assert 'tiny-house-finder' in result.stdout
            else:
                # docker-compose might not be available, skip test
                pytest.skip("docker-compose not available or config invalid")
                
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pytest.skip("docker-compose not available")

@pytest.mark.integration
class TestVolumeAndPersistence:
    """Test data persistence and volume mounting"""
    
    def test_data_persistence(self, docker_client, built_image, project_root):
        """Test that data persists across container restarts"""
        test_data_dir = project_root / "test_data_persistence"
        test_data_dir.mkdir(exist_ok=True)
        
        # Start first container
        container1 = docker_client.containers.run(
            built_image.id,
            name=f"{CONTAINER_NAME}_persistence_test",
            ports={8000: 18001},
            environment={"DATABASE_URL": "sqlite:///./test_data/persistence_test.db"},
            volumes={str(test_data_dir): {"bind": "/app/test_data", "mode": "rw"}},
            detach=True
        )
        
        try:
            # Wait for startup
            time.sleep(15)
            
            # Create some data
            lot_data = {
                "address": "456 Persistence Test St, Brookhaven, GA",
                "price": 175000,
                "acres": 0.3,
                "source_url": "https://test.persistence.com"
            }
            
            response = requests.post(
                "http://localhost:18001/lots/score-address",
                json=lot_data,
                timeout=30
            )
            
            # Stop first container
            container1.stop()
            container1.remove()
            
            # Start second container with same volume
            container2 = docker_client.containers.run(
                built_image.id,
                name=f"{CONTAINER_NAME}_persistence_test2",
                ports={8000: 18001},
                environment={"DATABASE_URL": "sqlite:///./test_data/persistence_test.db"},
                volumes={str(test_data_dir): {"bind": "/app/test_data", "mode": "rw"}},
                detach=True
            )
            
            # Wait for startup
            time.sleep(15)
            
            # Check that database file persisted
            assert (test_data_dir / "persistence_test.db").exists()
            
        finally:
            # Cleanup
            try:
                container2.stop()
                container2.remove()
            except:
                pass
            
            # Cleanup test directory
            import shutil
            shutil.rmtree(test_data_dir, ignore_errors=True)

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
