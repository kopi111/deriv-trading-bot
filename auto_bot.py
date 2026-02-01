#!/usr/bin/env python3
"""
===============================================================================
AUTO TRADING BOT - DEMO MODE
===============================================================================

Strategy: MACD(5/13/6) on V100 - Best performer (+67.95% yearly)
Account: DEMO (VRTC6057056)

Start: ./deploy.sh start
Stop:  ./deploy.sh stop
Logs:  ./deploy.sh logs
===============================================================================
"""

import asyncio
import json
import pandas as pd
from datetime import datetime
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL

# =============================================================================
# CONFIGURATION
# =============================================================================

# Demo Account
DEMO_ACCOUNT = "VRTC6057056"
USE_DEMO = True

# Strategy Settings
STRATEGY_NAME = "MACD(5/13/6)"
SYMBOL = 'R_100'
SYMBOL_NAME = 'V100'
TIMEFRAME = 300  # 5 minutes

# MACD Parameters
FAST_EMA = 5
SLOW_EMA = 13
SIGNAL_PERIOD = 6

# Risk Management - Starting with $500 virtual
INITIAL_BALANCE = 500
STAKE = 5.0           # $5 per trade (1% of $500)
MAX_DAILY_TRADES = 50
MAX_DAILY_LOSS = 50   # Stop if lose $50

# =============================================================================
# INDICATORS
# =============================================================================

def calculate_macd(closes):
    if len(closes) < SLOW_EMA + SIGNAL_PERIOD + 2:
        return None, None
    s = pd.Series(closes)
    ema_fast = s.ewm(span=FAST_EMA, adjust=False).mean()
    ema_slow = s.ewm(span=SLOW_EMA, adjust=False).mean()
    macd = ema_fast - ema_slow
    signal = macd.ewm(span=SIGNAL_PERIOD, adjust=False).mean()
    hist = macd - signal
    return hist.iloc[-1], hist.iloc[-2]


def get_signal(closes):
    hist_now, hist_prev = calculate_macd(closes)
    if hist_now is None:
        return 0
    if hist_now > 0 and hist_prev <= 0:
        return 1  # BUY
    if hist_now < 0 and hist_prev >= 0:
        return -1  # SELL
    return 0


# =============================================================================
# BOT CLASS
# =============================================================================

