#!/bin/bash

# PostgreSQL SSH Tunnel Script
# This script creates a persistent SSH tunnel to the PostgreSQL database

# Default to production environment
ENVIRONMENT=${2:-prod}

# Configuration for different environments
if [ "$ENVIRONMENT" = "staging" ]; then
    TUNNEL_PID_FILE="/tmp/pg-tunnel-staging.pid"
    SSH_KEY="$HOME/Developer/vm-staging-pg-tunnel_key.pem"
    REMOTE_HOST="tribble-staging-vm@52.146.36.99"
    LOCAL_PORT="5436"
    REMOTE_DB_HOST="tribble-staging.postgres.database.azure.com"
    REMOTE_DB_PORT="5432"
    DB_USERNAME="tribblestaging"
elif [ "$ENVIRONMENT" = "prod" ]; then
    TUNNEL_PID_FILE="/tmp/pg-tunnel.pid"
    SSH_KEY="$HOME/Developer/vm-prod-pg-tunnel_key.pem"
    REMOTE_HOST="tribbleprod@20.231.68.152"
    LOCAL_PORT="5435"
    REMOTE_DB_HOST="tribble.postgres.database.azure.com"
    REMOTE_DB_PORT="5432"
    DB_USERNAME="tribble"
else
    echo "Invalid environment. Use 'prod' or 'staging'."
    exit 1
fi

# Function to check if tunnel is running
is_tunnel_running() {
    if [ -f "$TUNNEL_PID_FILE" ]; then
        local pid=$(cat "$TUNNEL_PID_FILE")
        if ps -p "$pid" > /dev/null 2>&1; then
            return 0
        else
            rm -f "$TUNNEL_PID_FILE"
            return 1
        fi
    fi
    return 1
}

# Function to start the tunnel
start_tunnel() {
    if is_tunnel_running; then
        echo "Tunnel is already running (PID: $(cat $TUNNEL_PID_FILE))"
        return 0
    fi
    
    echo "Starting PostgreSQL SSH tunnel..."
    ssh -i "$SSH_KEY" \
        -L "$LOCAL_PORT:$REMOTE_DB_HOST:$REMOTE_DB_PORT" \
        -N -f \
        -o ServerAliveInterval=60 \
        -o ServerAliveCountMax=3 \
        -o ExitOnForwardFailure=yes \
        "$REMOTE_HOST"
    
    # Get the PID of the SSH process
    local ssh_pid=$(ps aux | grep "ssh.*$LOCAL_PORT:$REMOTE_DB_HOST:$REMOTE_DB_PORT" | grep -v grep | awk '{print $2}')
    
    if [ -n "$ssh_pid" ]; then
        echo "$ssh_pid" > "$TUNNEL_PID_FILE"
        echo "Tunnel started successfully (PID: $ssh_pid)"
        echo "PostgreSQL is now accessible at localhost:$LOCAL_PORT"
        echo "Connection string: postgres://$DB_USERNAME:<PASSWORD>@localhost:$LOCAL_PORT/postgres?sslmode=require"
        echo "Use './scripts/pg-tunnel.sh test' or './scripts/pg-tunnel.sh connect' to connect securely"
    else
        echo "Failed to start tunnel"
        return 1
    fi
}

# Function to stop the tunnel
stop_tunnel() {
    if is_tunnel_running; then
        local pid=$(cat "$TUNNEL_PID_FILE")
        echo "Stopping tunnel (PID: $pid)..."
        kill "$pid"
        rm -f "$TUNNEL_PID_FILE"
        echo "Tunnel stopped"
    else
        echo "No tunnel is currently running"
    fi
}

# Function to restart the tunnel
restart_tunnel() {
    stop_tunnel
    sleep 2
    start_tunnel
}

# Function to show tunnel status
status_tunnel() {
    if is_tunnel_running; then
        local pid=$(cat "$TUNNEL_PID_FILE")
        echo "Tunnel is running (PID: $pid)"
        echo "Local port: $LOCAL_PORT"
        echo "Remote: $REMOTE_DB_HOST:$REMOTE_DB_PORT"
        
        # Test if port is actually listening
        if lsof -i :$LOCAL_PORT > /dev/null 2>&1; then
            echo "Port $LOCAL_PORT is listening"
        else
            echo "Warning: Port $LOCAL_PORT is not listening"
        fi
    else
        echo "Tunnel is not running"
    fi
}

# Function to test the connection
test_connection() {
    if ! is_tunnel_running; then
        echo "Tunnel is not running. Start it first with: $0 start"
        return 1
    fi
    
    echo "Testing PostgreSQL connection..."
    echo -n "Enter PostgreSQL password: "
    read -s password
    echo
    
    psql "postgres://$DB_USERNAME:$password@localhost:$LOCAL_PORT/postgres?sslmode=require" -c "SELECT version();" 2>/dev/null
    
    if [ $? -eq 0 ]; then
        echo "Connection test successful!"
    else
        echo "Connection test failed. Check your credentials and tunnel status."
    fi
}

# Function to connect to PostgreSQL interactively
connect() {
    if ! is_tunnel_running; then
        echo "Tunnel is not running. Start it first with: $0 start"
        return 1
    fi
    
    echo "Connecting to PostgreSQL..."
    echo -n "Enter PostgreSQL password: "
    read -s password
    echo
    
    psql "postgres://$DB_USERNAME:$password@localhost:$LOCAL_PORT/postgres?sslmode=require"
}

# Main script logic
case "$1" in
    start)
        start_tunnel
        ;;
    stop)
        stop_tunnel
        ;;
    restart)
        restart_tunnel
        ;;
    status)
        status_tunnel
        ;;
    test)
        test_connection
        ;;
    connect)
        connect
        ;;
    *)
        echo "Usage: $0 {start|stop|restart|status|test|connect}"
        echo ""
        echo "Commands:"
        echo "  start   - Start the PostgreSQL SSH tunnel"
        echo "  stop    - Stop the PostgreSQL SSH tunnel"
        echo "  restart - Restart the PostgreSQL SSH tunnel"
        echo "  status  - Show tunnel status"
        echo "  test    - Test PostgreSQL connection through tunnel (prompts for password)"
        echo "  connect - Connect to PostgreSQL interactively (prompts for password)"
        echo ""
        echo "Once started, connect to PostgreSQL using:"
        echo "  Host: localhost"
        echo "  Port: $LOCAL_PORT"
        echo "  Database: postgres"
        echo "  Username: $DB_USERNAME"
        echo "  SSL Mode: require"
        echo ""
        echo "To specify environment (default is prod):"
        echo "  $0 start prod"
        echo "  $0 start staging"
        echo ""
        echo "For security, the password is not stored in this script."
        echo "Use 'test' or 'connect' commands which will prompt for password."
        exit 1
        ;;
esac
