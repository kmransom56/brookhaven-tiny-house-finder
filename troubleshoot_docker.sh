#!/bin/bash
# Docker Troubleshooting Script for Enhanced Bungalow Application

echo "🔍 Enhanced Brookhaven Bungalow Court Analyzer - Docker Troubleshooting"
echo "====================================================================="
echo

# Function to check if a command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Function to check port availability  
check_port() {
    local port=$1
    if command_exists netstat; then
        if netstat -tuln | grep -q ":$port "; then
            echo "❌ Port $port is already in use"
            echo "   Processes using port $port:"
            netstat -tuln | grep ":$port "
            return 1
        else
            echo "✅ Port $port is available"
            return 0
        fi
    else
        echo "⚠️  Cannot check port $port - netstat not available"
        return 0
    fi
}

# Function to check Docker installation
check_docker() {
    echo "🐳 Checking Docker installation..."
    if ! command_exists docker; then
        echo "❌ Docker is not installed or not in PATH"
        echo "   Install Docker from: https://docs.docker.com/get-docker/"
        return 1
    fi
    
    if ! docker version >/dev/null 2>&1; then
        echo "❌ Docker daemon is not running"
        echo "   Start Docker daemon or Docker Desktop"
        return 1
    fi
    
    echo "✅ Docker is installed and running"
    docker version --format 'table {{.Client.Version}}\t{{.Server.Version}}'
    return 0
}

# Function to check Docker Compose
check_docker_compose() {
    echo
    echo "📋 Checking Docker Compose..."
    if command_exists docker-compose; then
        echo "✅ Docker Compose (standalone) is available"
        docker-compose --version
        COMPOSE_CMD="docker-compose"
    elif docker compose version >/dev/null 2>&1; then
        echo "✅ Docker Compose (plugin) is available" 
        docker compose version
        COMPOSE_CMD="docker compose"
    else
        echo "❌ Docker Compose is not available"
        echo "   Install from: https://docs.docker.com/compose/install/"
        return 1
    fi
    return 0
}

# Main function
main() {
    local port=${1:-11001}
    
    echo "Target port: $port"
    echo
    
    check_docker || exit 1
    check_docker_compose || exit 1
    check_port $port
    
    echo
    echo "✨ Basic checks complete!"
    echo "   To start the application:"
    echo "   docker-compose -f docker-compose.port11001.yml up --build"
}

# Check if we're in the right directory
if [ ! -f "main.py" ] && [ ! -f "bungalow_enhanced.py" ]; then
    echo "❌ Please run this script from the tiny_house_lot_finder directory"
    exit 1
fi

main "$@"