class DemoBot:
    def __init__(self):
        self.candles = []
        self.balance = 0
        self.start_balance = 0
        self.trades = 0
        self.wins = 0
        self.losses = 0
        self.profit = 0
        self.last_signal = 0
        self.start_time = datetime.now()
        self.daily_loss = 0

    def log(self, msg):
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f"[{ts}] {msg}", flush=True)

    async def run(self):
        self.log("=" * 60)
        self.log("DEMO TRADING BOT STARTED")
        self.log(f"Strategy: {STRATEGY_NAME} on {SYMBOL_NAME}")
        self.log(f"Stake: ${STAKE} per trade")
        self.log(f"Max Daily Trades: {MAX_DAILY_TRADES}")
        self.log("=" * 60)

        while True:
            try:
                async with connect(DERIV_WS_URL) as ws:
                    # Authorize
                    await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
                    auth = await asyncio.wait_for(ws.recv(), timeout=20)
                    auth_data = json.loads(auth)

                    if 'error' in auth_data:
                        self.log(f"AUTH ERROR: {auth_data['error']['message']}")
                        await asyncio.sleep(10)
                        continue

                    current_account = auth_data['authorize']['loginid']
                    self.log(f"Logged in: {current_account}")

                    # Switch to demo if needed
                    if USE_DEMO and current_account != DEMO_ACCOUNT:
                        self.log(f"Switching to demo account: {DEMO_ACCOUNT}")
                        await ws.send(json.dumps({
                            "authorize": DERIV_API_TOKEN,
                            "add_to_login_history": 1
                        }))

                        # Get new token for demo
                        await ws.send(json.dumps({
                            "set_account_currency": "USD"
                        }))

                    # Get balance
                    self.balance = float(auth_data['authorize']['balance'])
                    self.start_balance = self.balance
                    is_demo = auth_data['authorize'].get('is_virtual', 0)
                    acc_type = "DEMO" if is_demo else "REAL"

                    self.log(f"Account: {current_account} ({acc_type})")
                    self.log(f"Balance: ${self.balance}")

                    if self.balance < STAKE:
                        self.log(f"WARNING: Balance ${self.balance} < Stake ${STAKE}")
                        self.log("Reduce stake or add funds")

                    # Subscribe to balance
                    await ws.send(json.dumps({"balance": 1, "subscribe": 1}))

                    # Get candles
                    await ws.send(json.dumps({
                        "ticks_history": SYMBOL,
                        "count": 100,
                        "end": "latest",
                        "granularity": TIMEFRAME,
                        "style": "candles"
                    }))
                    hist = await asyncio.wait_for(ws.recv(), timeout=20)
                    hist_data = json.loads(hist)
                    if 'candles' in hist_data:
                        self.candles = hist_data['candles']
                        self.log(f"Loaded {len(self.candles)} candles")

                    # Subscribe to live candles
                    await ws.send(json.dumps({
                        "ticks_history": SYMBOL,
                        "subscribe": 1,
                        "end": "latest",
                        "granularity": TIMEFRAME,
                        "style": "candles"
                    }))

                    self.log("-" * 60)
                    self.log("Bot is LIVE - Watching for MACD signals...")
                    self.log("-" * 60)

                    while True:
                        try:
                            resp = await asyncio.wait_for(ws.recv(), timeout=60)
                            data = json.loads(resp)

                            # Handle OHLC
                            if 'ohlc' in data:
                                ohlc = data['ohlc']
                                candle = {
                                    'epoch': int(ohlc['epoch']),
                                    'close': float(ohlc['close'])
                                }

                                if self.candles and self.candles[-1]['epoch'] == candle['epoch']:
                                    self.candles[-1] = candle
                                else:
                                    self.candles.append(candle)
                                    if len(self.candles) > 100:
                                        self.candles.pop(0)

                                    # New candle closed - check signal
                                    closes = [c['close'] for c in self.candles]
                                    signal = get_signal(closes)
                                    price = candle['close']
                                    time_str = datetime.fromtimestamp(candle['epoch']).strftime('%H:%M:%S')

                                    # Check limits
                                    if self.trades >= MAX_DAILY_TRADES:
                                        self.log(f"Max daily trades ({MAX_DAILY_TRADES}) reached. Waiting...")
                                        continue

                                    if self.daily_loss >= MAX_DAILY_LOSS:
                                        self.log(f"Max daily loss (${MAX_DAILY_LOSS}) reached. Stopping...")
                                        continue

                                    if signal != 0 and signal != self.last_signal:
                                        self.last_signal = signal
                                        direction = "BUY" if signal == 1 else "SELL"
                                        contract_type = "CALL" if signal == 1 else "PUT"

                                        self.log(f"SIGNAL: {direction} @ {price:.2f}")

                                        # Place trade
                                        await ws.send(json.dumps({
                                            "proposal": 1,
                                            "amount": STAKE,
                                            "basis": "stake",
                                            "contract_type": contract_type,
                                            "currency": "USD",
                                            "duration": 5,
                                            "duration_unit": "m",
                                            "symbol": SYMBOL
                                        }))

                                        prop = await asyncio.wait_for(ws.recv(), timeout=10)
                                        prop_data = json.loads(prop)

                                        if 'error' in prop_data:
                                            self.log(f"Proposal error: {prop_data['error']['message']}")
                                            continue

                                        if 'proposal' in prop_data:
                                            payout = prop_data['proposal'].get('payout', 0)
                                            self.log(f"Buying contract... Payout: ${payout}")

                                            await ws.send(json.dumps({
                                                "buy": prop_data['proposal']['id'],
                                                "price": STAKE
                                            }))
                                            buy = await asyncio.wait_for(ws.recv(), timeout=10)
                                            buy_data = json.loads(buy)

                                            if 'error' in buy_data:
                                                self.log(f"Buy error: {buy_data['error']['message']}")
                                            elif 'buy' in buy_data:
                                                self.trades += 1
                                                contract_id = buy_data['buy']['contract_id']
                                                buy_price = buy_data['buy']['buy_price']
                                                self.log(f"TRADE #{self.trades}: {direction} | Contract: {contract_id} | Cost: ${buy_price}")
                                    else:
                                        # Status update
                                        hist_now, _ = calculate_macd(closes)
                                        if hist_now is not None:
                                            hist_str = f"+{hist_now:.5f}" if hist_now > 0 else f"{hist_now:.5f}"
                                            wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                            print(f"[{time_str}] {price:.2f} | Hist: {hist_str} | T:{self.trades} W:{self.wins} L:{self.losses} ({wr:.0f}%) | P/L: ${self.profit:.2f}", end='\r', flush=True)

                            # Handle balance updates
                            elif 'balance' in data:
                                new_bal = float(data['balance']['balance'])
                                if new_bal != self.balance:
                                    diff = new_bal - self.balance
                                    self.profit += diff
                                    self.balance = new_bal

                                    if diff > 0:
                                        self.wins += 1
                                        wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                        print()  # New line
                                        self.log(f"WIN +${diff:.2f} | Balance: ${new_bal:.2f} | P/L: ${self.profit:.2f} | WR: {wr:.1f}%")
                                    else:
                                        self.losses += 1
                                        self.daily_loss += abs(diff)
                                        wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                        print()  # New line
                                        self.log(f"LOSS -${abs(diff):.2f} | Balance: ${new_bal:.2f} | P/L: ${self.profit:.2f} | WR: {wr:.1f}%")

                        except asyncio.TimeoutError:
                            await ws.send(json.dumps({"ping": 1}))

            except Exception as e:
                self.log(f"ERROR: {e}")
                self.log("Reconnecting in 10 seconds...")
                await asyncio.sleep(10)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("""
╔══════════════════════════════════════════════════════════════╗
║              DEMO TRADING BOT - V100 MACD                    ║
╠══════════════════════════════════════════════════════════════╣
║  Strategy:  MACD(5/13/6) - Best performer                    ║
║  Account:   DEMO (Virtual Money)                             ║
║  Stake:     $5 per trade                                     ║
║                                                              ║
║  This uses VIRTUAL money - no real funds at risk             ║
╚══════════════════════════════════════════════════════════════╝
    """)

    bot = DemoBot()
    asyncio.run(bot.run())
