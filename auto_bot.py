#!/usr/bin/env python3
"""
===============================================================================
MULTI-SYMBOL AUTO TRADING BOT - DEMO MODE (v4 - UPGRADED)
===============================================================================

FEATURES:
- Per-symbol win/loss tracking and statistics
- Martingale recovery (2x after loss, max 4x, resets on win)
- Optimized pairs from backtest results

ACTIVE PAIRS:
- V100:       Original RSI (51.9% WR, +$40 backtest)
- V75:        Crossover RSI (51.8% WR, +$15 backtest)
- V75:        Improved RSI (75% WR, +$9 backtest) - ADDED
- V10:        Improved RSI (100% WR, +$9 backtest) - ADDED
- Step Index: Improved RSI (60% WR, +$4 backtest)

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

DEMO_ACCOUNT = "VRW123130"
USE_DEMO = True  # DEMO MODE - $19,000 account
TIMEFRAME = 300  # 5 minutes

# Risk Management
BASE_STAKE = 5.0  # Base stake amount
MAX_DAILY_TRADES = 50
MAX_DAILY_LOSS = 100  # Increased for Martingale

# Martingale Settings
MARTINGALE_ENABLED = True
MARTINGALE_MULTIPLIER = 2.0  # Double after loss
MARTINGALE_MAX_LEVEL = 3     # Max 3 levels: $5 -> $10 -> $20 -> $40 max
MARTINGALE_RESET_ON_WIN = True

# Symbol configurations - OPTIMIZED from backtest results
# strategy: 'original' = RSI zone, 'crossover' = RSI crossover, 'improved' = crossover + EMA
SYMBOLS = {
    'R_100': {
        'name': 'V100',
        'strategy': 'original',  # Best: 51.9% WR, +$40.25
        'rsi_period': 5,
        'rsi_oversold': 20,
        'rsi_overbought': 80,
    },
    'R_75': {
        'name': 'V75',
        'strategy': 'improved',  # Changed: 75% WR, +$9.25, PF 2.85
        'rsi_period': 5,
        'rsi_oversold': 20,
        'rsi_overbought': 80,
    },
    'R_10': {
        'name': 'V10',
        'strategy': 'improved',  # Added: 100% WR, +$9.50
        'rsi_period': 5,
        'rsi_oversold': 20,
        'rsi_overbought': 80,
    },
    'stpRNG': {
        'name': 'Step Index',
        'strategy': 'improved',  # Best: 60% WR, +$4.25
        'rsi_period': 5,
        'rsi_oversold': 20,
        'rsi_overbought': 80,
    },
}

# =============================================================================
# INDICATORS
# =============================================================================

def calculate_rsi(closes, period):
    """Calculate RSI using Wilder's smoothing"""
    if len(closes) < period + 2:
        return None, None

    prices = pd.Series(closes)
    delta = prices.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta.where(delta < 0, 0.0))

    avg_gain = gain.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, 1e-10)
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.clip(0, 100)

    if len(rsi) < 2 or pd.isna(rsi.iloc[-1]) or pd.isna(rsi.iloc[-2]):
        return None, None

    return rsi.iloc[-1], rsi.iloc[-2]


def calculate_ema(closes, period):
    """Calculate EMA for trend filter"""
    if len(closes) < period:
        return None
    prices = pd.Series(closes)
    ema = prices.ewm(span=period, adjust=False).mean()
    return ema.iloc[-1]


