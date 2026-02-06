#!/usr/bin/env python3
"""
===============================================================================
BACKTEST ALL PAIRS - Compare Original vs Improved RSI Strategy
===============================================================================
"""

import asyncio
import json
import pandas as pd
import numpy as np
from datetime import datetime
from websockets import connect
from tabulate import tabulate
import warnings
warnings.filterwarnings('ignore')

# Configuration
INITIAL_CAPITAL = 1000
STAKE = 5.0
PAYOUT_RATE = 0.95
TIMEFRAME = 300

# All pairs to test with optimized RSI settings based on debug
SYMBOLS = {
    'R_100': {'name': 'V100', 'rsi_period': 5, 'rsi_oversold': 20, 'rsi_overbought': 80},
    'R_75': {'name': 'V75', 'rsi_period': 5, 'rsi_oversold': 20, 'rsi_overbought': 80},
    'R_50': {'name': 'V50', 'rsi_period': 5, 'rsi_oversold': 20, 'rsi_overbought': 80},
    'R_25': {'name': 'V25', 'rsi_period': 5, 'rsi_oversold': 20, 'rsi_overbought': 80},
    'R_10': {'name': 'V10', 'rsi_period': 5, 'rsi_oversold': 20, 'rsi_overbought': 80},
    '1HZ75V': {'name': 'V75 1s', 'rsi_period': 5, 'rsi_oversold': 20, 'rsi_overbought': 80},
    'stpRNG': {'name': 'Step Index', 'rsi_period': 5, 'rsi_oversold': 20, 'rsi_overbought': 80},
}


def calculate_rsi(df, period):
    """Calculate RSI using Wilder's smoothing"""
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta.where(delta < 0, 0.0))
    avg_gain = gain.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, 1e-10)
    rsi = 100 - (100 / (1 + rs))
    return rsi.clip(0, 100)


def calculate_ema(df, period):
    """Calculate EMA"""
    return df['Close'].ewm(span=period, adjust=False).mean()


def strategy_original(df, rsi_period, rsi_oversold, rsi_overbought):
    """
    ORIGINAL STRATEGY: Simple RSI zone
    - BUY when RSI < oversold
    - SELL when RSI > overbought
    """
    df = df.copy()
    df['RSI'] = calculate_rsi(df, rsi_period)
    df['Signal'] = 0
    df.loc[df['RSI'] < rsi_oversold, 'Signal'] = 1   # BUY
    df.loc[df['RSI'] > rsi_overbought, 'Signal'] = -1  # SELL
    return df


def strategy_crossover(df, rsi_period, rsi_oversold, rsi_overbought):
    """
    RSI CROSSOVER STRATEGY:
    - BUY when RSI crosses UP through oversold level
    - SELL when RSI crosses DOWN through overbought level
    """
    df = df.copy()
    df['RSI'] = calculate_rsi(df, rsi_period)
    df['RSI_prev'] = df['RSI'].shift(1)
    df['Signal'] = 0

    # BUY: RSI crosses up through oversold
    buy_cond = (df['RSI_prev'] < rsi_oversold) & (df['RSI'] >= rsi_oversold)
    df.loc[buy_cond, 'Signal'] = 1

    # SELL: RSI crosses down through overbought
    sell_cond = (df['RSI_prev'] > rsi_overbought) & (df['RSI'] <= rsi_overbought)
    df.loc[sell_cond, 'Signal'] = -1

    return df


def strategy_improved(df, rsi_period, rsi_oversold, rsi_overbought):
    """
    IMPROVED STRATEGY: RSI crossover + EMA confirmation
    """
    df = df.copy()
    df['RSI'] = calculate_rsi(df, rsi_period)
    df['RSI_prev'] = df['RSI'].shift(1)
    df['EMA20'] = calculate_ema(df, 20)
    df['Signal'] = 0

    # BUY: RSI was oversold, now rising, price above EMA
    buy_cond = (
        (df['RSI_prev'] < rsi_oversold) &
        (df['RSI'] > df['RSI_prev']) &
        (df['Close'] > df['EMA20'])
    )
    df.loc[buy_cond, 'Signal'] = 1

    # SELL: RSI was overbought, now falling, price below EMA
    sell_cond = (
        (df['RSI_prev'] > rsi_overbought) &
        (df['RSI'] < df['RSI_prev']) &
        (df['Close'] < df['EMA20'])
    )
    df.loc[sell_cond, 'Signal'] = -1

    return df


def backtest(df):
    """Backtest binary options"""
    capital = INITIAL_CAPITAL
    wins = 0
    losses = 0

    signals = df[df['Signal'] != 0]

    for idx in signals.index:
        pos = df.index.get_loc(idx)
        if pos >= len(df) - 1:
            continue

        signal = df.loc[idx, 'Signal']
        entry = df.loc[idx, 'Close']
        exit_idx = df.index[pos + 1]
        exit_price = df.loc[exit_idx, 'Close']

        if signal == 1:  # BUY
            won = exit_price > entry
        else:  # SELL
            won = exit_price < entry

        if won:
            capital += STAKE * PAYOUT_RATE
            wins += 1
        else:
            capital -= STAKE
            losses += 1

    return capital, wins, losses


