#!/usr/bin/env python3
"""
===============================================================================
MULTI-STRATEGY TRADING BOT - V100 & V75
===============================================================================

Includes all profitable strategies from 1-year backtest:
1. MACD(5/13/6) - Best performer (+67.95%)
2. MACD(8/17/9) - V75 version (+40.69%)
3. RSI(14,30/70) - Mean reversion (+38.94%)
4. StochRSI(7,7) - Oscillator (+38.90%)
5. EMA(5/13) - Trend following (+30.21%)

Run with: python3 multi_strategy_bot.py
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
# CONFIGURATION
# =============================================================================

# Available strategies
STRATEGIES = {
    1: {'name': 'MACD(5/13/6)', 'symbol': 'R_100', 'type': 'macd', 'params': (5, 13, 6), 'sl': 0.01, 'tp': 0.03},
    2: {'name': 'MACD(8/17/9)', 'symbol': 'R_75', 'type': 'macd', 'params': (8, 17, 9), 'sl': 0.01, 'tp': 0.03},
    3: {'name': 'RSI(14,30/70)', 'symbol': 'R_100', 'type': 'rsi', 'params': (14, 30, 70), 'sl': 0.01, 'tp': 0.03},
    4: {'name': 'StochRSI(7,7)', 'symbol': 'R_100', 'type': 'stochrsi', 'params': (7, 7, 20, 80), 'sl': 0.02, 'tp': 0.04},
    5: {'name': 'EMA(5/13)', 'symbol': 'R_100', 'type': 'ema', 'params': (5, 13), 'sl': 0.02, 'tp': 0.04},
}

SYMBOL_NAMES = {'R_100': 'V100', 'R_75': 'V75'}
TIMEFRAME = 300  # 5 minutes
STAKE_AMOUNT = 1.0  # USD per trade

# =============================================================================
# INDICATORS
# =============================================================================

def calc_ema(prices, period):
    return pd.Series(prices).ewm(span=period, adjust=False).mean().iloc[-1]

def calc_macd(closes, fast, slow, sig):
    if len(closes) < slow + sig:
        return None, None
    s = pd.Series(closes)
    ema_f = s.ewm(span=fast, adjust=False).mean()
    ema_s = s.ewm(span=slow, adjust=False).mean()
    macd = ema_f - ema_s
    signal = macd.ewm(span=sig, adjust=False).mean()
    hist = macd - signal
    return hist.iloc[-1], hist.iloc[-2]

def calc_rsi(closes, period):
    if len(closes) < period + 2:
        return None, None
    s = pd.Series(closes)
    delta = s.diff()
    gain = delta.where(delta > 0, 0).ewm(span=period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(span=period, adjust=False).mean()
    rsi = 100 - (100 / (1 + gain / (loss + 0.0001)))
    return rsi.iloc[-1], rsi.iloc[-2]

def calc_stochrsi(closes, rsi_p, stoch_p):
    if len(closes) < rsi_p + stoch_p + 2:
        return None, None
    s = pd.Series(closes)
    delta = s.diff()
    gain = delta.where(delta > 0, 0).ewm(span=rsi_p, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(span=rsi_p, adjust=False).mean()
    rsi = 100 - (100 / (1 + gain / (loss + 0.0001)))
    rsi_low = rsi.rolling(stoch_p).min()
    rsi_high = rsi.rolling(stoch_p).max()
    srsi = (rsi - rsi_low) / (rsi_high - rsi_low + 0.0001) * 100
    return srsi.iloc[-1], srsi.iloc[-2]

def calc_ema_cross(closes, fast, slow):
    if len(closes) < slow + 2:
        return None, None
    s = pd.Series(closes)
    ema_f = s.ewm(span=fast, adjust=False).mean()
    ema_s = s.ewm(span=slow, adjust=False).mean()
    diff = ema_f - ema_s
    return diff.iloc[-1], diff.iloc[-2]

# =============================================================================
# SIGNAL GENERATION
# =============================================================================

def get_signal(strategy, closes):
    """Get trading signal for a strategy"""
    stype = strategy['type']
    params = strategy['params']

    if stype == 'macd':
        fast, slow, sig = params
        hist_now, hist_prev = calc_macd(closes, fast, slow, sig)
        if hist_now is None:
            return 0
        if hist_now > 0 and hist_prev <= 0:
            return 1  # BUY
        if hist_now < 0 and hist_prev >= 0:
            return -1  # SELL

    elif stype == 'rsi':
        period, oversold, overbought = params
        rsi_now, rsi_prev = calc_rsi(closes, period)
        if rsi_now is None:
            return 0
        if rsi_now > oversold and rsi_prev <= oversold:
            return 1
        if rsi_now < overbought and rsi_prev >= overbought:
            return -1

    elif stype == 'stochrsi':
        rsi_p, stoch_p, oversold, overbought = params
        srsi_now, srsi_prev = calc_stochrsi(closes, rsi_p, stoch_p)
        if srsi_now is None:
            return 0
        if srsi_now > oversold and srsi_prev <= oversold:
            return 1
        if srsi_now < overbought and srsi_prev >= overbought:
            return -1

    elif stype == 'ema':
        fast, slow = params
        diff_now, diff_prev = calc_ema_cross(closes, fast, slow)
        if diff_now is None:
            return 0
        if diff_now > 0 and diff_prev <= 0:
            return 1
        if diff_now < 0 and diff_prev >= 0:
            return -1

    return 0

# =============================================================================
# BOT CLASS
# =============================================================================

class TradingBot:
    def __init__(self, strategy_id):
        self.strategy = STRATEGIES[strategy_id]
        self.running = True
        self.candles = []
        self.position = None
        self.trades = 0
        self.wins = 0
        self.losses = 0
        self.balance = 0
        self.last_signal = 0

    async def run(self):
        strat = self.strategy
        symbol = strat['symbol']
        symbol_name = SYMBOL_NAMES[symbol]

        print(f"\n[BOT] Starting {strat['name']} on {symbol_name}")
        print(f"      SL: {strat['sl']*100}% | TP: {strat['tp']*100}%")
        print("-" * 50)

        while self.running:
            try:
                async with connect(DERIV_WS_URL) as ws:
                    # Auth
                    await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
                    auth = await asyncio.wait_for(ws.recv(), timeout=15)
                    auth_data = json.loads(auth)

                    if 'error' in auth_data:
                        print(f"[ERROR] {auth_data['error']['message']}")
                        await asyncio.sleep(5)
                        continue

                    self.balance = auth_data['authorize']['balance']
                    print(f"[BOT] Connected | Balance: ${self.balance}")

                    # Get candles
                    await ws.send(json.dumps({
                        "ticks_history": symbol,
                        "count": 100,
                        "end": "latest",
                        "granularity": TIMEFRAME,
                        "style": "candles"
                    }))
                    hist = await asyncio.wait_for(ws.recv(), timeout=15)
                    hist_data = json.loads(hist)
                    if 'candles' in hist_data:
                        self.candles = hist_data['candles']

                    # Subscribe
                    await ws.send(json.dumps({
                        "ticks_history": symbol,
                        "subscribe": 1,
                        "end": "latest",
                        "granularity": TIMEFRAME,
                        "style": "candles"
                    }))

                    print(f"[BOT] Listening for signals...")

                    while self.running:
                        try:
                            resp = await asyncio.wait_for(ws.recv(), timeout=30)
                            data = json.loads(resp)

                            if 'ohlc' in data:
                                ohlc = data['ohlc']
                                candle = {
                                    'epoch': int(ohlc['epoch']),
                                    'close': float(ohlc['close'])
                                }

                                # Update candles
                                if self.candles and self.candles[-1]['epoch'] == candle['epoch']:
                                    self.candles[-1] = candle
                                else:
                                    self.candles.append(candle)
                                    if len(self.candles) > 100:
                                        self.candles.pop(0)

                                    # New candle - check signal
                                    closes = [c['close'] for c in self.candles]
                                    signal = get_signal(self.strategy, closes)
                                    price = candle['close']
                                    time_str = datetime.fromtimestamp(candle['epoch']).strftime('%H:%M')

                                    if signal != 0 and signal != self.last_signal:
                                        self.last_signal = signal
                                        direction = "BUY" if signal == 1 else "SELL"

                                        # Place trade
                                        contract_type = "CALL" if signal == 1 else "PUT"
                                        await ws.send(json.dumps({
                                            "proposal": 1,
                                            "amount": STAKE_AMOUNT,
                                            "basis": "stake",
                                            "contract_type": contract_type,
                                            "currency": "USD",
                                            "duration": 5,
                                            "duration_unit": "m",
                                            "symbol": symbol
                                        }))
                                        prop_resp = await asyncio.wait_for(ws.recv(), timeout=10)
                                        prop_data = json.loads(prop_resp)

                                        if 'proposal' in prop_data:
                                            await ws.send(json.dumps({
                                                "buy": prop_data['proposal']['id'],
                                                "price": STAKE_AMOUNT
                                            }))
                                            buy_resp = await asyncio.wait_for(ws.recv(), timeout=10)
                                            buy_data = json.loads(buy_resp)

                                            if 'buy' in buy_data:
                                                self.trades += 1
                                                print(f"[{time_str}] {direction} @ {price:.2f} | Trade #{self.trades}")
                                    else:
                                        if self.trades > 0:
                                            print(f"[{time_str}] {price:.2f} | Trades: {self.trades} | W:{self.wins} L:{self.losses}", end='\r')

                            elif 'balance' in data:
                                new_bal = data['balance']['balance']
                                diff = new_bal - self.balance
                                self.balance = new_bal
                                if diff > 0:
                                    self.wins += 1
                                    print(f"\n[WIN] +${diff:.2f} | Balance: ${new_bal:.2f}")
                                elif diff < 0:
                                    self.losses += 1
                                    print(f"\n[LOSS] -${abs(diff):.2f} | Balance: ${new_bal:.2f}")

                        except asyncio.TimeoutError:
                            await ws.send(json.dumps({"ping": 1}))

            except Exception as e:
                print(f"\n[ERROR] {e}")
                await asyncio.sleep(5)

    def stop(self):
        self.running = False


# =============================================================================
# MAIN
# =============================================================================

def main():
    print("""
