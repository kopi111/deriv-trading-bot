#!/usr/bin/env python3
"""
Quick Backtest - Find Best Strategy
Optimized for speed - tests key strategies on available data
"""

import asyncio
import json
import pandas as pd
import numpy as np
from websockets import connect
from tabulate import tabulate
from config import DERIV_API_TOKEN, DERIV_WS_URL
import warnings
warnings.filterwarnings('ignore')

INITIAL_CAPITAL = 1000
RISK_PER_TRADE = 0.02

SYMBOLS = ['R_75', 'R_100', 'R_50']
SYMBOL_NAMES = {'R_75': 'V75', 'R_100': 'V100', 'R_50': 'V50'}

async def fetch_data(symbol, count=5000):
    """Fetch data from Deriv"""
    try:
        async with connect(DERIV_WS_URL) as ws:
            await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
            await asyncio.wait_for(ws.recv(), timeout=15)

            await ws.send(json.dumps({
                "ticks_history": symbol,
                "adjust_start_time": 1,
                "count": count,
                "end": "latest",
                "granularity": 300,
                "style": "candles"
            }))
            response = await asyncio.wait_for(ws.recv(), timeout=30)
            data = json.loads(response)

            if 'candles' not in data:
                return None

            df = pd.DataFrame(data['candles'])
            df['time'] = pd.to_datetime(df['epoch'], unit='s')
            df = df.rename(columns={'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close'})
            df = df[['time', 'Open', 'High', 'Low', 'Close']].set_index('time').astype(float)
            return df
    except Exception as e:
        print(f"  Error fetching {symbol}: {e}")
        return None

def ema_cross(df, fast, slow):
    df = df.copy()
    df['EMA_F'] = df['Close'].ewm(span=fast, adjust=False).mean()
    df['EMA_S'] = df['Close'].ewm(span=slow, adjust=False).mean()
    df['Signal'] = 0
    df.loc[(df['EMA_F'] > df['EMA_S']) & (df['EMA_F'].shift(1) <= df['EMA_S'].shift(1)), 'Signal'] = 1
    df.loc[(df['EMA_F'] < df['EMA_S']) & (df['EMA_F'].shift(1) >= df['EMA_S'].shift(1)), 'Signal'] = -1
    return df

