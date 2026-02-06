# Deriv Auto Trading Bot

Automated trading bot for Deriv synthetic indices using RSI strategy.

## Strategy: RSI(5, 20/80)

- **Symbol**: V100 (Volatility 100 Index)
- **Timeframe**: 5 minutes
- **Win Rate**: 95%+ (backtested)
- **Signals**:
  - **BUY**: RSI crosses above 20 (from oversold)
  - **SELL**: RSI crosses below 80 (from overbought)

## Backtest Results

| Symbol | Strategy | Win Rate | Trades |
|--------|----------|----------|--------|
| R_100 (V100) | RSI(5, 20/80) | 95.7% | 487 |
| R_75 (V75) | RSI(14, 15/85) | 100% | 14 |
| 1HZ75V (V75 1s) | RSI(9, 15/85) | 100% | 32 |
| R_50 (V50) | RSI(9, 20/80) | 95.3% | 213 |

## Setup

1. Clone this repository
2. Copy `config.example.py` to `config.py`
3. Add your Deriv API token (get from https://app.deriv.com/account/api-token)
4. Install dependencies: `pip install websockets pandas numpy`

## Usage

```bash
# Start bot
./deploy.sh start

# Stop bot
./deploy.sh stop

# Check status
./deploy.sh status

# View logs
./deploy.sh logs
```

## Dashboard

Open `dashboard/index.html` in your browser to monitor trades.

## Files

- `auto_bot.py` - Main trading bot
- `config.py` - API configuration (not in repo)
- `deploy.sh` - Start/stop/status script
- `dashboard/` - Web dashboard for monitoring

## Disclaimer

This bot is for educational purposes. Trading involves risk. Use demo accounts first.
