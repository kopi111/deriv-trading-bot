#!/usr/bin/env python3
"""
Full Year Backtest - Find the Best Strategy
Fetches 1 year of data from Deriv API and tests multiple strategies
"""

import asyncio
import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from websockets import connect
from tabulate import tabulate
from config import DERIV_API_TOKEN, DERIV_WS_URL
import warnings
warnings.filterwarnings('ignore')

# Configuration
INITIAL_CAPITAL = 1000
RISK_PER_TRADE = 0.02
SYMBOLS = {
    'V75': 'R_75',
    'V100': 'R_100',
}

# =============================================================================
# DATA FETCHING - Multiple batches for 1 year
# =============================================================================

async def fetch_full_year_data(symbol, timeframe=300):
    """Fetch 1 year of data by making multiple API calls"""
    all_candles = []

    async with connect(DERIV_WS_URL) as ws:
        # Authorize
        await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
        auth = await asyncio.wait_for(ws.recv(), timeout=10)
        auth_data = json.loads(auth)

        if 'error' in auth_data:
            print(f"Auth error: {auth_data['error']['message']}")
            return None

        print(f"  Authenticated: {auth_data['authorize']['loginid']}")

        # Calculate how many batches we need
        # 5000 candles per request, 5-min = 300 seconds
        # 1 year = 365 * 24 * 12 = 105,120 candles for 5-min
        # We'll fetch in chunks going backwards

        end_time = int(datetime.now().timestamp())
        batches_needed = 22  # ~22 batches of 5000 = 110,000 candles = ~1 year

        for batch in range(batches_needed):
            request = {
                "ticks_history": symbol,
                "adjust_start_time": 1,
                "count": 5000,
                "end": end_time,
                "granularity": timeframe,
                "style": "candles"
            }

            await ws.send(json.dumps(request))
            response = await asyncio.wait_for(ws.recv(), timeout=30)
            data = json.loads(response)

            if 'error' in data:
                print(f"  Batch {batch+1} error: {data['error']['message']}")
                break

            if 'candles' not in data or len(data['candles']) == 0:
                print(f"  Batch {batch+1}: No more data")
                break

            candles = data['candles']
            all_candles = candles + all_candles  # Prepend older data

            # Set end_time to the oldest candle's epoch for next batch
            end_time = candles[0]['epoch'] - 1

            print(f"  Batch {batch+1}/{batches_needed}: {len(candles)} candles (Total: {len(all_candles)})")

            await asyncio.sleep(0.5)  # Rate limiting

        if len(all_candles) == 0:
            return None

        # Convert to DataFrame
        df = pd.DataFrame(all_candles)
        df['time'] = pd.to_datetime(df['epoch'], unit='s')
        df = df.rename(columns={'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close'})
        df = df[['time', 'Open', 'High', 'Low', 'Close']].set_index('time')
        df = df.astype(float)
        df = df.drop_duplicates()
        df = df.sort_index()

        return df


# =============================================================================
# TRADING STRATEGIES
# =============================================================================