def rsi_strat(df, period, oversold, overbought):
    df = df.copy()
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).ewm(span=period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(span=period, adjust=False).mean()
    df['RSI'] = 100 - (100 / (1 + gain / (loss + 0.0001)))
    df['Signal'] = 0
    df.loc[(df['RSI'] > oversold) & (df['RSI'].shift(1) <= oversold), 'Signal'] = 1
    df.loc[(df['RSI'] < overbought) & (df['RSI'].shift(1) >= overbought), 'Signal'] = -1
    return df

def stoch_rsi(df, rsi_p, stoch_p, os, ob):
    df = df.copy()
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).ewm(span=rsi_p, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(span=rsi_p, adjust=False).mean()
    rsi = 100 - (100 / (1 + gain / (loss + 0.0001)))
    rsi_low = rsi.rolling(stoch_p).min()
    rsi_high = rsi.rolling(stoch_p).max()
    df['SRSI'] = (rsi - rsi_low) / (rsi_high - rsi_low + 0.0001) * 100
    df['Signal'] = 0
    df.loc[(df['SRSI'] > os) & (df['SRSI'].shift(1) <= os), 'Signal'] = 1
    df.loc[(df['SRSI'] < ob) & (df['SRSI'].shift(1) >= ob), 'Signal'] = -1
    return df

def macd_strat(df, fast, slow, sig):
    df = df.copy()
    ef = df['Close'].ewm(span=fast, adjust=False).mean()
    es = df['Close'].ewm(span=slow, adjust=False).mean()
    macd = ef - es
    signal_line = macd.ewm(span=sig, adjust=False).mean()
    df['Hist'] = macd - signal_line
    df['Signal'] = 0
    df.loc[(df['Hist'] > 0) & (df['Hist'].shift(1) <= 0), 'Signal'] = 1
    df.loc[(df['Hist'] < 0) & (df['Hist'].shift(1) >= 0), 'Signal'] = -1
    return df

def bb_strat(df, period, std):
    df = df.copy()
    ma = df['Close'].rolling(period).mean()
    std_dev = df['Close'].rolling(period).std()
    df['Upper'] = ma + std * std_dev
    df['Lower'] = ma - std * std_dev
    df['Signal'] = 0
    df.loc[(df['Close'] > df['Lower']) & (df['Close'].shift(1) <= df['Lower'].shift(1)), 'Signal'] = 1
    df.loc[(df['Close'] < df['Upper']) & (df['Close'].shift(1) >= df['Upper'].shift(1)), 'Signal'] = -1
    return df

def triple_ema(df, f, m, s):
    df = df.copy()
    df['E1'] = df['Close'].ewm(span=f, adjust=False).mean()
    df['E2'] = df['Close'].ewm(span=m, adjust=False).mean()
    df['E3'] = df['Close'].ewm(span=s, adjust=False).mean()
    bull = (df['E1'] > df['E2']) & (df['E2'] > df['E3'])
    bear = (df['E1'] < df['E2']) & (df['E2'] < df['E3'])
    df['Signal'] = 0
    df.loc[bull & ~bull.shift(1).fillna(False), 'Signal'] = 1
    df.loc[bear & ~bear.shift(1).fillna(False), 'Signal'] = -1
    return df

def donchian(df, period):
    df = df.copy()
    df['HH'] = df['High'].rolling(period).max()
    df['LL'] = df['Low'].rolling(period).min()
    df['Signal'] = 0
    df.loc[df['Close'] > df['HH'].shift(1), 'Signal'] = 1
    df.loc[df['Close'] < df['LL'].shift(1), 'Signal'] = -1
    return df

def williams_r(df, period, os, ob):
    df = df.copy()
    hh = df['High'].rolling(period).max()
    ll = df['Low'].rolling(period).min()
    df['WR'] = -100 * (hh - df['Close']) / (hh - ll + 0.0001)
    df['Signal'] = 0
    df.loc[(df['WR'] > os) & (df['WR'].shift(1) <= os), 'Signal'] = 1
    df.loc[(df['WR'] < ob) & (df['WR'].shift(1) >= ob), 'Signal'] = -1
    return df

def momentum(df, period, thresh):
    df = df.copy()
    df['Mom'] = df['Close'].pct_change(period)
    df['Signal'] = 0
    df.loc[df['Mom'] > thresh, 'Signal'] = 1
    df.loc[df['Mom'] < -thresh, 'Signal'] = -1
    return df

def backtest(df, sl_pct, tp_pct):
    capital = INITIAL_CAPITAL
    position = 0
    entry = 0
    trades = []

    for i in range(1, len(df)):
        p = df['Close'].iloc[i]
        h = df['High'].iloc[i]
        l = df['Low'].iloc[i]
        sig = df['Signal'].iloc[i] if not pd.isna(df['Signal'].iloc[i]) else 0

        if position == 1:
            if l <= entry * (1 - sl_pct):
                pnl = -sl_pct * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append(pnl)
                position = 0
            elif h >= entry * (1 + tp_pct):
                pnl = tp_pct * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append(pnl)
                position = 0
        elif position == -1:
            if h >= entry * (1 + sl_pct):
                pnl = -sl_pct * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append(pnl)
                position = 0
            elif l <= entry * (1 - tp_pct):
                pnl = tp_pct * RISK_PER_TRADE * capital * 10
                capital += pnl
                trades.append(pnl)
                position = 0

        if position == 0 and sig != 0:
            position = 1 if sig == 1 else -1
            entry = p

    if len(trades) < 5:
        return None

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t < 0]
    pf = abs(sum(wins) / sum(losses)) if losses and sum(losses) != 0 else 0

    return {
        'final': round(capital, 2),
        'ret': round((capital - INITIAL_CAPITAL) / INITIAL_CAPITAL * 100, 2),
        'trades': len(trades),
        'winrate': round(len(wins) / len(trades) * 100, 2),
        'pf': round(pf, 2)
    }

