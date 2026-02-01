#!/usr/bin/env python3
"""
===============================================================================
BEST STRATEGY: STOCHASTIC RSI ON VOLATILITY 100 INDEX
===============================================================================

BACKTEST RESULTS:
  - Return:        +12.63%
  - Win Rate:      53.85%
  - Profit Factor: 3.43
  - Total Trades:  26

===============================================================================
"""

import asyncio
import json
import pandas as pd
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL

# =============================================================================
# STRATEGY SETTINGS
# =============================================================================

SYMBOL = 'R_100'                   # Volatility 100 Index
SYMBOL_NAME = 'V100'
TIMEFRAME = 300                    # 5 minutes

# Stochastic RSI Settings (Optimized)
RSI_PERIOD = 5                     # Fast RSI
STOCH_PERIOD = 5                   # Fast Stochastic
OVERSOLD = 20                      # Buy below this
OVERBOUGHT = 80                    # Sell above this

# Risk Management (Optimized)
STOP_LOSS = 0.02                   # 2% stop loss
TAKE_PROFIT = 0.06                 # 6% take profit (1:3 RR)
RISK_PER_TRADE = 0.02              # 2% risk per trade

INITIAL_CAPITAL = 1000

# =============================================================================
# INDICATOR CALCULATION
# =============================================================================

def calculate_stoch_rsi(prices, rsi_period=5, stoch_period=5):
    """
    Stochastic RSI Calculation:
    1. Calculate RSI
    2. Apply Stochastic formula to RSI
    """
    delta = prices.diff()
    gain = delta.where(delta > 0, 0).ewm(span=rsi_period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(span=rsi_period, adjust=False).mean()
    rsi = 100 - (100 / (1 + gain / (loss + 0.0001)))

    rsi_low = rsi.rolling(stoch_period).min()
    rsi_high = rsi.rolling(stoch_period).max()
    stoch_rsi = (rsi - rsi_low) / (rsi_high - rsi_low + 0.0001) * 100

    return stoch_rsi


def generate_signals(df):
    """Generate buy/sell signals"""
    df = df.copy()
    df['StochRSI'] = calculate_stoch_rsi(df['Close'], RSI_PERIOD, STOCH_PERIOD)

    df['Signal'] = 0
    # BUY: StochRSI crosses above oversold (20)
    df.loc[(df['StochRSI'] > OVERSOLD) & (df['StochRSI'].shift(1) <= OVERSOLD), 'Signal'] = 1
    # SELL: StochRSI crosses below overbought (80)
    df.loc[(df['StochRSI'] < OVERBOUGHT) & (df['StochRSI'].shift(1) >= OVERBOUGHT), 'Signal'] = -1

    return df


# =============================================================================
# DATA & BACKTEST
# =============================================================================

async def fetch_data():
    for attempt in range(3):
        try:
            async with connect(DERIV_WS_URL) as ws:
                await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
                auth = await asyncio.wait_for(ws.recv(), timeout=20)
                auth_data = json.loads(auth)
                print(f"  Account: {auth_data['authorize']['loginid']}")

                await ws.send(json.dumps({
                    "ticks_history": SYMBOL,
                    "count": 5000,
                    "end": "latest",
                    "granularity": TIMEFRAME,
                    "style": "candles"
                }))
                resp = await asyncio.wait_for(ws.recv(), timeout=30)
                data = json.loads(resp)

                df = pd.DataFrame(data['candles'])
                df['time'] = pd.to_datetime(df['epoch'], unit='s')
                df = df.rename(columns={'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close'})
                df = df[['time', 'Open', 'High', 'Low', 'Close']].set_index('time').astype(float)
                return df
        except Exception as e:
            print(f"  Attempt {attempt+1} failed: {e}")
            await asyncio.sleep(2)
    return None


def backtest(df):
    capital = INITIAL_CAPITAL
    position = 0
    entry = 0
    trades = []

    for i in range(1, len(df)):
        price = df['Close'].iloc[i]
        high = df['High'].iloc[i]
        low = df['Low'].iloc[i]
        sig = df['Signal'].iloc[i]

        if position == 1:
            sl = entry * (1 - STOP_LOSS)
            tp = entry * (1 + TAKE_PROFIT)
            if low <= sl:
                pnl = -STOP_LOSS * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'type': 'LONG', 'entry': entry, 'exit': sl, 'pnl': pnl, 'result': 'SL'})
                position = 0
            elif high >= tp:
                pnl = TAKE_PROFIT * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'type': 'LONG', 'entry': entry, 'exit': tp, 'pnl': pnl, 'result': 'TP'})
                position = 0

        elif position == -1:
            sl = entry * (1 + STOP_LOSS)
            tp = entry * (1 - TAKE_PROFIT)
            if high >= sl:
                pnl = -STOP_LOSS * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'type': 'SHORT', 'entry': entry, 'exit': sl, 'pnl': pnl, 'result': 'SL'})
                position = 0
            elif low <= tp:
                pnl = TAKE_PROFIT * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'type': 'SHORT', 'entry': entry, 'exit': tp, 'pnl': pnl, 'result': 'TP'})
                position = 0

        if position == 0 and sig != 0:
            position = 1 if sig == 1 else -1
            entry = price

    return capital, trades


