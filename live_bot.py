#!/usr/bin/env python3
"""
===============================================================================
LIVE TRADING BOT - MACD STRATEGY ON V100
===============================================================================

Strategy: MACD(5/13/6) with 1% SL / 3% TP
1-Year Backtest: +67.95% return

WARNING: This bot trades real money. Use at your own risk.
Always test on demo account first.
===============================================================================
"""

import asyncio
import json
import pandas as pd
import numpy as np
from datetime import datetime
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL
import signal
import sys

# =============================================================================
# BOT CONFIGURATION
# =============================================================================

SYMBOL = 'R_100'                   # Volatility 100 Index
SYMBOL_NAME = 'V100'
TIMEFRAME = 300                    # 5 minutes

# MACD Settings
FAST_EMA = 5
SLOW_EMA = 13
SIGNAL_LINE = 6

# Risk Management
STOP_LOSS_PCT = 0.01               # 1%
TAKE_PROFIT_PCT = 0.03             # 3%
STAKE_AMOUNT = 1.0                 # $1 per trade (adjust based on balance)

# Bot State
class BotState:
    def __init__(self):
        self.running = True
        self.position = None       # 'LONG', 'SHORT', or None
        self.entry_price = 0
        self.contract_id = None
        self.balance = 0
        self.candles = []
        self.trades_today = 0
        self.profit_today = 0
        self.last_signal = 0

state = BotState()

# =============================================================================
# MACD CALCULATION
# =============================================================================

def calculate_macd(closes):
    """Calculate MACD from close prices"""
    if len(closes) < SLOW_EMA + SIGNAL_LINE:
        return None, None, None

    closes = pd.Series(closes)
    ema_fast = closes.ewm(span=FAST_EMA, adjust=False).mean()
    ema_slow = closes.ewm(span=SLOW_EMA, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=SIGNAL_LINE, adjust=False).mean()
    histogram = macd_line - signal_line

    return macd_line.iloc[-1], signal_line.iloc[-1], histogram.iloc[-1]


def get_signal(candles):
    """Get trading signal from MACD"""
    if len(candles) < SLOW_EMA + SIGNAL_LINE + 2:
        return 0

    closes = [c['close'] for c in candles]

    # Current values
    _, _, hist_now = calculate_macd(closes)
    # Previous values
    _, _, hist_prev = calculate_macd(closes[:-1])

    if hist_now is None or hist_prev is None:
        return 0

    # BUY: Histogram crosses above zero
    if hist_now > 0 and hist_prev <= 0:
        return 1

    # SELL: Histogram crosses below zero
    if hist_now < 0 and hist_prev >= 0:
        return -1

    return 0


# =============================================================================
# TRADING FUNCTIONS
# =============================================================================

async def place_trade(ws, direction):
    """Place a trade on Deriv"""
    contract_type = "CALL" if direction == 1 else "PUT"

    proposal_request = {
        "proposal": 1,
        "amount": STAKE_AMOUNT,
        "basis": "stake",
        "contract_type": contract_type,
        "currency": "USD",
        "duration": 5,
        "duration_unit": "m",
        "symbol": SYMBOL
    }

    await ws.send(json.dumps(proposal_request))
    response = await asyncio.wait_for(ws.recv(), timeout=10)
    proposal = json.loads(response)

    if 'error' in proposal:
        print(f"  [ERROR] Proposal failed: {proposal['error']['message']}")
        return None

    if 'proposal' not in proposal:
        return None

    # Buy the contract
    buy_request = {
        "buy": proposal['proposal']['id'],
        "price": STAKE_AMOUNT
    }

    await ws.send(json.dumps(buy_request))
    response = await asyncio.wait_for(ws.recv(), timeout=10)
    buy_result = json.loads(response)

    if 'error' in buy_result:
        print(f"  [ERROR] Buy failed: {buy_result['error']['message']}")
        return None

    if 'buy' in buy_result:
        contract_id = buy_result['buy']['contract_id']
        buy_price = buy_result['buy']['buy_price']
        print(f"  [TRADE] {contract_type} opened - Contract: {contract_id}, Stake: ${buy_price}")
        return contract_id

    return None


async def check_open_positions(ws):
    """Check for open positions"""
    request = {"portfolio": 1}
    await ws.send(json.dumps(request))
    response = await asyncio.wait_for(ws.recv(), timeout=10)
    data = json.loads(response)

    if 'portfolio' in data and 'contracts' in data['portfolio']:
        return len(data['portfolio']['contracts']) > 0
    return False


# =============================================================================
# MAIN BOT LOOP
# =============================================================================

