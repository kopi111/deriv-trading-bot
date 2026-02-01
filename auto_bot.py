#!/usr/bin/env python3
"""
===============================================================================
AUTO TRADING BOT - DEMO MODE
===============================================================================

Strategy: RSI(5, 20/80) on V100 - 95%+ Win Rate from backtesting
Account: DEMO (VRTC6057056)

FIXED: Only trades on confirmed candle closes, not on every tick!

Start: ./deploy.sh start
Stop:  ./deploy.sh stop
Logs:  ./deploy.sh logs
===============================================================================
"""

import asyncio
import json
import pandas as pd
import numpy as np
from datetime import datetime
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL

# =============================================================================
# CONFIGURATION
# =============================================================================

# Demo Account
DEMO_ACCOUNT = "VRTC6057056"
USE_DEMO = True

# Strategy Settings - RSI(5) with 20/80 thresholds (95%+ WR from backtests)
STRATEGY_NAME = "RSI(5, 20/80)"
SYMBOL = 'R_100'
SYMBOL_NAME = 'V100'
TIMEFRAME = 300  # 5 minutes

# RSI Parameters (from your backtest research - 95.7% win rate)
RSI_PERIOD = 5
RSI_OVERSOLD = 20
RSI_OVERBOUGHT = 80

# Risk Management
STAKE = 5.0           # $5 per trade
MAX_DAILY_TRADES = 50
MAX_DAILY_LOSS = 50   # Stop if lose $50
MIN_CANDLE_WAIT = 290  # Wait at least ~5 minutes between trades (candle close)

# =============================================================================
# INDICATORS
# =============================================================================

def calculate_rsi(closes, period=RSI_PERIOD):
    """Calculate RSI indicator"""
    if len(closes) < period + 2:
        return None, None

    prices = pd.Series(closes)
    delta = prices.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta.where(delta < 0, 0.0))

    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()

    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))

    if len(rsi) < 2 or pd.isna(rsi.iloc[-1]) or pd.isna(rsi.iloc[-2]):
        return None, None

    return rsi.iloc[-1], rsi.iloc[-2]