# =============================================================================
# MAIN
# =============================================================================

async def main():
    print("=" * 70)
    print("BEST STRATEGY: STOCHASTIC RSI ON V100")
    print("=" * 70)

    print("""
STRATEGY SETTINGS:
==================
  Symbol:          Volatility 100 Index (V100)
  Timeframe:       5 minutes

  Indicator:       Stochastic RSI
  RSI Period:      5
  Stoch Period:    5
  Oversold:        20
  Overbought:      80

  Stop Loss:       2%
  Take Profit:     6%
  Risk:Reward:     1:3
  Risk per Trade:  2%
    """)

    print("=" * 70)
    print("FETCHING DATA...")
    print("=" * 70)

    df = await fetch_data()
    days = (df.index[-1] - df.index[0]).days
    print(f"  {len(df)} candles ({days} days)")
    print(f"  From: {df.index[0]}")
    print(f"  To:   {df.index[-1]}")

    df = generate_signals(df)
    print(f"\n  Buy signals:  {(df['Signal'] == 1).sum()}")
    print(f"  Sell signals: {(df['Signal'] == -1).sum()}")

    print("\n" + "=" * 70)
    print("BACKTEST RESULTS")
    print("=" * 70)

    final, trades = backtest(df)

    if trades:
        trades_df = pd.DataFrame(trades)
        wins = trades_df[trades_df['pnl'] > 0]
        losses = trades_df[trades_df['pnl'] < 0]

        ret = (final - INITIAL_CAPITAL) / INITIAL_CAPITAL * 100
        wr = len(wins) / len(trades) * 100
        pf = abs(wins['pnl'].sum() / losses['pnl'].sum()) if len(losses) > 0 else 0

        print(f"""
  Initial Capital:  ${INITIAL_CAPITAL}
  Final Capital:    ${final:.2f}
  Net Profit:       ${final - INITIAL_CAPITAL:.2f}
  Return:           {ret:.2f}%

  Total Trades:     {len(trades)}
  Winners:          {len(wins)}
  Losers:           {len(losses)}
  Win Rate:         {wr:.2f}%
  Profit Factor:    {pf:.2f}
        """)

        print("=" * 70)
        print("RECENT TRADES")
        print("=" * 70)
        print(f"{'Type':<6} {'Entry':>12} {'Exit':>12} {'Result':<4} {'P/L':>10}")
        print("-" * 50)
        for t in trades[-10:]:
            pnl_str = f"+${t['pnl']:.2f}" if t['pnl'] > 0 else f"-${abs(t['pnl']):.2f}"
            print(f"{t['type']:<6} {t['entry']:>12.2f} {t['exit']:>12.2f} {t['result']:<4} {pnl_str:>10}")

    print("\n" + "=" * 70)
    print("HOW TO TRADE THIS STRATEGY")
    print("=" * 70)
    print("""
SETUP:
  1. Open V100 chart (Volatility 100 Index) on 5-min timeframe
  2. Add Stochastic RSI indicator: Period = 5, K = 5
  3. Add horizontal lines at 20 and 80

BUY TRADE:
  1. Wait for StochRSI to drop BELOW 20 (oversold)
  2. BUY when StochRSI crosses BACK ABOVE 20
  3. Stop Loss:   2% below entry
  4. Take Profit: 6% above entry

SELL TRADE:
  1. Wait for StochRSI to rise ABOVE 80 (overbought)
  2. SELL when StochRSI crosses BACK BELOW 80
  3. Stop Loss:   2% above entry
  4. Take Profit: 6% below entry

KEY POINTS:
  - Only 1 trade at a time
  - Risk 2% per trade
  - Do NOT move stop loss
  - Let trades hit TP or SL
  - V100 has higher volatility = bigger moves
    """)

    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