class Strategies:

    @staticmethod
    def ema_cross(df, fast, slow):
        df = df.copy()
        df['EMA_F'] = df['Close'].ewm(span=fast, adjust=False).mean()
        df['EMA_S'] = df['Close'].ewm(span=slow, adjust=False).mean()
        df['Signal'] = 0
        df.loc[(df['EMA_F'] > df['EMA_S']) & (df['EMA_F'].shift(1) <= df['EMA_S'].shift(1)), 'Signal'] = 1
        df.loc[(df['EMA_F'] < df['EMA_S']) & (df['EMA_F'].shift(1) >= df['EMA_S'].shift(1)), 'Signal'] = -1
        return df

    @staticmethod
    def rsi(df, period, oversold, overbought):
        df = df.copy()
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0).ewm(span=period, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0)).ewm(span=period, adjust=False).mean()
        rs = gain / (loss + 0.0001)
        df['RSI'] = 100 - (100 / (1 + rs))
        df['Signal'] = 0
        df.loc[(df['RSI'] > oversold) & (df['RSI'].shift(1) <= oversold), 'Signal'] = 1
        df.loc[(df['RSI'] < overbought) & (df['RSI'].shift(1) >= overbought), 'Signal'] = -1
        return df

    @staticmethod
    def stoch_rsi(df, rsi_p, stoch_p, oversold, overbought):
        df = df.copy()
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0).ewm(span=rsi_p, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0)).ewm(span=rsi_p, adjust=False).mean()
        rs = gain / (loss + 0.0001)
        rsi = 100 - (100 / (1 + rs))
        rsi_low = rsi.rolling(stoch_p).min()
        rsi_high = rsi.rolling(stoch_p).max()
        df['StochRSI'] = (rsi - rsi_low) / (rsi_high - rsi_low + 0.0001) * 100
        df['Signal'] = 0
        df.loc[(df['StochRSI'] > oversold) & (df['StochRSI'].shift(1) <= oversold), 'Signal'] = 1
        df.loc[(df['StochRSI'] < overbought) & (df['StochRSI'].shift(1) >= overbought), 'Signal'] = -1
        return df

    @staticmethod
    def macd(df, fast, slow, signal):
        df = df.copy()
        df['EMA_F'] = df['Close'].ewm(span=fast, adjust=False).mean()
        df['EMA_S'] = df['Close'].ewm(span=slow, adjust=False).mean()
        df['MACD'] = df['EMA_F'] - df['EMA_S']
        df['MACD_Sig'] = df['MACD'].ewm(span=signal, adjust=False).mean()
        df['Hist'] = df['MACD'] - df['MACD_Sig']
        df['Signal'] = 0
        df.loc[(df['Hist'] > 0) & (df['Hist'].shift(1) <= 0), 'Signal'] = 1
        df.loc[(df['Hist'] < 0) & (df['Hist'].shift(1) >= 0), 'Signal'] = -1
        return df

    @staticmethod
    def bollinger(df, period, std):
        df = df.copy()
        df['MA'] = df['Close'].rolling(period).mean()
        df['STD'] = df['Close'].rolling(period).std()
        df['Upper'] = df['MA'] + std * df['STD']
        df['Lower'] = df['MA'] - std * df['STD']
        df['Signal'] = 0
        df.loc[(df['Close'] > df['Lower']) & (df['Close'].shift(1) <= df['Lower'].shift(1)), 'Signal'] = 1
        df.loc[(df['Close'] < df['Upper']) & (df['Close'].shift(1) >= df['Upper'].shift(1)), 'Signal'] = -1
        return df

    @staticmethod
    def triple_ema(df, fast, med, slow):
        df = df.copy()
        df['E1'] = df['Close'].ewm(span=fast, adjust=False).mean()
        df['E2'] = df['Close'].ewm(span=med, adjust=False).mean()
        df['E3'] = df['Close'].ewm(span=slow, adjust=False).mean()
        df['Signal'] = 0
        # Buy when all aligned bullish
        bull = (df['E1'] > df['E2']) & (df['E2'] > df['E3'])
        bear = (df['E1'] < df['E2']) & (df['E2'] < df['E3'])
        df.loc[bull & ~bull.shift(1).fillna(False), 'Signal'] = 1
        df.loc[bear & ~bear.shift(1).fillna(False), 'Signal'] = -1
        return df

    @staticmethod
    def atr_breakout(df, period, multiplier):
        df = df.copy()
        df['TR'] = np.maximum(
            df['High'] - df['Low'],
            np.maximum(
                abs(df['High'] - df['Close'].shift(1)),
                abs(df['Low'] - df['Close'].shift(1))
            )
        )
        df['ATR'] = df['TR'].rolling(period).mean()
        df['Upper'] = df['Close'].shift(1) + multiplier * df['ATR']
        df['Lower'] = df['Close'].shift(1) - multiplier * df['ATR']
        df['Signal'] = 0
        df.loc[df['Close'] > df['Upper'], 'Signal'] = 1
        df.loc[df['Close'] < df['Lower'], 'Signal'] = -1
        return df

    @staticmethod
    def donchian(df, period):
        df = df.copy()
        df['High_N'] = df['High'].rolling(period).max()
        df['Low_N'] = df['Low'].rolling(period).min()
        df['Signal'] = 0
        df.loc[df['Close'] > df['High_N'].shift(1), 'Signal'] = 1
        df.loc[df['Close'] < df['Low_N'].shift(1), 'Signal'] = -1
        return df

    @staticmethod
    def williams_r(df, period, oversold, overbought):
        df = df.copy()
        highest = df['High'].rolling(period).max()
        lowest = df['Low'].rolling(period).min()
        df['WR'] = -100 * (highest - df['Close']) / (highest - lowest + 0.0001)
        df['Signal'] = 0
        df.loc[(df['WR'] > oversold) & (df['WR'].shift(1) <= oversold), 'Signal'] = 1
        df.loc[(df['WR'] < overbought) & (df['WR'].shift(1) >= overbought), 'Signal'] = -1
        return df

    @staticmethod
    def keltner(df, period, multiplier):
        df = df.copy()
        df['EMA'] = df['Close'].ewm(span=period, adjust=False).mean()
        df['TR'] = np.maximum(df['High'] - df['Low'],
                              np.maximum(abs(df['High'] - df['Close'].shift(1)),
                                        abs(df['Low'] - df['Close'].shift(1))))
        df['ATR'] = df['TR'].ewm(span=period, adjust=False).mean()
        df['Upper'] = df['EMA'] + multiplier * df['ATR']
        df['Lower'] = df['EMA'] - multiplier * df['ATR']
        df['Signal'] = 0
        df.loc[(df['Close'] > df['Lower']) & (df['Close'].shift(1) <= df['Lower'].shift(1)), 'Signal'] = 1
        df.loc[(df['Close'] < df['Upper']) & (df['Close'].shift(1) >= df['Upper'].shift(1)), 'Signal'] = -1
        return df


