#!/usr/bin/env python3
"""
Step Index RSI Backtest - 1 Year Data
Tests RSI strategies for Step Index 100 and Step Index 300
"""

import asyncio
import json
import pandas as pd
import numpy as np
from websockets import connect
from datetime import datetime, timedelta

# Configuration
TIMEFRAME = 300  # 5 minutes
CANDLES_PER_REQUEST = 5000

# Correct Step Index symbols from Deriv API
SYMBOLS = {
    'stpRNG': 'Step Index 100',
    'stpRNG3': 'Step Index 300',
}

# RSI parameters to test
RSI_PARAMS = [
    (5, 10, 90),
    (5, 15, 85),
    (5, 20, 80),
    (7, 10, 90),
    (7, 15, 85),
    (7, 20, 80),
    (9, 10, 90),
    (9, 15, 85),
    (9, 20, 80),
    (14, 10, 90),
    (14, 15, 85),
    (14, 20, 80),
    (14, 25, 75),
    (14, 30, 70),
]


async def fetch_candles(symbol, count=5000, end_epoch=None):
    """Fetch candles from Deriv API"""
    ws_url = "wss://ws.binaryws.com/websockets/v3?app_id=1089"

    try:
        async with connect(ws_url) as ws:
            request = {
                "ticks_history": symbol,
                "adjust_start_time": 1,
                "count": count,
                "granularity": TIMEFRAME,
                "style": "candles"
            }

            if end_epoch:
                request["end"] = end_epoch
            else:
                request["end"] = "latest"

            await ws.send(json.dumps(request))
            response = await asyncio.wait_for(ws.recv(), timeout=30)
            data = json.loads(response)

            if 'error' in data:
                return None, data['error'].get('message', 'Unknown error')

            if 'candles' not in data or len(data['candles']) == 0:
                return None, "No candles returned"

            return data['candles'], None

    except Exception as e:
        return None, str(e)


async def fetch_year_data(symbol):
    """Fetch approximately 1 year of data by making multiple requests"""
    print(f"  Fetching data for {symbol}...")

    all_candles = []
    end_epoch = None

    # 1 year = ~105,000 5-min candles, fetch in chunks
    for i in range(25):  # Max 25 requests = 125,000 candles
        candles, error = await fetch_candles(symbol, CANDLES_PER_REQUEST, end_epoch)

        if error:
            if i == 0:
                print(f"    Error: {error}")
                return None
            break

        if not candles:
            break

        all_candles = candles + all_candles  # Prepend older data

        # Get the earliest epoch for next request
        earliest_epoch = candles[0]['epoch']
        end_epoch = earliest_epoch - 1

        print(f"    Chunk {i+1}: {len(candles)} candles, total: {len(all_candles)}")

        # Check if we have 1 year of data
        if len(all_candles) >= 100000:
            break

        await asyncio.sleep(0.5)  # Rate limiting

    if len(all_candles) < 100:
        print(f"    Insufficient data: only {len(all_candles)} candles")
        return None

    # Convert to DataFrame
    df = pd.DataFrame(all_candles)
    df['time'] = pd.to_datetime(df['epoch'], unit='s')
    df = df.rename(columns={'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close'})
    df = df[['time', 'Open', 'High', 'Low', 'Close', 'epoch']].set_index('time')
    df = df.astype({'Open': float, 'High': float, 'Low': float, 'Close': float})
    df = df.sort_index()

    # Remove duplicates
    df = df[~df.index.duplicated(keep='first')]

    # Calculate data range
    start_date = df.index[0]
    end_date = df.index[-1]
    days = (end_date - start_date).days

    print(f"    Total: {len(df)} candles over {days} days ({start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')})")

    return df


