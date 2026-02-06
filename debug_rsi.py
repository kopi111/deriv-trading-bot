#!/usr/bin/env python3
"""Debug RSI values"""

import asyncio
import json
import pandas as pd
from websockets import connect

TIMEFRAME = 300

def calculate_rsi(closes, period):
    prices = pd.Series(closes)
    delta = prices.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = (-delta.where(delta < 0, 0.0))
    avg_gain = gain.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, 1e-10)
    rsi = 100 - (100 / (1 + rs))
    return rsi.clip(0, 100)

async def main():
    symbols = ['R_100', 'R_75', 'R_50', 'stpRNG']
    ws_url = "wss://ws.binaryws.com/websockets/v3?app_id=1089"

    for symbol in symbols:
        print(f"\n{'='*60}")
        print(f"Checking {symbol}")
        print("="*60)

        try:
            async with connect(ws_url) as ws:
                await ws.send(json.dumps({
                    "ticks_history": symbol,
                    "count": 1000,
                    "end": "latest",
                    "granularity": TIMEFRAME,
                    "style": "candles"
                }))
                response = await asyncio.wait_for(ws.recv(), timeout=30)
                data = json.loads(response)

                if 'error' in data:
                    print(f"  Error: {data['error']['message']}")
                    continue

                if 'candles' not in data:
                    print(f"  No data")
                    continue

                candles = data['candles']
                df = pd.DataFrame(candles)
                closes = df['close'].astype(float).values

                # Test different RSI periods
                for period in [5, 9, 14]:
                    rsi = calculate_rsi(closes, period)
                    rsi_valid = rsi.dropna()

                    print(f"\n  RSI({period}):")
                    print(f"    Min: {rsi_valid.min():.2f}")
                    print(f"    Max: {rsi_valid.max():.2f}")
                    print(f"    Mean: {rsi_valid.mean():.2f}")

                    # Count extremes
                    oversold_20 = (rsi_valid < 20).sum()
                    oversold_30 = (rsi_valid < 30).sum()
                    overbought_70 = (rsi_valid > 70).sum()
                    overbought_80 = (rsi_valid > 80).sum()

                    print(f"    RSI < 20: {oversold_20} times")
                    print(f"    RSI < 30: {oversold_30} times")
                    print(f"    RSI > 70: {overbought_70} times")
                    print(f"    RSI > 80: {overbought_80} times")

        except Exception as e:
            print(f"  Error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
