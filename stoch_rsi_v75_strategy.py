#!/usr/bin/env python3
"""
STOCHASTIC RSI STRATEGY FOR VOLATILITY 75 INDEX
================================================
Authenticated version with Deriv API
"""

import asyncio
import json
import pandas as pd
import numpy as np
from datetime import datetime
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL

# =============================================================================
# STRATEGY PARAMETERS
# =============================================================================

SYMBOL = 'R_75'                    # Volatility 75 Index
TIMEFRAME = 300                    # 5 minutes (in seconds)

# Stochastic RSI Settings
RSI_PERIOD = 7
STOCH_PERIOD = 7
OVERSOLD_LEVEL = 20
OVERBOUGHT_LEVEL = 80

# Risk Management
INITIAL_CAPITAL = 1000
RISK_PER_TRADE = 0.02              # 2% risk per trade
STOP_LOSS_PCT = 0.01               # 1% stop loss
TAKE_PROFIT_PCT = 0.02             # 2% take profit

# =============================================================================
# INDICATOR CALCULATION
# =============================================================================

def calculate_stochastic_rsi(prices, rsi_period=7, stoch_period=7):
    """Calculate Stochastic RSI"""
    delta = prices.diff()
    gain = delta.where(delta > 0, 0).ewm(span=rsi_period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(span=rsi_period, adjust=False).mean()
    rs = gain / (loss + 0.0001)
    rsi = 100 - (100 / (1 + rs))

    rsi_low = rsi.rolling(window=stoch_period).min()
    rsi_high = rsi.rolling(window=stoch_period).max()
    stoch_rsi = (rsi - rsi_low) / (rsi_high - rsi_low + 0.0001) * 100

    return stoch_rsi, rsi


def generate_signals(df):
    """Generate trading signals based on Stochastic RSI"""
    df = df.copy()
    df['StochRSI'], df['RSI'] = calculate_stochastic_rsi(
        df['Close'], rsi_period=RSI_PERIOD, stoch_period=STOCH_PERIOD
    )

    df['Signal'] = 0
    df.loc[(df['StochRSI'] > OVERSOLD_LEVEL) & (df['StochRSI'].shift(1) <= OVERSOLD_LEVEL), 'Signal'] = 1
    df.loc[(df['StochRSI'] < OVERBOUGHT_LEVEL) & (df['StochRSI'].shift(1) >= OVERBOUGHT_LEVEL), 'Signal'] = -1

    return df


# =============================================================================
# DATA FETCHING (AUTHENTICATED)
# =============================================================================

async def fetch_data_authenticated(symbol='R_75', count=5000):
    """Fetch historical data with authenticated API"""
    async with connect(DERIV_WS_URL) as ws:
        # Authorize first
        auth_request = {"authorize": DERIV_API_TOKEN}
        await ws.send(json.dumps(auth_request))
        auth_response = await asyncio.wait_for(ws.recv(), timeout=10)
        auth_data = json.loads(auth_response)

        if 'error' in auth_data:
            raise Exception(f"Auth failed: {auth_data['error']['message']}")

        print(f"  Authenticated as: {auth_data['authorize']['loginid']}")

        # Fetch candles
        candle_request = {
            "ticks_history": symbol,
            "adjust_start_time": 1,
            "count": count,
            "end": "latest",
            "granularity": TIMEFRAME,
            "style": "candles"
        }
        await ws.send(json.dumps(candle_request))
        response = await asyncio.wait_for(ws.recv(), timeout=30)
        data = json.loads(response)

        if 'error' in data:
            raise Exception(f"Data fetch failed: {data['error']['message']}")

        if 'candles' not in data:
            raise Exception("No candle data received")

        df = pd.DataFrame(data['candles'])
        df['time'] = pd.to_datetime(df['epoch'], unit='s')
        df = df.rename(columns={'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close'})
        df = df[['time', 'Open', 'High', 'Low', 'Close']].set_index('time')
        df = df.astype(float)

        return df


# =============================================================================
# BACKTESTING ENGINE
# =============================================================================

def backtest(df):
    """Run backtest on the strategy"""
    capital = INITIAL_CAPITAL
    position = 0
    entry_price = 0
    trades = []
    equity_curve = []

    for i in range(1, len(df)):
        row = df.iloc[i]
        price = row['Close']
        high = row['High']
        low = row['Low']
        signal = row['Signal']
        time = df.index[i]

        # Check exits
        if position == 1:
            sl_price = entry_price * (1 - STOP_LOSS_PCT)
            tp_price = entry_price * (1 + TAKE_PROFIT_PCT)

            if low <= sl_price:
                pnl = -STOP_LOSS_PCT * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'time': time, 'type': 'LONG', 'entry': entry_price,
                              'exit': sl_price, 'result': 'SL', 'pnl': round(pnl, 2)})
                position = 0
            elif high >= tp_price:
                pnl = TAKE_PROFIT_PCT * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'time': time, 'type': 'LONG', 'entry': entry_price,
                              'exit': tp_price, 'result': 'TP', 'pnl': round(pnl, 2)})
                position = 0

        elif position == -1:
            sl_price = entry_price * (1 + STOP_LOSS_PCT)
            tp_price = entry_price * (1 - TAKE_PROFIT_PCT)

            if high >= sl_price:
                pnl = -STOP_LOSS_PCT * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'time': time, 'type': 'SHORT', 'entry': entry_price,
                              'exit': sl_price, 'result': 'SL', 'pnl': round(pnl, 2)})
                position = 0
            elif low <= tp_price:
                pnl = TAKE_PROFIT_PCT * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'time': time, 'type': 'SHORT', 'entry': entry_price,
                              'exit': tp_price, 'result': 'TP', 'pnl': round(pnl, 2)})
                position = 0

        # Check entries
        if position == 0 and signal != 0:
            if signal == 1:
                position = 1
                entry_price = price
            elif signal == -1:
                position = -1
                entry_price = price

        equity_curve.append(capital)

    return capital, trades, equity_curve