def get_signal(closes, config):
    """
    Get trading signal based on symbol's strategy type:
    - 'original': Buy when RSI < oversold, Sell when RSI > overbought
    - 'crossover': Buy when RSI crosses UP through oversold, Sell crosses DOWN
    - 'improved': Crossover + EMA20 trend filter
    """
    strategy = config.get('strategy', 'original')
    rsi_period = config['rsi_period']
    rsi_oversold = config['rsi_oversold']
    rsi_overbought = config['rsi_overbought']

    rsi_now, rsi_prev = calculate_rsi(closes, rsi_period)
    if rsi_now is None or rsi_prev is None:
        return 0, None

    # ORIGINAL STRATEGY: Simple RSI zone
    if strategy == 'original':
        if rsi_now < rsi_oversold:
            return 1, rsi_now  # BUY
        if rsi_now > rsi_overbought:
            return -1, rsi_now  # SELL
        return 0, rsi_now

    # CROSSOVER STRATEGY: RSI crosses through levels
    if strategy == 'crossover':
        # BUY: RSI crosses UP through oversold
        if rsi_prev < rsi_oversold and rsi_now >= rsi_oversold:
            return 1, rsi_now
        # SELL: RSI crosses DOWN through overbought
        if rsi_prev > rsi_overbought and rsi_now <= rsi_overbought:
            return -1, rsi_now
        return 0, rsi_now

    # IMPROVED STRATEGY: Crossover + EMA trend filter
    if strategy == 'improved':
        ema_20 = calculate_ema(closes, 20)
        if ema_20 is None:
            return 0, rsi_now

        current_price = closes[-1]
        is_uptrend = current_price > ema_20
        is_downtrend = current_price < ema_20

        # BUY: RSI was oversold, now rising, price above EMA
        if rsi_prev < rsi_oversold and rsi_now > rsi_prev:
            if is_uptrend:
                return 1, rsi_now

        # SELL: RSI was overbought, now falling, price below EMA
        if rsi_prev > rsi_overbought and rsi_now < rsi_prev:
            if is_downtrend:
                return -1, rsi_now

        return 0, rsi_now

    return 0, rsi_now


# =============================================================================
# SYMBOL STATE CLASS
# =============================================================================

class SymbolState:
    def __init__(self, symbol, config):
        self.symbol = symbol
        self.name = config['name']
        self.config = config
        self.rsi_period = config['rsi_period']
        self.rsi_oversold = config['rsi_oversold']
        self.rsi_overbought = config['rsi_overbought']
        self.strategy = config.get('strategy', 'original')
        self.candles = []
        self.last_candle_epoch = 0
        self.current_rsi = 50
        self.current_price = 0
        self.pending_trade = False
        self.last_trade_time = 0
        self.last_signal_direction = 0

        # Per-symbol statistics
        self.wins = 0
        self.losses = 0
        self.profit = 0
        self.trades = 0

        # Martingale state
        self.martingale_level = 0  # 0 = base stake, 1 = 2x, 2 = 4x, etc.
        self.current_stake = BASE_STAKE

    def get_stake(self):
        """Get current stake based on Martingale level"""
        if not MARTINGALE_ENABLED:
            return BASE_STAKE
        return BASE_STAKE * (MARTINGALE_MULTIPLIER ** self.martingale_level)

    def on_win(self, pnl):
        """Handle win - reset Martingale"""
        self.wins += 1
        self.trades += 1
        self.profit += pnl
        if MARTINGALE_RESET_ON_WIN:
            self.martingale_level = 0
        self.current_stake = self.get_stake()

    def on_loss(self, pnl):
        """Handle loss - increase Martingale level"""
        self.losses += 1
        self.trades += 1
        self.profit += pnl
        if MARTINGALE_ENABLED and self.martingale_level < MARTINGALE_MAX_LEVEL:
            self.martingale_level += 1
        self.current_stake = self.get_stake()

    def get_win_rate(self):
        """Get win rate percentage"""
        if self.trades == 0:
            return 0
        return (self.wins / self.trades) * 100


# =============================================================================
# BOT CLASS
# =============================================================================