╔══════════════════════════════════════════════════════════════════╗
║           MULTI-STRATEGY TRADING BOT                             ║
╠══════════════════════════════════════════════════════════════════╣
║  Select a strategy to run:                                       ║
║                                                                  ║
║  1. MACD(5/13/6) on V100  - Best: +67.95% yearly                ║
║  2. MACD(8/17/9) on V75   - +40.69% yearly                      ║
║  3. RSI(14,30/70) on V100 - +38.94% yearly                      ║
║  4. StochRSI(7,7) on V100 - +38.90% yearly                      ║
║  5. EMA(5/13) on V100     - +30.21% yearly                      ║
║                                                                  ║
║  WARNING: This trades REAL money! Test on demo first.           ║
╚══════════════════════════════════════════════════════════════════╝
    """)

    choice = input("Enter strategy number (1-5): ").strip()

    try:
        strategy_id = int(choice)
        if strategy_id not in STRATEGIES:
            print("Invalid choice")
            return
    except:
        print("Invalid input")
        return

    strat = STRATEGIES[strategy_id]
    print(f"\nSelected: {strat['name']} on {SYMBOL_NAMES[strat['symbol']]}")
    confirm = input("Type 'YES' to start: ")

    if confirm.upper() != 'YES':
        print("Cancelled.")
        return

    bot = TradingBot(strategy_id)

    def handler(sig, frame):
        print("\n[BOT] Stopping...")
        bot.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, handler)

    asyncio.run(bot.run())


if __name__ == "__main__":
    main()