# =============================================================================
# MAIN
# =============================================================================

async def main():
    print("=" * 70)
    print("STOCHASTIC RSI STRATEGY - V75 (AUTHENTICATED)")
    print("=" * 70)

    print(f"""
STRATEGY SETTINGS:
  - Symbol:          Volatility 75 Index
  - Timeframe:       5 minutes
  - StochRSI:        ({RSI_PERIOD}, {STOCH_PERIOD})
  - Oversold:        {OVERSOLD_LEVEL}
  - Overbought:      {OVERBOUGHT_LEVEL}
  - Stop Loss:       {STOP_LOSS_PCT*100}%
  - Take Profit:     {TAKE_PROFIT_PCT*100}%
  - Risk/Trade:      {RISK_PER_TRADE*100}%
    """)

    print("=" * 70)
    print("FETCHING DATA (AUTHENTICATED)...")
    print("=" * 70)

    df = await fetch_data_authenticated('R_75', 5000)
    print(f"  Loaded {len(df)} candles")
    print(f"  From: {df.index[0]}")
    print(f"  To:   {df.index[-1]}")

    print("\n" + "=" * 70)
    print("RUNNING BACKTEST...")
    print("=" * 70)

    df = generate_signals(df)
    final_capital, trades, equity = backtest(df)

    if len(trades) > 0:
        trades_df = pd.DataFrame(trades)
        winners = trades_df[trades_df['pnl'] > 0]
        losers = trades_df[trades_df['pnl'] < 0]

        total_return = ((final_capital - INITIAL_CAPITAL) / INITIAL_CAPITAL) * 100
        win_rate = len(winners) / len(trades) * 100

        pf = abs(winners['pnl'].sum() / losers['pnl'].sum()) if len(losers) > 0 and losers['pnl'].sum() != 0 else 0

        equity_series = pd.Series(equity)
        max_dd = ((equity_series - equity_series.cummax()) / equity_series.cummax() * 100).min()

        print(f"""
RESULTS:
========
  Starting Capital:  ${INITIAL_CAPITAL:.2f}
  Final Capital:     ${final_capital:.2f}
  Net P/L:           ${final_capital - INITIAL_CAPITAL:.2f}
  Return:            {total_return:.2f}%

  Total Trades:      {len(trades)}
  Winners:           {len(winners)}
  Losers:            {len(losers)}
  Win Rate:          {win_rate:.2f}%
  Profit Factor:     {pf:.2f}
  Max Drawdown:      {max_dd:.2f}%
        """)

        print("=" * 70)
        print("LAST 10 TRADES:")
        print("=" * 70)
        print(f"{'Type':<6} {'Entry':>10} {'Exit':>10} {'Result':<4} {'P/L':>10}")
        print("-" * 45)
        for _, t in trades_df.tail(10).iterrows():
            pnl_str = f"+${t['pnl']:.2f}" if t['pnl'] > 0 else f"-${abs(t['pnl']):.2f}"
            print(f"{t['type']:<6} {t['entry']:>10.2f} {t['exit']:>10.2f} {t['result']:<4} {pnl_str:>10}")

    print("\n" + "=" * 70)
    print("TRADING RULES:")
    print("=" * 70)
    print("""
BUY SETUP:
  1. StochRSI drops below 20 (oversold)
  2. Wait for crossover back ABOVE 20
  3. Enter BUY at close
  4. SL: -1% | TP: +2%

SELL SETUP:
  1. StochRSI rises above 80 (overbought)
  2. Wait for crossover back BELOW 80
  3. Enter SELL at close
  4. SL: +1% | TP: -2%
    """)

if __name__ == "__main__":
    asyncio.run(main())