class MultiSymbolBot:
    def __init__(self):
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
        self.last_trade_symbol_key = "R_100"  # Track symbol key for per-symbol stats
        self.last_trade_stake = BASE_STAKE

    def log(self, msg):
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f"[{ts}] {msg}", flush=True)
        self.log_messages.append(f"[{ts}] {msg}")
        if len(self.log_messages) > 50:
            self.log_messages.pop(0)

    def write_status(self):
        """Write status JSON for dashboard"""
        try:
            first_symbol = list(self.symbol_states.values())[0]
            secs_to_close = TIMEFRAME - (int(datetime.now().timestamp()) - first_symbol.last_candle_epoch) % TIMEFRAME if first_symbol.last_candle_epoch > 0 else 300

            symbols_data = {}
            for symbol, state in self.symbol_states.items():
                symbols_data[state.name] = {
                    "symbol": symbol,
                    "rsi": state.current_rsi,
                    "price": state.current_price,
                    "strategy": state.strategy,
                    "rsi_period": state.rsi_period,
                    "rsi_oversold": state.rsi_oversold,
                    "rsi_overbought": state.rsi_overbought,
                    # Per-symbol stats
                    "wins": state.wins,
                    "losses": state.losses,
                    "trades": state.trades,
                    "profit": state.profit,
                    "win_rate": state.get_win_rate(),
                    # Martingale state
                    "martingale_level": state.martingale_level,
                    "current_stake": state.get_stake()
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
                "rsi": first_symbol.current_rsi,
                "price": first_symbol.current_price,
                # Martingale settings
                "martingale_enabled": MARTINGALE_ENABLED,
                "base_stake": BASE_STAKE,
                "max_martingale_level": MARTINGALE_MAX_LEVEL
            }
            with open("dashboard/status.json", "w") as f:
                json.dump(status, f)
        except:
            pass

    async def run(self):
        mode = "DEMO" if USE_DEMO else "REAL"
        self.log("=" * 70)
        self.log(f"MULTI-SYMBOL TRADING BOT v4 - {mode} MODE")
        if not USE_DEMO:
            self.log(">>> WARNING: REAL MONEY TRADING ENABLED <<<")
        self.log("=" * 70)
        for symbol, config in SYMBOLS.items():
            strat = config.get('strategy', 'original').upper()
            self.log(f"  {config['name']} ({symbol}): RSI({config['rsi_period']}, {config['rsi_oversold']}/{config['rsi_overbought']}) - {strat}")
        self.log(f"Base Stake: ${BASE_STAKE} | Martingale: {'ON' if MARTINGALE_ENABLED else 'OFF'} (max {MARTINGALE_MAX_LEVEL}x)")
        self.log(f"Max Daily Trades: {MAX_DAILY_TRADES} | Max Daily Loss: ${MAX_DAILY_LOSS}")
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

                    self.balance = float(auth_data['authorize']['balance'])
                    self.start_balance = self.balance
                    is_demo = auth_data['authorize'].get('is_virtual', 0)
                    acc_type = "DEMO" if is_demo else "REAL"

                    self.log(f"Account: {current_account} ({acc_type})")
                    self.log(f"Balance: ${self.balance}")

                    await ws.send(json.dumps({"balance": 1, "subscribe": 1}))

                    # Load candles for each symbol
                    for symbol in SYMBOLS.keys():
                        state = self.symbol_states[symbol]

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

                            closes = [c['close'] for c in state.candles]
                            _, rsi = get_signal(closes, state.config)
                            if rsi:
                                state.current_rsi = rsi
                            self.log(f"[{state.name}] Loaded {len(state.candles)} candles | RSI: {state.current_rsi:.2f} | Strategy: {state.strategy.upper()}")

                        await ws.send(json.dumps({
                            "ticks_history": symbol,
                            "subscribe": 1,
                            "end": "latest",
                            "granularity": TIMEFRAME,
                            "style": "candles"
                        }))

                    self.log("-" * 70)
                    self.log("Bot is LIVE - Watching for signals on CANDLE CLOSE...")
                    self.log("-" * 70)
                    self.write_status()

                    while True:
                        try:
                            resp = await asyncio.wait_for(ws.recv(), timeout=60)
                            data = json.loads(resp)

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

                                epoch_diff = current_epoch - state.last_candle_epoch
                                is_new_5min_candle = epoch_diff >= TIMEFRAME - 10

                                if is_new_5min_candle and state.last_candle_epoch > 0:
                                    state.last_candle_epoch = current_epoch

                                    state.candles.append({
                                        'epoch': current_epoch,
                                        'close': current_close,
                                        'open': float(ohlc['open']),
                                        'high': float(ohlc['high']),
                                        'low': float(ohlc['low'])
                                    })
                                    if len(state.candles) > 100:
                                        state.candles.pop(0)

                                    closes = [c['close'] for c in state.candles]
                                    if len(closes) < state.rsi_period + 5:
                                        continue

                                    signal, rsi = get_signal(closes, state.config)

                                    if rsi:
                                        state.current_rsi = rsi
                                    state.current_price = current_close
                                    self.write_status()

                                    print()
                                    rsi_zone = "OVERSOLD" if rsi and rsi < state.rsi_oversold else ("OVERBOUGHT" if rsi and rsi > state.rsi_overbought else "")
                                    zone_str = f" [{rsi_zone}]" if rsi_zone else ""
                                    self.log(f"[{state.name}] CANDLE CLOSE @ {current_close:.2f} | RSI: {rsi:.2f}{zone_str}")

                                    if self.trades >= MAX_DAILY_TRADES:
                                        continue
                                    if self.daily_loss >= MAX_DAILY_LOSS:
                                        continue

                                    # Cooldown: 2 candles between trades per symbol
                                    cooldown_ok = (current_epoch - state.last_trade_time) >= (TIMEFRAME * 2)

                                    if signal != 0 and not state.pending_trade and cooldown_ok:
                                        state.pending_trade = True
                                        direction = "BUY" if signal == 1 else "SELL"
                                        contract_type = "CALL" if signal == 1 else "PUT"

                                        # Get Martingale stake for this symbol
                                        trade_stake = state.get_stake()
                                        martingale_info = f" [M{state.martingale_level}x${trade_stake:.0f}]" if state.martingale_level > 0 else ""

                                        self.log(f"[{state.name}] >>> SIGNAL: {direction} @ {current_close:.2f} (RSI: {rsi:.2f}, {state.strategy}){martingale_info} <<<")
                                        self.log(f"[{state.name}] Sending proposal... Stake: ${trade_stake:.2f}")

                                        await ws.send(json.dumps({
                                            "proposal": 1,
                                            "amount": trade_stake,
                                            "basis": "stake",
                                            "contract_type": contract_type,
                                            "currency": "USD",
                                            "duration": 5,
                                            "duration_unit": "m",
                                            "symbol": symbol
                                        }))

                                        prop_data = None
                                        for _ in range(10):
                                            msg = await asyncio.wait_for(ws.recv(), timeout=10)
                                            msg_data = json.loads(msg)
                                            if 'proposal' in msg_data or 'error' in msg_data:
                                                prop_data = msg_data
                                                break

                                        if prop_data is None:
                                            self.log(f"[{state.name}] No proposal response")
                                            state.pending_trade = False
                                            continue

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

                                            buy_data = None
                                            for _ in range(10):
                                                msg = await asyncio.wait_for(ws.recv(), timeout=10)
                                                msg_data = json.loads(msg)
                                                if 'buy' in msg_data or 'error' in msg_data:
                                                    buy_data = msg_data
                                                    break

                                            if buy_data is None:
                                                self.log(f"[{state.name}] No buy response")
                                                state.pending_trade = False
                                                continue

                                            if 'error' in buy_data:
                                                self.log(f"[{state.name}] Buy error: {buy_data['error']['message']}")
                                                state.pending_trade = False
                                            elif 'buy' in buy_data:
                                                self.trades += 1
                                                self.last_trade_direction = direction
                                                self.last_trade_symbol = state.name
                                                self.last_trade_symbol_key = symbol
                                                self.last_trade_stake = trade_stake
                                                state.last_trade_time = current_epoch
                                                state.last_signal_direction = signal
                                                contract_id = buy_data['buy']['contract_id']
                                                buy_price = buy_data['buy']['buy_price']
                                                self.log(f"[{state.name}] TRADE #{self.trades}: {direction} | Contract: {contract_id} | Cost: ${buy_price}")
                                                state.pending_trade = False
                                                self.write_status()

                                elif state.last_candle_epoch == 0:
                                    state.last_candle_epoch = current_epoch
                                else:
                                    if state.candles:
                                        state.candles[-1] = {
                                            'epoch': state.candles[-1]['epoch'],
                                            'close': current_close,
                                            'open': state.candles[-1].get('open', current_close),
                                            'high': max(state.candles[-1].get('high', current_close), current_close),
                                            'low': min(state.candles[-1].get('low', current_close), current_close)
                                        }

                                    state.current_price = current_close

                                    if int(datetime.now().timestamp()) % 10 == 0:
                                        closes = [c['close'] for c in state.candles[:-1]] if len(state.candles) > 1 else []
                                        if len(closes) >= state.rsi_period + 2:
                                            _, rsi = get_signal(closes, state.config)
                                            if rsi:
                                                state.current_rsi = rsi
                                        self.write_status()

                                        if symbol == 'R_100':
                                            wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                            status_parts = []
                                            for s, st in self.symbol_states.items():
                                                zone = "OS" if st.current_rsi < st.rsi_oversold else ("OB" if st.current_rsi > st.rsi_overbought else "")
                                                zone_str = f"[{zone}]" if zone else ""
                                                status_parts.append(f"{st.name}:{st.current_rsi:.0f}{zone_str}")
                                            print(f"\r[{time_str}] {' | '.join(status_parts)} | T:{self.trades} W:{self.wins} L:{self.losses} ({wr:.0f}%) | P/L: ${self.profit:.2f}  ", end='', flush=True)

                            elif 'balance' in data:
                                new_bal = float(data['balance']['balance'])
                                if new_bal != self.balance:
                                    diff = new_bal - self.balance
                                    self.profit += diff
                                    self.balance = new_bal

                                    # Get the symbol that made this trade
                                    trade_symbol_state = self.symbol_states.get(self.last_trade_symbol_key)

                                    trade_record = {
                                        "time": datetime.now().strftime('%H:%M:%S'),
                                        "type": self.last_trade_direction,
                                        "symbol": self.last_trade_symbol,
                                        "price": f"{self.symbol_states.get('R_100', list(self.symbol_states.values())[0]).current_price:.2f}",
                                        "result": "WIN" if diff > 0 else "LOSS",
                                        "pnl": diff,
                                        "stake": self.last_trade_stake
                                    }
                                    self.recent_trades.append(trade_record)
                                    if len(self.recent_trades) > 20:
                                        self.recent_trades.pop(0)

                                    for state in self.symbol_states.values():
                                        state.pending_trade = False

                                    if diff > 0:
                                        self.wins += 1
                                        # Update per-symbol stats
                                        if trade_symbol_state:
                                            trade_symbol_state.on_win(diff)
                                            sym_wr = trade_symbol_state.get_win_rate()
                                            sym_info = f" | {self.last_trade_symbol}: {trade_symbol_state.wins}W/{trade_symbol_state.losses}L ({sym_wr:.0f}%)"
                                        else:
                                            sym_info = ""
                                        wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                        print()
                                        self.log(f"WIN +${diff:.2f} | Balance: ${new_bal:.2f} | P/L: ${self.profit:.2f} | WR: {wr:.1f}%{sym_info}")
                                    else:
                                        self.losses += 1
                                        self.daily_loss += abs(diff)
                                        # Update per-symbol stats and Martingale
                                        if trade_symbol_state:
                                            trade_symbol_state.on_loss(diff)
                                            next_stake = trade_symbol_state.get_stake()
                                            sym_wr = trade_symbol_state.get_win_rate()
                                            sym_info = f" | {self.last_trade_symbol}: {trade_symbol_state.wins}W/{trade_symbol_state.losses}L ({sym_wr:.0f}%)"
                                            if MARTINGALE_ENABLED and trade_symbol_state.martingale_level > 0:
                                                sym_info += f" | Next: ${next_stake:.0f}"
                                        else:
                                            sym_info = ""
                                        wr = (self.wins / self.trades * 100) if self.trades > 0 else 0
                                        print()
                                        self.log(f"LOSS -${abs(diff):.2f} | Balance: ${new_bal:.2f} | P/L: ${self.profit:.2f} | WR: {wr:.1f}%{sym_info}")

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
    mode = "DEMO" if USE_DEMO else "REAL"
    warning = ""
    if not USE_DEMO:
        warning = """
║  ⚠️  WARNING: REAL MONEY MODE - LOSSES ARE REAL!                      ║
║  ⚠️  Max loss per streak: $75 ($5+$10+$20+$40)                        ║
╠══════════════════════════════════════════════════════════════════════╣"""

    print(f"""
╔══════════════════════════════════════════════════════════════════════╗
║     MULTI-SYMBOL TRADING BOT v4 - {mode} MODE                         ║
╠══════════════════════════════════════════════════════════════════════╣{warning}
║  V100        RSI(5, 20/80)  ORIGINAL   │ 51.9% WR, +$40 backtest     ║
║  V75         RSI(5, 20/80)  IMPROVED   │ 75.0% WR, +$9 backtest      ║
║  V10         RSI(5, 20/80)  IMPROVED   │ 100% WR, +$9 backtest       ║
║  Step Index  RSI(5, 20/80)  IMPROVED   │ 60.0% WR, +$4 backtest      ║
╠══════════════════════════════════════════════════════════════════════╣
║  Martingale: ${BASE_STAKE:.0f} -> ${BASE_STAKE*2:.0f} -> ${BASE_STAKE*4:.0f} -> ${BASE_STAKE*8:.0f} (max {MARTINGALE_MAX_LEVEL} levels, resets on win)   ║
╠══════════════════════════════════════════════════════════════════════╣
║  Account: {mode}  │  Base Stake: ${BASE_STAKE} per trade                          ║
╚══════════════════════════════════════════════════════════════════════╝
    """)

    bot = MultiSymbolBot()
    asyncio.run(bot.run())