def calculate_rsi(closes, period):
    """Calculate RSI"""
    delta = closes.diff()
    gain = delta.where(delta > 0, 0).ewm(span=period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(span=period, adjust=False).mean()
    rs = gain / (loss + 0.0001)
    return 100 - (100 / (1 + rs))


def backtest_rsi(df, period, oversold, overbought):
    """
    Backtest RSI crossover strategy (binary options style)
    Buy when RSI crosses above oversold
    Sell when RSI crosses below overbought
    """
    df = df.copy()
    df['RSI'] = calculate_rsi(df['Close'], period)

    # Generate signals
    df['Signal'] = 0
    df.loc[(df['RSI'] > oversold) & (df['RSI'].shift(1) <= oversold), 'Signal'] = 1  # BUY
    df.loc[(df['RSI'] < overbought) & (df['RSI'].shift(1) >= overbought), 'Signal'] = -1  # SELL

    # Simulate binary options trades (5 min duration)
    trades = []
    for i in range(len(df) - 1):
        signal = df['Signal'].iloc[i]
        if signal != 0:
            entry_price = df['Close'].iloc[i]
            # Look 1 candle ahead for result (5-min binary option)
            if i + 1 < len(df):
                exit_price = df['Close'].iloc[i + 1]

                if signal == 1:  # CALL
                    win = exit_price > entry_price
                else:  # PUT
                    win = exit_price < entry_price

                trades.append({
                    'type': 'CALL' if signal == 1 else 'PUT',
                    'win': win
                })

    if len(trades) < 5:
        return None

    trades_df = pd.DataFrame(trades)
    wins = trades_df['win'].sum()
    total = len(trades_df)
    win_rate = (wins / total) * 100

    return {
        'period': period,
        'oversold': oversold,
        'overbought': overbought,
        'trades': total,
        'wins': wins,
        'losses': total - wins,
        'win_rate': round(win_rate, 2)
    }


async def main():
    print("=" * 70)
    print("STEP INDEX RSI BACKTEST - 1 YEAR DATA")
    print("=" * 70)
    print()

    results = []

    for symbol_code, symbol_name in SYMBOLS.items():
        print(f"\n{'='*70}")
        print(f"Testing: {symbol_name} ({symbol_code})")
        print("=" * 70)

        df = await fetch_year_data(symbol_code)

        if df is None:
            print(f"  Skipping {symbol_name} - no data available")
            continue

        print(f"\n  Testing RSI parameters...")
        symbol_results = []

        for period, oversold, overbought in RSI_PARAMS:
            result = backtest_rsi(df, period, oversold, overbought)
            if result:
                result['symbol'] = symbol_code
                result['name'] = symbol_name
                symbol_results.append(result)

        if symbol_results:
            # Sort by win rate
            sorted_results = sorted(symbol_results, key=lambda x: (-x['win_rate'], -x['trades']))

            print(f"\n  Top RSI Strategies for {symbol_name}:")
            print(f"  {'Strategy':<20} {'Trades':>8} {'Wins':>8} {'Win Rate':>10}")
            print(f"  {'-'*20} {'-'*8} {'-'*8} {'-'*10}")

            for r in sorted_results[:10]:
                strategy = f"RSI({r['period']}, {r['oversold']}/{r['overbought']})"
                print(f"  {strategy:<20} {r['trades']:>8} {r['wins']:>8} {r['win_rate']:>9.2f}%")

            # Add best result
            best = sorted_results[0]
            results.append(best)

    # Final summary
    print("\n" + "=" * 70)
    print("BEST RSI STRATEGY PER SYMBOL")
    print("=" * 70)

    if results:
        print(f"\n{'Symbol':<20} {'Strategy':<20} {'Trades':>8} {'Win Rate':>10}")
        print(f"{'-'*20} {'-'*20} {'-'*8} {'-'*10}")

        for r in results:
            strategy = f"RSI({r['period']}, {r['oversold']}/{r['overbought']})"
            print(f"{r['name']:<20} {strategy:<20} {r['trades']:>8} {r['win_rate']:>9.2f}%")

        # Save results to CSV
        df_results = pd.DataFrame(results)
        df_results.to_csv('/home/kopi/deriv_backtest/step_index_results.csv', index=False)
        print(f"\nResults saved to: step_index_results.csv")
    else:
        print("\nNo valid results found for Step Index symbols.")

    print("\n" + "=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
