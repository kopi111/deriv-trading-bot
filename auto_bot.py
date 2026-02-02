#!/usr/bin/env python3
"""
===============================================================================
MULTI-SYMBOL AUTO TRADING BOT - DEMO MODE
===============================================================================

Symbols & Strategies (from backtests):
- V100 (R_100): RSI(5, 20/80) - 95.7% Win Rate
- V75 (R_75):   RSI(7, 15/85) - 95.1% Win Rate
- V50 (R_50):   RSI(9, 20/80) - 95.3% Win Rate

Account: DEMO (VRTC6057056)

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

# Timeframe
TIMEFRAME = 300  # 5 minutes

# Risk Management
STAKE = 5.0           # $5 per trade
MAX_DAILY_TRADES = 50
MAX_DAILY_LOSS = 50   # Stop if lose $50

# Symbol configurations from backtest results
SYMBOLS = {
    'R_100': {
        'name': 'V100',
        'rsi_period': 5,
        'rsi_oversold': 20,
        'rsi_overbought': 80,
        'win_rate': '95.7%'
    },
    'R_75': {
        'name': 'V75',
        'rsi_period': 7,
        'rsi_oversold': 15,
        'rsi_overbought': 85,
        'win_rate': '95.1%'
    },
    'R_50': {
        'name': 'V50',
        'rsi_period': 9,
        'rsi_oversold': 20,
        'rsi_overbought': 80,
        'win_rate': '95.3%'
    }
}

# =============================================================================
# INDICATORS
# =============================================================================

def calculate_rsi(closes, period):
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


def get_signal(closes, rsi_period, rsi_oversold, rsi_overbought):
    """
    RSI Crossover Strategy:
    - BUY when RSI crosses ABOVE oversold
    - SELL when RSI crosses BELOW overbought
    """
    rsi_now, rsi_prev = calculate_rsi(closes, rsi_period)

    if rsi_now is None or rsi_prev is None:
        return 0, None

    # BUY: RSI was below/at oversold, now above
    if rsi_prev <= rsi_oversold and rsi_now > rsi_oversold:
        return 1, rsi_now

    # SELL: RSI was above/at overbought, now below
    if rsi_prev >= rsi_overbought and rsi_now < rsi_overbought:
        return -1, rsi_now

    return 0, rsi_now


# =============================================================================
# SYMBOL STATE CLASS
# =============================================================================

class SymbolState:
    def __init__(self, symbol, config):
        self.symbol = symbol
        self.name = config['name']
        self.rsi_period = config['rsi_period']
        self.rsi_oversold = config['rsi_oversold']
        self.rsi_overbought = config['rsi_overbought']
        self.candles = []
        self.last_candle_epoch = 0
        self.current_rsi = 50
        self.current_price = 0
        self.pending_trade = False


# =============================================================================
# BOT CLASS
# =============================================================================

class MultiSymbolBot:
    def __init__(self):
        # Initialize state for each symbol
        self.symbol_states = {}
        for symbol, config in SYMBOLS.items():
            self.symbol_states[symbol] = SymbolState(symbol, config)

        self.balance = 0
        self.start_balance = 0
        self.trades = 0
        self.wins = 0
        self.losses = 0
        self.profit = 0
        self.start_time = datetime.now()
        self.daily_loss = 0
        self.recent_trades = []
        self.log_messages = []
        self.last_trade_direction = "BUY"
        self.last_trade_symbol = "V100"

    def log(self, msg):
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f"[{ts}] {msg}", flush=True)
        # Store for dashboard
        self.log_messages.append(f"[{ts}] {msg}")
        if len(self.log_messages) > 50:
            self.log_messages.pop(0)

    def write_status(self):
        """Write current status to JSON for dashboard"""
        try:
            # Get first symbol's candle epoch for countdown
            first_symbol = list(self.symbol_states.values())[0]
            secs_to_close = TIMEFRAME - (int(datetime.now().timestamp()) - first_symbol.last_candle_epoch) % TIMEFRAME if first_symbol.last_candle_epoch > 0 else 300

            # Build symbol data for dashboard
            symbols_data = {}
            for symbol, state in self.symbol_states.items():
                symbols_data[state.name] = {
                    "symbol": symbol,
                    "rsi": state.current_rsi,
                    "price": state.current_price,
                    "rsi_period": state.rsi_period,
                    "rsi_oversold": state.rsi_oversold,
                    "rsi_overbought": state.rsi_overbought
                }

            status = {
                "balance": self.balance,
                "startBalance": self.start_balance,
                "profit": self.profit,
                "wins": self.wins,
                "losses": self.losses,
                "nextCandle": secs_to_close,
                "recentTrades": self.recent_trades[-10:],
                "log": self.log_messages[-30:],
                "symbols": symbols_data,
                # Keep legacy fields for backward compatibility
                "rsi": first_symbol.current_rsi,
                "price": first_symbol.current_price
            }
            with open("dashboard/status.json", "w") as f:
                json.dump(status, f)
        except Exception as e:
            pass  # Don't crash on dashboard write errors

    async def run(self):
        self.log("=" * 70)
        self.log("MULTI-SYMBOL DEMO TRADING BOT STARTED")
        self.log("=" * 70)
        for symbol, config in SYMBOLS.items():
            self.log(f"  {config['name']} ({symbol}): RSI({config['rsi_period']}, {config['rsi_oversold']}/{config['rsi_overbought']}) - {config['win_rate']} WR")
        self.log(f"Stake: ${STAKE} per trade | Max Daily Trades: {MAX_DAILY_TRADES}")
        self.log("=" * 70)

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

                    # Subscribe to balance
                    await ws.send(json.dumps({"balance": 1, "subscribe": 1}))

                    # Load historical candles and subscribe for each symbol
                    for symbol in SYMBOLS.keys():
                        state = self.symbol_states[symbol]

                        # Get historical candles
                        await ws.send(json.dumps({
                            "ticks_history": symbol,
                            "count": 100,
                            "end": "latest",
                            "granularity": TIMEFRAME,
                            "style": "candles"
                        }))
                        hist = await asyncio.wait_for(ws.recv(), timeout=20)
                        hist_data = json.loads(hist)

                        if 'candles' in hist_data:
                            state.candles = hist_data['candles']
                            state.last_candle_epoch = state.candles[-1]['epoch'] if state.candles else 0

                            # Calculate current RSI
                            closes = [c['close'] for c in state.candles]
                            _, rsi = get_signal(closes, state.rsi_period, state.rsi_oversold, state.rsi_overbought)
                            if rsi:
                                state.current_rsi = rsi
                            self.log(f"[{state.name}] Loaded {len(state.candles)} candles | RSI: {state.current_rsi:.2f}")

                        # Subscribe to live candles
                        await ws.send(json.dumps({
                            "ticks_history": symbol,
                            "subscribe": 1,
                            "end": "latest",
                            "granularity": TIMEFRAME,
                            "style": "candles"
                        }))

                    self.log("-" * 70)
                    self.log("Bot is LIVE - Watching all symbols for RSI signals on CANDLE CLOSE...")
                    self.log("-" * 70)
                    self.write_status()

                    while True:
                        try:
                            resp = await asyncio.wait_for(ws.recv(), timeout=60)
                            data = json.loads(resp)

                            # Handle OHLC for any symbol
                            if 'ohlc' in data:
                                ohlc = data['ohlc']
                                symbol = ohlc.get('symbol', '')

                                if symbol not in self.symbol_states:
                                    continue

                                state = self.symbol_states[symbol]
                                current_epoch = int(ohlc['epoch'])
                                current_close = float(ohlc['close'])
                                current_time = datetime.fromtimestamp(current_epoch)
                                time_str = current_time.strftime('%H:%M:%S')

                                # Check if this is a TRUE 5-minute candle close
                                epoch_diff = current_epoch - state.last_candle_epoch
                                is_new_5min_candle = epoch_diff >= TIMEFRAME - 10

                                if is_new_5min_candle and state.last_candle_epoch > 0:
                                    # TRUE 5-minute candle has CLOSED
                                    state.last_candle_epoch = current_epoch

                                    # Add new candle
                                    state.candles.append({
                                        'epoch': current_epoch,
                                        'close': current_close,
                                        'open': float(ohlc['open']),
                                        'high': float(ohlc['high']),
                                        'low': float(ohlc['low'])
                                    })
                                    if len(state.candles) > 100:
                                        state.candles.pop(0)

                                    # Calculate signal on CLOSED candle
                                    closes = [c['close'] for c in state.candles]
                                    if len(closes) < state.rsi_period + 5:
                                        continue

                                    signal, rsi = get_signal(closes, state.rsi_period, state.rsi_oversold, state.rsi_overbought)

                                    # Update RSI for dashboard
                                    if rsi:
                                        state.current_rsi = rsi
                                    state.current_price = current_close
                                    self.write_status()

                                    # Log candle close
                                    print()
                                    rsi_zone = "OVERSOLD" if rsi and rsi < state.rsi_oversold else ("OVERBOUGHT" if rsi and rsi > state.rsi_overbought else "")
                                    zone_str = f" [{rsi_zone}]" if rsi_zone else ""
                                    self.log(f"[{state.name}] 5-MIN CANDLE CLOSED @ {current_close:.2f} | RSI: {rsi:.2f}{zone_str}")

                                    # Check limits
                                    if self.trades >= MAX_DAILY_TRADES:
                                        continue

                                    if self.daily_loss >= MAX_DAILY_LOSS:
                                        continue

                                    # Execute trade on RSI crossover signal
                                    if signal != 0 and not state.pending_trade:
                                        state.pending_trade = True
                                        direction = "BUY" if signal == 1 else "SELL"
                                        contract_type = "CALL" if signal == 1 else "PUT"

                                        self.log(f"[{state.name}] >>> SIGNAL: {direction} @ {current_close:.2f} (RSI: {rsi:.2f}) <<<")

                                        # Get proposal
                                        await ws.send(json.dumps({
                                            "proposal": 1,
                                            "amount": STAKE,
                                            "basis": "stake",
                                            "contract_type": contract_type,
                                            "currency": "USD",
                                            "duration": 5,
                                            "duration_unit": "m",
                                            "symbol": symbol
                                        }))

                                        prop = await asyncio.wait_for(ws.recv(), timeout=10)
                                        prop_data = json.loads(prop)

                                        if 'error' in prop_data:
                                            self.log(f"[{state.name}] Proposal error: {prop_data['error']['message']}")
                                            state.pending_trade = False
                                            continue

                                        if 'proposal' in prop_data:
                                            payout = prop_data['proposal'].get('payout', 0)
                                            self.log(f"[{state.name}] Buying contract... Payout: ${payout}")

                                            await ws.send(json.dumps({
                                                "buy": prop_data['proposal']['id'],
                                                "price": STAKE
                                            }))
                                            buy = await asyncio.wait_for(ws.recv(), timeout=10)
                                            buy_data = json.loads(buy)

                                            if 'error' in buy_data:
                                                self.log(f"[{state.name}] Buy error: {buy_data['error']['message']}")
                                                state.pending_trade = False
                                            elif 'buy' in buy_data:
                                                self.trades += 1
                                                self.last_trade_direction = direction
                                                self.last_trade_symbol = state.name
                                                contract_id = buy_data['buy']['contract_id']
                                                buy_price = buy_data['buy']['buy_price']
                                                self.log(f"[{state.name}] TRADE #{self.trades}: {direction} | Contract: {contract_id} | Cost: ${buy_price}")
                                                state.pending_trade = False
                                                self.write_status()

                                elif state.last_candle_epoch == 0:
                                    state.last_candle_epoch = current_epoch
                                else:
                                    # Tick update - update forming candle
                                    if state.candles:
                                        state.candles[-1] = {
                                            'epoch': state.candles[-1]['epoch'],
                                            'close': current_close,
                                            'open': state.candles[-1].get('open', current_close),
                                            'high': max(state.candles[-1].get('high', current_close), current_close),
                                            'low': min(state.candles[-1].get('low', current_close), current_close)
                                        }

                                    state.current_price = current_close

                                    # Update dashboard every 10 seconds
                                    if int(datetime.now().timestamp()) % 10 == 0:
                                        closes = [c['close'] for c in state.candles[:-1]] if len(state.candles) > 1 else []
                                        if len(closes) >= state.rsi_period + 2:
                                            _, rsi = get_signal(closes, state.rsi_period, state.rsi_oversold, state.rsi_overbought)
                                            if rsi:
                                                state.current_rsi = rsi
                                        self.write_status()

                                        # Print status line for first symbol only (to reduce clutter)
                                        if symbol == 'R_100':
                                            wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                            status_parts = []
                                            for s, st in self.symbol_states.items():
                                                zone = "OS" if st.current_rsi < st.rsi_oversold else ("OB" if st.current_rsi > st.rsi_overbought else "")
                                                zone_str = f"[{zone}]" if zone else ""
                                                status_parts.append(f"{st.name}:{st.current_rsi:.0f}{zone_str}")
                                            print(f"\r[{time_str}] {' | '.join(status_parts)} | T:{self.trades} W:{self.wins} L:{self.losses} ({wr:.0f}%) | P/L: ${self.profit:.2f}  ", end='', flush=True)

                            # Handle balance updates
                            elif 'balance' in data:
                                new_bal = float(data['balance']['balance'])
                                if new_bal != self.balance:
                                    diff = new_bal - self.balance
                                    self.profit += diff
                                    self.balance = new_bal

                                    # Record trade for dashboard
                                    trade_record = {
                                        "time": datetime.now().strftime('%H:%M:%S'),
                                        "type": self.last_trade_direction,
                                        "symbol": self.last_trade_symbol,
                                        "price": f"{self.symbol_states.get('R_100', list(self.symbol_states.values())[0]).current_price:.2f}",
                                        "result": "WIN" if diff > 0 else "LOSS",
                                        "pnl": diff
                                    }
                                    self.recent_trades.append(trade_record)
                                    if len(self.recent_trades) > 20:
                                        self.recent_trades.pop(0)

                                    # Reset pending flag for all symbols
                                    for state in self.symbol_states.values():
                                        state.pending_trade = False

                                    if diff > 0:
                                        self.wins += 1
                                        wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                        print()
                                        self.log(f"✓ WIN +${diff:.2f} | Balance: ${new_bal:.2f} | P/L: ${self.profit:.2f} | WR: {wr:.1f}%")
                                    else:
                                        self.losses += 1
                                        self.daily_loss += abs(diff)
                                        wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                        print()
                                        self.log(f"✗ LOSS -${abs(diff):.2f} | Balance: ${new_bal:.2f} | P/L: ${self.profit:.2f} | WR: {wr:.1f}%")

                                    self.write_status()

                        except asyncio.TimeoutError:
                            await ws.send(json.dumps({"ping": 1}))

            except Exception as e:
                import traceback
                self.log(f"ERROR: {type(e).__name__}: {e}")
                self.log(traceback.format_exc())
                self.log("Reconnecting in 10 seconds...")
                await asyncio.sleep(10)


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("""
╔══════════════════════════════════════════════════════════════════════╗
║           MULTI-SYMBOL DEMO TRADING BOT - RSI Strategy               ║
╠══════════════════════════════════════════════════════════════════════╣
║  V100 (R_100): RSI(5, 20/80)  - 95.7% Win Rate                       ║
║  V75  (R_75):  RSI(7, 15/85)  - 95.1% Win Rate                       ║
║  V50  (R_50):  RSI(9, 20/80)  - 95.3% Win Rate                       ║
╠══════════════════════════════════════════════════════════════════════╣
║  Account:   DEMO (Virtual Money)                                     ║
║  Stake:     $5 per trade                                             ║
║  Signals:   BUY on RSI cross above oversold                          ║
║             SELL on RSI cross below overbought                       ║
╚══════════════════════════════════════════════════════════════════════╝
    """)

    bot = MultiSymbolBot()
    asyncio.run(bot.run())