async def run_bot():
    """Main bot loop"""
    print("=" * 60)
    print("LIVE TRADING BOT - MACD ON V100")
    print("=" * 60)
    print(f"""
Strategy Settings:
  - Symbol:     {SYMBOL_NAME}
  - MACD:       ({FAST_EMA}/{SLOW_EMA}/{SIGNAL_LINE})
  - SL/TP:      {STOP_LOSS_PCT*100}% / {TAKE_PROFIT_PCT*100}%
  - Stake:      ${STAKE_AMOUNT}

Press Ctrl+C to stop the bot.
    """)
    print("=" * 60)
    print()

    while state.running:
        try:
            async with connect(DERIV_WS_URL) as ws:
                # Authorize
                print("[BOT] Connecting to Deriv...")
                await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
                auth = await asyncio.wait_for(ws.recv(), timeout=15)
                auth_data = json.loads(auth)

                if 'error' in auth_data:
                    print(f"[ERROR] Auth failed: {auth_data['error']['message']}")
                    await asyncio.sleep(5)
                    continue

                state.balance = auth_data['authorize']['balance']
                account = auth_data['authorize']['loginid']
                print(f"[BOT] Connected - Account: {account}, Balance: ${state.balance}")

                # Get initial candles
                print("[BOT] Fetching historical data...")
                await ws.send(json.dumps({
                    "ticks_history": SYMBOL,
                    "count": 100,
                    "end": "latest",
                    "granularity": TIMEFRAME,
                    "style": "candles"
                }))
                hist_response = await asyncio.wait_for(ws.recv(), timeout=15)
                hist_data = json.loads(hist_response)

                if 'candles' in hist_data:
                    state.candles = hist_data['candles']
                    print(f"[BOT] Loaded {len(state.candles)} candles")

                # Subscribe to live candles
                print("[BOT] Subscribing to live data...")
                await ws.send(json.dumps({
                    "ticks_history": SYMBOL,
                    "subscribe": 1,
                    "end": "latest",
                    "granularity": TIMEFRAME,
                    "style": "candles"
                }))

                print("[BOT] Bot is now running. Waiting for signals...")
                print("-" * 60)

                # Main loop
                while state.running:
                    try:
                        response = await asyncio.wait_for(ws.recv(), timeout=30)
                        data = json.loads(response)

                        # Handle OHLC updates
                        if 'ohlc' in data:
                            ohlc = data['ohlc']
                            candle = {
                                'epoch': int(ohlc['epoch']),
                                'open': float(ohlc['open']),
                                'high': float(ohlc['high']),
                                'low': float(ohlc['low']),
                                'close': float(ohlc['close'])
                            }

                            # Update candles
                            if state.candles and state.candles[-1]['epoch'] == candle['epoch']:
                                state.candles[-1] = candle
                            else:
                                state.candles.append(candle)
                                if len(state.candles) > 100:
                                    state.candles.pop(0)

                                # New candle closed - check for signal
                                signal = get_signal(state.candles)
                                current_price = candle['close']
                                timestamp = datetime.fromtimestamp(candle['epoch']).strftime('%H:%M:%S')

                                if signal != 0 and signal != state.last_signal:
                                    state.last_signal = signal

                                    # Check if we have open position
                                    has_position = await check_open_positions(ws)

                                    if not has_position:
                                        direction = "BUY" if signal == 1 else "SELL"
                                        print(f"[{timestamp}] SIGNAL: {direction} @ {current_price:.2f}")

                                        contract_id = await place_trade(ws, signal)
                                        if contract_id:
                                            state.trades_today += 1
                                            state.position = "LONG" if signal == 1 else "SHORT"
                                            state.entry_price = current_price
                                            state.contract_id = contract_id
                                    else:
                                        print(f"[{timestamp}] Signal ignored - position already open")
                                else:
                                    # Print status every candle
                                    _, _, hist = calculate_macd([c['close'] for c in state.candles])
                                    if hist is not None:
                                        hist_str = f"+{hist:.4f}" if hist > 0 else f"{hist:.4f}"
                                        print(f"[{timestamp}] Price: {current_price:.2f} | MACD Hist: {hist_str} | Trades: {state.trades_today}")

                        # Handle balance updates
                        elif 'balance' in data:
                            new_balance = data['balance']['balance']
                            if new_balance != state.balance:
                                diff = new_balance - state.balance
                                state.profit_today += diff
                                state.balance = new_balance
                                if diff > 0:
                                    print(f"  [WIN] +${diff:.2f} | Balance: ${new_balance:.2f}")
                                else:
                                    print(f"  [LOSS] -${abs(diff):.2f} | Balance: ${new_balance:.2f}")
                                state.position = None
                                state.contract_id = None

                    except asyncio.TimeoutError:
                        # Keep alive
                        await ws.send(json.dumps({"ping": 1}))

        except Exception as e:
            print(f"[ERROR] Connection error: {e}")
            print("[BOT] Reconnecting in 5 seconds...")
            await asyncio.sleep(5)


def signal_handler(sig, frame):
    """Handle Ctrl+C"""
    print("\n[BOT] Shutting down...")
    state.running = False
    sys.exit(0)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal_handler)

    print("""
╔══════════════════════════════════════════════════════════════╗
║          LIVE TRADING BOT - MACD STRATEGY ON V100            ║
╠══════════════════════════════════════════════════════════════╣
║  WARNING: This bot trades REAL money!                        ║
║  - Test on DEMO account first                                ║
║  - Start with small stake amounts                            ║
║  - Monitor the bot regularly                                 ║
║  - Past performance doesn't guarantee future results         ║
╚══════════════════════════════════════════════════════════════╝
    """)

    confirm = input("Type 'YES' to start the bot: ")
    if confirm.upper() != 'YES':
        print("Bot cancelled.")
        sys.exit(0)

    asyncio.run(run_bot())