# =============================================================================
# BACKTESTER
# =============================================================================

def backtest(df, sl_pct=0.01, tp_pct=0.02):
    """Backtest with stop loss and take profit"""
    capital = INITIAL_CAPITAL
    position = 0
    entry_price = 0
    trades = []

    for i in range(1, len(df)):
        price = df['Close'].iloc[i]
        high = df['High'].iloc[i]
        low = df['Low'].iloc[i]
        signal = df['Signal'].iloc[i] if not pd.isna(df['Signal'].iloc[i]) else 0

        if position == 1:
            sl = entry_price * (1 - sl_pct)
            tp = entry_price * (1 + tp_pct)
            if low <= sl:
                pnl = -sl_pct * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'pnl': pnl, 'result': 'SL'})
                position = 0
            elif high >= tp:
                pnl = tp_pct * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'pnl': pnl, 'result': 'TP'})
                position = 0

        elif position == -1:
            sl = entry_price * (1 + sl_pct)
            tp = entry_price * (1 - tp_pct)
            if high >= sl:
                pnl = -sl_pct * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'pnl': pnl, 'result': 'SL'})
                position = 0
            elif low <= tp:
                pnl = tp_pct * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append({'pnl': pnl, 'result': 'TP'})
                position = 0

        if position == 0 and signal != 0:
            position = 1 if signal == 1 else -1
            entry_price = price

    if len(trades) < 10:
        return None

    trades_df = pd.DataFrame(trades)
    winners = trades_df[trades_df['pnl'] > 0]
    losers = trades_df[trades_df['pnl'] < 0]

    return {
        'final': round(capital, 2),
        'return': round((capital - INITIAL_CAPITAL) / INITIAL_CAPITAL * 100, 2),
        'trades': len(trades),
        'win_rate': round(len(winners) / len(trades) * 100, 2),
        'pf': round(abs(winners['pnl'].sum() / losers['pnl'].sum()), 2) if len(losers) > 0 and losers['pnl'].sum() != 0 else 0,
    }


# =============================================================================
# MAIN
# =============================================================================