async def main():
    print("=" * 80)
    print("BACKTEST - FINDING BEST STRATEGY FOR SYNTHETIC INDICES")
    print("=" * 80)

    results = []

    strategies = [
        ('EMA(5/13)', lambda d: ema_cross(d, 5, 13)),
        ('EMA(8/21)', lambda d: ema_cross(d, 8, 21)),
        ('EMA(9/21)', lambda d: ema_cross(d, 9, 21)),
        ('EMA(12/26)', lambda d: ema_cross(d, 12, 26)),
        ('EMA(3/8)', lambda d: ema_cross(d, 3, 8)),
        ('RSI(7,25/75)', lambda d: rsi_strat(d, 7, 25, 75)),
        ('RSI(7,30/70)', lambda d: rsi_strat(d, 7, 30, 70)),
        ('RSI(14,30/70)', lambda d: rsi_strat(d, 14, 30, 70)),
        ('RSI(5,20/80)', lambda d: rsi_strat(d, 5, 20, 80)),
        ('StochRSI(7,7,20/80)', lambda d: stoch_rsi(d, 7, 7, 20, 80)),
        ('StochRSI(7,7,15/85)', lambda d: stoch_rsi(d, 7, 7, 15, 85)),
        ('StochRSI(14,14,20/80)', lambda d: stoch_rsi(d, 14, 14, 20, 80)),
        ('StochRSI(5,5,20/80)', lambda d: stoch_rsi(d, 5, 5, 20, 80)),
        ('MACD(8/17/9)', lambda d: macd_strat(d, 8, 17, 9)),
        ('MACD(12/26/9)', lambda d: macd_strat(d, 12, 26, 9)),
        ('MACD(5/13/6)', lambda d: macd_strat(d, 5, 13, 6)),
        ('MACD(5/10/4)', lambda d: macd_strat(d, 5, 10, 4)),
        ('BB(20,2)', lambda d: bb_strat(d, 20, 2)),
        ('BB(14,1.5)', lambda d: bb_strat(d, 14, 1.5)),
        ('BB(10,1.5)', lambda d: bb_strat(d, 10, 1.5)),
        ('TripleEMA(5/10/20)', lambda d: triple_ema(d, 5, 10, 20)),
        ('TripleEMA(8/13/21)', lambda d: triple_ema(d, 8, 13, 21)),
        ('TripleEMA(3/7/14)', lambda d: triple_ema(d, 3, 7, 14)),
        ('Donchian(20)', lambda d: donchian(d, 20)),
        ('Donchian(10)', lambda d: donchian(d, 10)),
        ('Donchian(15)', lambda d: donchian(d, 15)),
        ('Williams(14,-80/-20)', lambda d: williams_r(d, 14, -80, -20)),
        ('Williams(7,-80/-20)', lambda d: williams_r(d, 7, -80, -20)),
        ('Momentum(10,0.1%)', lambda d: momentum(d, 10, 0.001)),
        ('Momentum(5,0.05%)', lambda d: momentum(d, 5, 0.0005)),
    ]

    sl_tp_combos = [
        (0.005, 0.01),   # 0.5/1%
        (0.005, 0.015),  # 0.5/1.5%
        (0.01, 0.02),    # 1/2%
        (0.01, 0.03),    # 1/3%
        (0.015, 0.03),   # 1.5/3%
        (0.02, 0.04),    # 2/4%
        (0.02, 0.06),    # 2/6%
    ]

    for sym in SYMBOLS:
        print(f"\nFetching {SYMBOL_NAMES[sym]}...")
        df = await fetch_data(sym)
        if df is None or len(df) < 100:
            print(f"  No data for {sym}")
            continue

        days = (df.index[-1] - df.index[0]).days
        print(f"  {len(df)} candles ({days} days)")

        for strat_name, strat_func in strategies:
            try:
                sdf = strat_func(df)
                for sl, tp in sl_tp_combos:
                    res = backtest(sdf, sl, tp)
                    if res:
                        res['symbol'] = SYMBOL_NAMES[sym]
                        res['strategy'] = strat_name
                        res['sl_tp'] = f"{sl*100}/{tp*100}%"
                        results.append(res)
            except:
                pass

    if not results:
        print("No results generated")
        return

    # Sort by return
    sorted_res = sorted(results, key=lambda x: x['ret'], reverse=True)

    print("\n" + "=" * 80)
    print("TOP 25 STRATEGIES BY RETURN")
    print("=" * 80)

    table = [[
        i+1, r['symbol'], r['strategy'], r['sl_tp'],
        f"${r['final']}", f"{r['ret']}%", r['trades'],
        f"{r['winrate']}%", r['pf']
    ] for i, r in enumerate(sorted_res[:25])]

    print(tabulate(table,
                  headers=['#', 'Sym', 'Strategy', 'SL/TP', 'Final', 'Return', 'Trades', 'Win%', 'PF'],
                  tablefmt='grid'))

    # Best by profit factor (filter positive returns)
    profitable = [r for r in sorted_res if r['ret'] > 0 and r['pf'] > 1]
    if profitable:
        best_pf = sorted(profitable, key=lambda x: x['pf'], reverse=True)[:10]
        print("\n" + "=" * 80)
        print("TOP 10 BY PROFIT FACTOR (Positive Return Only)")
        print("=" * 80)
        table2 = [[
            i+1, r['symbol'], r['strategy'], r['sl_tp'],
            f"{r['ret']}%", f"{r['winrate']}%", r['pf']
        ] for i, r in enumerate(best_pf)]
        print(tabulate(table2,
                      headers=['#', 'Sym', 'Strategy', 'SL/TP', 'Return', 'Win%', 'PF'],
                      tablefmt='grid'))

    # Winner
    best = sorted_res[0]
    print("\n" + "=" * 80)
    print("BEST STRATEGY")
    print("=" * 80)
    print(f"""
    Symbol:        {best['symbol']}
    Strategy:      {best['strategy']}
    SL/TP:         {best['sl_tp']}
    Final:         ${best['final']}
    Return:        {best['ret']}%
    Trades:        {best['trades']}
    Win Rate:      {best['winrate']}%
    Profit Factor: {best['pf']}
    """)

    # Save to CSV
    pd.DataFrame(sorted_res).to_csv('/home/kopi/deriv_backtest/results.csv', index=False)
    print("Results saved to ~/deriv_backtest/results.csv")

if __name__ == "__main__":
    asyncio.run(main())