async def fetch_candles(symbol, count=5000):
    """Fetch historical candles"""
    ws_url = "wss://ws.binaryws.com/websockets/v3?app_id=1089"
    try:
        async with connect(ws_url) as ws:
            await ws.send(json.dumps({
                "ticks_history": symbol,
                "adjust_start_time": 1,
                "count": count,
                "end": "latest",
                "granularity": TIMEFRAME,
                "style": "candles"
            }))
            response = await asyncio.wait_for(ws.recv(), timeout=30)
            data = json.loads(response)

            if 'error' in data or 'candles' not in data:
                return None

            candles = data['candles']
            df = pd.DataFrame(candles)
            df['time'] = pd.to_datetime(df['epoch'], unit='s')
            df = df.rename(columns={'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close'})
            df = df[['time', 'Open', 'High', 'Low', 'Close']].set_index('time')
            return df.astype(float)
    except Exception as e:
        print(f"  Error: {e}")
        return None


async def main():
    print("=" * 90)
    print("BACKTEST ALL PAIRS - Strategy Comparison")
    print("=" * 90)
    print(f"\nConfig: ${INITIAL_CAPITAL} capital, ${STAKE} stake, {PAYOUT_RATE*100}% payout, 5-min TF")
    print("\nStrategies:")
    print("  1. ORIGINAL:  Buy when RSI < 20, Sell when RSI > 80")
    print("  2. CROSSOVER: Buy when RSI crosses UP through 20, Sell crosses DOWN through 80")
    print("  3. IMPROVED:  Crossover + EMA20 trend filter")

    results = []

    for symbol_code, config in SYMBOLS.items():
        name = config['name']
        print(f"\n{'─' * 90}")
        print(f"{name} ({symbol_code}) - RSI({config['rsi_period']}, {config['rsi_oversold']}/{config['rsi_overbought']})")
        print("─" * 90)

        df = await fetch_candles(symbol_code, count=5000)
        if df is None or len(df) < 100:
            print(f"  Insufficient data, skipping...")
            continue

        print(f"  Data: {len(df)} candles | {df.index[0].date()} to {df.index[-1].date()}")

        # Test all 3 strategies
        strategies = [
            ('Original', strategy_original),
            ('Crossover', strategy_crossover),
            ('Improved', strategy_improved),
        ]

        for strat_name, strat_func in strategies:
            df_strat = strat_func(df.copy(), config['rsi_period'], config['rsi_oversold'], config['rsi_overbought'])
            capital, wins, losses = backtest(df_strat)
            total = wins + losses

            if total == 0:
                print(f"  {strat_name:10}: No trades")
                continue

            wr = wins / total * 100
            pnl = capital - INITIAL_CAPITAL
            pf = (wins * STAKE * PAYOUT_RATE) / (losses * STAKE) if losses > 0 else float('inf')

            status = "PROFIT" if pnl > 0 else "LOSS"
            print(f"  {strat_name:10}: {total:3} trades | {wins:3}W/{losses:3}L | WR: {wr:5.1f}% | P/L: ${pnl:+8.2f} | PF: {pf:.2f} | {status}")

            results.append({
                'pair': name,
                'strategy': strat_name,
                'trades': total,
                'wins': wins,
                'losses': losses,
                'wr': wr,
                'pnl': pnl,
                'pf': pf
            })

    # Summary
    print("\n" + "=" * 90)
    print("SUMMARY - PROFITABLE COMBINATIONS (sorted by P/L)")
    print("=" * 90)

    profitable = [r for r in results if r['pnl'] > 0]
    if profitable:
        profitable = sorted(profitable, key=lambda x: x['pnl'], reverse=True)

        table = [[
            r['pair'],
            r['strategy'],
            r['trades'],
            f"{r['wins']}W/{r['losses']}L",
            f"{r['wr']:.1f}%",
            f"${r['pnl']:+.2f}",
            f"{r['pf']:.2f}"
        ] for r in profitable]

        print(tabulate(table,
                      headers=['Pair', 'Strategy', 'Trades', 'W/L', 'Win%', 'P/L', 'PF'],
                      tablefmt='grid'))

        # Top 5
        print("\n" + "=" * 90)
        print("TOP 5 BEST PERFORMERS - USE THESE!")
        print("=" * 90)
        for i, r in enumerate(profitable[:5], 1):
            print(f"  {i}. {r['pair']:12} + {r['strategy']:10}: {r['wr']:.1f}% WR, ${r['pnl']:+.2f}, PF {r['pf']:.2f}")
    else:
        print("\n  No profitable combinations found!")

    # Unprofitable
    unprofitable = [r for r in results if r['pnl'] <= 0 and r['trades'] > 0]
    if unprofitable:
        print("\n" + "=" * 90)
        print("AVOID THESE (Unprofitable)")
        print("=" * 90)
        for r in sorted(unprofitable, key=lambda x: x['pnl']):
            print(f"  - {r['pair']:12} + {r['strategy']:10}: {r['wr']:.1f}% WR, ${r['pnl']:.2f}")

    # Overall stats
    if results:
        print("\n" + "=" * 90)
        print("OVERALL STATISTICS")
        print("=" * 90)
        total_trades = sum(r['trades'] for r in results)
        total_wins = sum(r['wins'] for r in results)
        total_losses = sum(r['losses'] for r in results)
        total_pnl = sum(r['pnl'] for r in results)
        overall_wr = (total_wins / total_trades * 100) if total_trades > 0 else 0

        print(f"  Total Trades:  {total_trades}")
        print(f"  Total Wins:    {total_wins}")
        print(f"  Total Losses:  {total_losses}")
        print(f"  Overall WR:    {overall_wr:.1f}%")
        print(f"  Total P/L:     ${total_pnl:+.2f}")

    print("\n" + "=" * 90)
    print("Backtest complete!")
    print("=" * 90)


if __name__ == "__main__":
    asyncio.run(main())