async def main():
    print("=" * 80)
    print("FULL YEAR BACKTEST - FINDING BEST STRATEGY")
    print("=" * 80)
    print(f"\nStarting Capital: ${INITIAL_CAPITAL}")
    print(f"Timeframe: 5 minutes")
    print(f"Period: 1 Year")
    print()

    strat = Strategies()
    all_results = []

    for sym_name, sym_code in SYMBOLS.items():
        print(f"\n{'='*80}")
        print(f"SYMBOL: {sym_name} ({sym_code})")
        print("=" * 80)

        print("Fetching 1 year of data...")
        df = await fetch_full_year_data(sym_code, 300)

        if df is None or len(df) < 1000:
            print(f"  Insufficient data for {sym_name}")
            continue

        days = (df.index[-1] - df.index[0]).days
        print(f"\n  Total: {len(df)} candles over {days} days")
        print(f"  From: {df.index[0]}")
        print(f"  To:   {df.index[-1]}")

        # Define all strategy variations to test
        strategies = [
            # EMA Crosses
            ('EMA(5/13)', lambda d: strat.ema_cross(d, 5, 13)),
            ('EMA(8/21)', lambda d: strat.ema_cross(d, 8, 21)),
            ('EMA(9/21)', lambda d: strat.ema_cross(d, 9, 21)),
            ('EMA(12/26)', lambda d: strat.ema_cross(d, 12, 26)),
            ('EMA(20/50)', lambda d: strat.ema_cross(d, 20, 50)),

            # RSI
            ('RSI(7,25/75)', lambda d: strat.rsi(d, 7, 25, 75)),
            ('RSI(7,30/70)', lambda d: strat.rsi(d, 7, 30, 70)),
            ('RSI(14,30/70)', lambda d: strat.rsi(d, 14, 30, 70)),
            ('RSI(14,20/80)', lambda d: strat.rsi(d, 14, 20, 80)),

            # Stochastic RSI
            ('StochRSI(7,7,20/80)', lambda d: strat.stoch_rsi(d, 7, 7, 20, 80)),
            ('StochRSI(7,7,15/85)', lambda d: strat.stoch_rsi(d, 7, 7, 15, 85)),
            ('StochRSI(14,14,20/80)', lambda d: strat.stoch_rsi(d, 14, 14, 20, 80)),

            # MACD
            ('MACD(8/17/9)', lambda d: strat.macd(d, 8, 17, 9)),
            ('MACD(12/26/9)', lambda d: strat.macd(d, 12, 26, 9)),
            ('MACD(5/13/6)', lambda d: strat.macd(d, 5, 13, 6)),

            # Bollinger Bands
            ('BB(20,2)', lambda d: strat.bollinger(d, 20, 2)),
            ('BB(14,1.5)', lambda d: strat.bollinger(d, 14, 1.5)),
            ('BB(20,2.5)', lambda d: strat.bollinger(d, 20, 2.5)),

            # Triple EMA
            ('TripleEMA(5/10/20)', lambda d: strat.triple_ema(d, 5, 10, 20)),
            ('TripleEMA(8/13/21)', lambda d: strat.triple_ema(d, 8, 13, 21)),

            # ATR Breakout
            ('ATR(14,1.5)', lambda d: strat.atr_breakout(d, 14, 1.5)),
            ('ATR(14,2)', lambda d: strat.atr_breakout(d, 14, 2)),

            # Donchian
            ('Donchian(20)', lambda d: strat.donchian(d, 20)),
            ('Donchian(10)', lambda d: strat.donchian(d, 10)),

            # Williams %R
            ('Williams(14,-80/-20)', lambda d: strat.williams_r(d, 14, -80, -20)),
            ('Williams(7,-80/-20)', lambda d: strat.williams_r(d, 7, -80, -20)),

            # Keltner
            ('Keltner(20,2)', lambda d: strat.keltner(d, 20, 2)),
            ('Keltner(14,1.5)', lambda d: strat.keltner(d, 14, 1.5)),
        ]

        # Test with different SL/TP combinations
        sl_tp_combos = [
            (0.005, 0.01),   # 0.5% SL, 1% TP (1:2)
            (0.01, 0.02),    # 1% SL, 2% TP (1:2)
            (0.01, 0.03),    # 1% SL, 3% TP (1:3)
            (0.015, 0.03),   # 1.5% SL, 3% TP (1:2)
            (0.02, 0.04),    # 2% SL, 4% TP (1:2)
        ]

        print(f"\n  Testing {len(strategies)} strategies x {len(sl_tp_combos)} SL/TP combos...")

        for strat_name, strat_func in strategies:
            try:
                strat_df = strat_func(df)
                for sl, tp in sl_tp_combos:
                    result = backtest(strat_df, sl, tp)
                    if result:
                        result['symbol'] = sym_name
                        result['strategy'] = strat_name
                        result['sl_tp'] = f"{sl*100:.1f}/{tp*100:.1f}%"
                        all_results.append(result)
            except Exception as e:
                pass

        print(f"  Completed testing for {sym_name}")

    # Sort and display results
    if all_results:
        print("\n" + "=" * 80)
        print("TOP 20 MOST PROFITABLE STRATEGIES (1 YEAR BACKTEST)")
        print("=" * 80)

        sorted_results = sorted(all_results, key=lambda x: x['return'], reverse=True)[:20]

        table = [[
            i+1,
            r['symbol'],
            r['strategy'],
            r['sl_tp'],
            f"${r['final']}",
            f"{r['return']}%",
            r['trades'],
            f"{r['win_rate']}%",
            r['pf']
        ] for i, r in enumerate(sorted_results)]

        print(tabulate(table,
                      headers=['#', 'Symbol', 'Strategy', 'SL/TP', 'Final', 'Return', 'Trades', 'Win%', 'PF'],
                      tablefmt='grid'))

        # Best overall
        best = sorted_results[0]
        print("\n" + "=" * 80)
        print("BEST STRATEGY FOUND")
        print("=" * 80)
        print(f"""
    Symbol:         {best['symbol']}
    Strategy:       {best['strategy']}
    SL/TP:          {best['sl_tp']}

    Final Capital:  ${best['final']} (from $1000)
    Total Return:   {best['return']}%
    Total Trades:   {best['trades']}
    Win Rate:       {best['win_rate']}%
    Profit Factor:  {best['pf']}
        """)

        # Save results to CSV
        results_df = pd.DataFrame(sorted_results)
        results_df.to_csv('/home/kopi/deriv_backtest/backtest_results.csv', index=False)
        print("\nResults saved to: ~/deriv_backtest/backtest_results.csv")

    print("\n" + "=" * 80)
    print("BACKTEST COMPLETE")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
