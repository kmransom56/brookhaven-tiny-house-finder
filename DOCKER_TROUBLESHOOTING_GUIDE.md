# Enhanced Brookhaven Bungalow Court Analyzer - Docker Troubleshooting Guide

## 🎯 Quick Start Commands

```bash
# 1. Validate environment
python validate_startup.py

# 2. Run Docker troubleshooting
chmod +x troubleshoot_docker.sh
./troubleshoot_docker.sh

# 3. Start the enhanced application
docker-compose -f docker-compose.enhanced.yml up --build

# 4. Alternative: Start with specific port
APP_PORT=11002 docker-compose -f docker-compose.enhanced.yml up --build
```

## 🔍 Common Docker Startup Issues & Solutions

### 1. Port Conflicts
**Problem**: `Port 11001 is already in use`

**Solutions**:
```bash
# Check what's using the port
netstat -tuln | grep :11001
lsof -i :11001

# Kill the process using the port
sudo kill -9 <PID>

# Or change port in .env
echo "APP_PORT=11002" >> .env
```

### 2. Missing Dependencies
**Problem**: `ModuleNotFoundError: No module named 'fastapi'`

**Solutions**:
```bash
# Rebuild Docker image without cache
docker-compose -f docker-compose.enhanced.yml build --no-cache

# Or install locally first to test
pip install -r requirements.txt
python validate_startup.py
```

### 3. Database Connection Issues  
**Problem**: `Database connection failed`

**Solutions**:
```bash
# Check database URL in .env
grep DATABASE_URL .env

# Create data directory
mkdir -p data
chmod 755 data

# Reset database
rm -f data/brookhaven_tiny.db
docker-compose -f docker-compose.enhanced.yml up --build
```

### 4. Environment Variable Issues
**Problem**: `Environment variables not configured`

**Solutions**:
```bash
# Copy and configure environment
cp .env.example .env
nano .env

# Validate configuration
python validate_startup.py
```

### 5. Docker Build Failures
**Problem**: Build fails with network/download errors

**Solutions**:
```bash
# Clean Docker system
docker system prune -a

# Build with verbose output
docker-compose -f docker-compose.enhanced.yml build --no-cache --progress=plain

# Check Docker memory/disk space
docker system df
```

### 6. Permission Denied Errors
**Problem**: `Permission denied` when creating files

**Solutions**:
```bash
# Fix directory permissions
sudo chown -R $USER:$USER .
chmod -R 755 .

# For Docker Desktop on Windows/Mac
docker volume prune
```

### 7. Health Check Failures
**Problem**: Container fails health checks

**Solutions**:
```bash
# Check container logs
docker-compose -f docker-compose.enhanced.yml logs -f

# Test health endpoint manually
curl -f http://localhost:11001/status

# Debug inside container
docker exec -it bungalow-enhanced-analyzer bash
```

## 📋 Validation Checklist

Before starting Docker:

- [ ] Python 3.9+ installed
- [ ] Docker and Docker Compose installed
- [ ] Required files exist (main.py, bungalow_enhanced.py, requirements.txt)
- [ ] .env file configured
- [ ] Port 11001 (or configured port) is available
- [ ] Sufficient disk space (>2GB)
- [ ] All Python dependencies installable

Run: `python validate_startup.py` to check all items.

## 🚀 Application Features

The Enhanced Bungalow Analyzer includes:

1. **Multi-Unit Analysis** - Support for 1-4 unit bungalow courts
2. **VA Loan Integration** - Enhanced multi-unit VA loan eligibility
3. **Lender Matching** - Comprehensive lender database and scoring  
4. **Financial Modeling** - Complete development cost analysis
5. **Zoning Validation** - Advanced compliance checking
6. **Workflow Management** - Application tracking system

## 🌐 Access URLs (Default Port 11001)

- **Main Application**: http://localhost:11001
- **API Documentation**: http://localhost:11001/api/docs  
- **Enhanced Status**: http://localhost:11001/status
- **Feature Overview**: http://localhost:11001/features

## 🔧 Configuration Options

### Environment Variables (.env)
```bash
APP_PORT=11001                    # Application port
APP_HOST=0.0.0.0                 # Bind host
DEBUG=true                       # Debug mode
DATABASE_URL=sqlite+aiosqlite:///./data/brookhaven_tiny.db
APP_NAME=Enhanced Brookhaven Bungalow Court Analyzer
```

### Docker Compose Profiles
```bash
# Start with PostgreSQL
docker-compose -f docker-compose.enhanced.yml --profile postgres up

# Start SQLite only (default)
docker-compose -f docker-compose.enhanced.yml up
```

## 🛠️ Development Mode

For development with auto-reload:

```bash
# Set debug mode
echo "DEBUG=true" >> .env

# Start with live reload
docker-compose -f docker-compose.enhanced.yml up --build

# Or run locally
pip install -r requirements.txt
python bungalow_enhanced.py --debug
```

## 📊 Monitoring & Logs

```bash
# View logs
docker-compose -f docker-compose.enhanced.yml logs -f

# Check application status
curl http://localhost:11001/status

# Monitor resource usage
docker stats bungalow-enhanced-analyzer
```

## 🔄 Update & Restart

```bash
# Pull latest changes and restart
git pull
docker-compose -f docker-compose.enhanced.yml down
docker-compose -f docker-compose.enhanced.yml up --build

# Or update without downtime
docker-compose -f docker-compose.enhanced.yml build
docker-compose -f docker-compose.enhanced.yml up -d
```

## 💡 Tips

1. **Use specific ports**: Configure unique ports (11001-11010) to avoid conflicts
2. **Monitor logs**: Always check logs when troubleshooting
3. **Validate first**: Run `validate_startup.py` before Docker builds
4. **Clean Docker**: Regularly run `docker system prune` to free space
5. **Backup data**: The `data/` directory contains your SQLite database

For additional support, check the application logs and ensure all requirements are met.
