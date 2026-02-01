#!/bin/bash
#===============================================================================
# DEPLOYMENT SCRIPT - TRADING BOT
#===============================================================================

echo "================================================"
echo "TRADING BOT DEPLOYMENT"
echo "================================================"
echo ""

BOT_DIR="/home/kopi/deriv_backtest"
LOG_FILE="$BOT_DIR/bot.log"
PID_FILE="$BOT_DIR/bot.pid"

# Function to start bot
start_bot() {
    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if ps -p $PID > /dev/null 2>&1; then
            echo "[ERROR] Bot already running (PID: $PID)"
            return 1
        fi
    fi

    echo "[INFO] Starting bot..."
    cd "$BOT_DIR"
    nohup python3 -u auto_bot.py >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    echo "[OK] Bot started (PID: $(cat $PID_FILE))"
    echo "[INFO] Logs: tail -f $LOG_FILE"
}

# Function to stop bot
stop_bot() {
    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if ps -p $PID > /dev/null 2>&1; then
            echo "[INFO] Stopping bot (PID: $PID)..."
            kill $PID
            rm "$PID_FILE"
            echo "[OK] Bot stopped"
        else
            echo "[INFO] Bot not running"
            rm "$PID_FILE"
        fi
    else
        echo "[INFO] No PID file found"
    fi
}

# Function to check status
status_bot() {
    if [ -f "$PID_FILE" ]; then
        PID=$(cat "$PID_FILE")
        if ps -p $PID > /dev/null 2>&1; then
            echo "[OK] Bot is RUNNING (PID: $PID)"
            echo ""
            echo "Last 10 log lines:"
            echo "-----------------"
            tail -10 "$LOG_FILE"
        else
            echo "[WARN] Bot is NOT running (stale PID file)"
        fi
    else
        echo "[INFO] Bot is NOT running"
    fi
}

# Function to view logs
view_logs() {
    if [ -f "$LOG_FILE" ]; then
        tail -f "$LOG_FILE"
    else
        echo "[INFO] No log file found"
    fi
}

# Menu
case "$1" in
    start)
        start_bot
        ;;
    stop)
        stop_bot
        ;;
    restart)
        stop_bot
        sleep 2
        start_bot
        ;;
    status)
        status_bot
        ;;
    logs)
        view_logs
        ;;
    *)
        echo "Usage: ./deploy.sh {start|stop|restart|status|logs}"
        echo ""
        echo "Commands:"
        echo "  start   - Start the trading bot"
        echo "  stop    - Stop the trading bot"
        echo "  restart - Restart the trading bot"
        echo "  status  - Check bot status"
        echo "  logs    - View live logs"
        ;;
esac