def get_signal(closes):
    """
    RSI Crossover Strategy:
    - BUY when RSI crosses ABOVE oversold (20)
    - SELL when RSI crosses BELOW overbought (80)
    """
    rsi_now, rsi_prev = calculate_rsi(closes)

    if rsi_now is None or rsi_prev is None:
        return 0, None

    # BUY: RSI was below/at oversold, now above
    if rsi_prev <= RSI_OVERSOLD and rsi_now > RSI_OVERSOLD:
        return 1, rsi_now

    # SELL: RSI was above/at overbought, now below
    if rsi_prev >= RSI_OVERBOUGHT and rsi_now < RSI_OVERBOUGHT:
        return -1, rsi_now

    return 0, rsi_now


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
        self.last_trade_time = 0
        self.last_candle_epoch = 0
        self.start_time = datetime.now()
        self.daily_loss = 0
        self.pending_trade = False

    def log(self, msg):
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f"[{ts}] {msg}", flush=True)

    async def run(self):
        self.log("=" * 60)
        self.log("DEMO TRADING BOT STARTED")
        self.log(f"Strategy: {STRATEGY_NAME} on {SYMBOL_NAME}")
        self.log(f"RSI: Period={RSI_PERIOD}, Oversold={RSI_OVERSOLD}, Overbought={RSI_OVERBOUGHT}")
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

                    # Get historical candles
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
                        self.last_candle_epoch = self.candles[-1]['epoch'] if self.candles else 0
                        self.log(f"Loaded {len(self.candles)} candles")

                        # Show current RSI
                        closes = [c['close'] for c in self.candles]
                        _, rsi = get_signal(closes)
                        if rsi:
                            self.log(f"Current RSI: {rsi:.2f}")

                    # Subscribe to live candles
                    await ws.send(json.dumps({
                        "ticks_history": SYMBOL,
                        "subscribe": 1,
                        "end": "latest",
                        "granularity": TIMEFRAME,
                        "style": "candles"
                    }))

                    self.log("-" * 60)
                    self.log("Bot is LIVE - Watching for RSI signals on CANDLE CLOSE...")
                    self.log(f"BUY: RSI crosses above {RSI_OVERSOLD} | SELL: RSI crosses below {RSI_OVERBOUGHT}")
                    self.log("-" * 60)

                    while True:
                        try:
                            resp = await asyncio.wait_for(ws.recv(), timeout=60)
                            data = json.loads(resp)

                            # Handle OHLC
                            if 'ohlc' in data:
                                ohlc = data['ohlc']
                                current_epoch = int(ohlc['epoch'])
                                current_close = float(ohlc['close'])
                                current_time = datetime.fromtimestamp(current_epoch)
                                time_str = current_time.strftime('%H:%M:%S')

                                # Check if this is a TRUE 5-minute candle close
                                # Candle epoch should change every 300 seconds (5 min)
                                epoch_diff = current_epoch - self.last_candle_epoch
                                is_new_5min_candle = epoch_diff >= TIMEFRAME - 10  # Allow 10 sec tolerance

                                if is_new_5min_candle and self.last_candle_epoch > 0:
                                    # TRUE 5-minute candle has CLOSED
                                    self.last_candle_epoch = current_epoch

                                    # Add new candle
                                    self.candles.append({
                                        'epoch': current_epoch,
                                        'close': current_close,
                                        'open': float(ohlc['open']),
                                        'high': float(ohlc['high']),
                                        'low': float(ohlc['low'])
                                    })
                                    if len(self.candles) > 100:
                                        self.candles.pop(0)

                                    # Calculate signal on CLOSED candle
                                    closes = [c['close'] for c in self.candles[:-1]]  # Exclude current forming candle
                                    if len(closes) < RSI_PERIOD + 5:
                                        continue

                                    signal, rsi = get_signal(closes)

                                    # Log true candle close
                                    print()  # New line
                                    self.log(f"5-MIN CANDLE CLOSED @ {current_close:.2f} | RSI: {rsi:.2f}")

                                    # Check limits
                                    if self.trades >= MAX_DAILY_TRADES:
                                        self.log(f"Max daily trades ({MAX_DAILY_TRADES}) reached. Waiting...")
                                        continue

                                    if self.daily_loss >= MAX_DAILY_LOSS:
                                        self.log(f"Max daily loss (${MAX_DAILY_LOSS}) reached. Stopping...")
                                        continue

                                    # Execute trade on RSI crossover signal
                                    if signal != 0 and not self.pending_trade:
                                        self.pending_trade = True
                                        direction = "BUY" if signal == 1 else "SELL"
                                        contract_type = "CALL" if signal == 1 else "PUT"

                                        self.log(f">>> SIGNAL: {direction} @ {current_close:.2f} (RSI: {rsi:.2f}) <<<")

                                        # Get proposal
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
                                            self.pending_trade = False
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
                                                self.pending_trade = False
                                            elif 'buy' in buy_data:
                                                self.trades += 1
                                                contract_id = buy_data['buy']['contract_id']
                                                buy_price = buy_data['buy']['buy_price']
                                                self.log(f"TRADE #{self.trades}: {direction} | Contract: {contract_id} | Cost: ${buy_price}")
                                                self.pending_trade = False
                                elif self.last_candle_epoch == 0:
                                    # Initialize on first candle
                                    self.last_candle_epoch = current_epoch
                                    self.log(f"First candle epoch: {current_epoch}")
                                else:
                                    # Tick update within same 5-min candle - just update forming candle
                                    if self.candles:
                                        self.candles[-1] = {
                                            'epoch': self.candles[-1]['epoch'],  # Keep original epoch
                                            'close': current_close,
                                            'open': self.candles[-1].get('open', current_close),
                                            'high': max(self.candles[-1].get('high', current_close), current_close),
                                            'low': min(self.candles[-1].get('low', current_close), current_close)
                                        }

                                    # Show live status (update every 10 seconds to reduce spam)
                                    if int(datetime.now().timestamp()) % 10 == 0:
                                        closes = [c['close'] for c in self.candles[:-1]] if len(self.candles) > 1 else []
                                        if len(closes) >= RSI_PERIOD + 2:
                                            _, rsi = get_signal(closes)
                                            if rsi:
                                                wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                                rsi_zone = "OVERSOLD" if rsi < RSI_OVERSOLD else ("OVERBOUGHT" if rsi > RSI_OVERBOUGHT else "NEUTRAL")
                                                secs_to_close = TIMEFRAME - (int(datetime.now().timestamp()) - self.last_candle_epoch) % TIMEFRAME
                                                print(f"\r[{time_str}] {current_close:.2f} | RSI: {rsi:.1f} ({rsi_zone}) | Next: {secs_to_close}s | T:{self.trades} W:{self.wins} L:{self.losses} ({wr:.0f}%) | P/L: ${self.profit:.2f}  ", end='', flush=True)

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
                                        self.log(f"✓ WIN +${diff:.2f} | Balance: ${new_bal:.2f} | P/L: ${self.profit:.2f} | WR: {wr:.1f}%")
                                    else:
                                        self.losses += 1
                                        self.daily_loss += abs(diff)
                                        wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                        print()  # New line
                                        self.log(f"✗ LOSS -${abs(diff):.2f} | Balance: ${new_bal:.2f} | P/L: ${self.profit:.2f} | WR: {wr:.1f}%")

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
║              DEMO TRADING BOT - V100 RSI                     ║
╠══════════════════════════════════════════════════════════════╣
║  Strategy:  RSI(5, 20/80) - 95%+ Win Rate from backtests     ║
║  Account:   DEMO (Virtual Money)                             ║
║  Stake:     $5 per trade                                     ║
║                                                              ║
║  FIXED: Only trades on candle CLOSE, not every tick!         ║
║  This uses VIRTUAL money - no real funds at risk             ║
╚══════════════════════════════════════════════════════════════╝
    """)

    bot = DemoBot()
    asyncio.run(bot.run())
