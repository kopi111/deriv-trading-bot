#!/usr/bin/env python3
"""
Deriv Synthetic Indices Backtesting System
Tests multiple strategies on V75, V100, Step Index 100, Step Index 300
"""

import asyncio
import json
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from websockets import connect
from tabulate import tabulate
import warnings
warnings.filterwarnings('ignore')

# Configuration
INITIAL_CAPITAL = 1000
RISK_PER_TRADE = 0.02  # 2% risk per trade
TIMEFRAME = 300  # 5 minutes in seconds
BACKTEST_DAYS = 365

# Deriv symbols for synthetic indices
SYMBOLS = {
    'Volatility 75 Index': 'R_75',
    'Volatility 100 Index': 'R_100',
    'Step Index 100': 'stpRNG',
    'Step Index 300': 'stpRNG300',
}

class DerivDataFetcher:
    """Fetches historical data from Deriv API"""

    def __init__(self):
        self.ws_url = "wss://ws.binaryws.com/websockets/v3?app_id=1089"

    async def fetch_candles(self, symbol, count=5000):
        """Fetch historical candles from Deriv"""
        try:
            async with connect(self.ws_url) as ws:
                request = {
                    "ticks_history": symbol,
                    "adjust_start_time": 1,
                    "count": count,
                    "end": "latest",
                    "granularity": TIMEFRAME,
                    "style": "candles"
                }
                await ws.send(json.dumps(request))
                response = await asyncio.wait_for(ws.recv(), timeout=30)
                data = json.loads(response)

                if 'error' in data:
                    print(f"  Error fetching {symbol}: {data['error']['message']}")
                    return None

                if 'candles' not in data:
                    print(f"  No candle data for {symbol}")
                    return None

                candles = data['candles']
                df = pd.DataFrame(candles)
                df['time'] = pd.to_datetime(df['epoch'], unit='s')
                df = df.rename(columns={'open': 'Open', 'high': 'High', 'low': 'Low', 'close': 'Close'})
                df = df[['time', 'Open', 'High', 'Low', 'Close']].set_index('time')
                df = df.astype(float)
                return df

        except Exception as e:
            print(f"  Error: {e}")
            return None


class TradingStrategies:
    """Implementation of trading strategies"""

    @staticmethod
    def ma_crossover(df, fast_period=10, slow_period=30):
        """Moving Average Crossover Strategy"""
        df = df.copy()
        df['MA_Fast'] = df['Close'].rolling(window=fast_period).mean()
        df['MA_Slow'] = df['Close'].rolling(window=slow_period).mean()

        df['Signal'] = 0
        df.loc[df['MA_Fast'] > df['MA_Slow'], 'Signal'] = 1  # Buy
        df.loc[df['MA_Fast'] < df['MA_Slow'], 'Signal'] = -1  # Sell

        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def rsi_strategy(df, period=14, oversold=30, overbought=70):
        """RSI Overbought/Oversold Strategy"""
        df = df.copy()
        delta = df['Close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()

        rs = gain / loss
        df['RSI'] = 100 - (100 / (1 + rs))

        df['Signal'] = 0
        df.loc[df['RSI'] < oversold, 'Signal'] = 1  # Buy
        df.loc[df['RSI'] > overbought, 'Signal'] = -1  # Sell

        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def bollinger_bands(df, period=20, std_dev=2):
        """Bollinger Bands Strategy"""
        df = df.copy()
        df['MA'] = df['Close'].rolling(window=period).mean()
        df['STD'] = df['Close'].rolling(window=period).std()
        df['Upper'] = df['MA'] + (df['STD'] * std_dev)
        df['Lower'] = df['MA'] - (df['STD'] * std_dev)

        df['Signal'] = 0
        df.loc[df['Close'] < df['Lower'], 'Signal'] = 1  # Buy at lower band
        df.loc[df['Close'] > df['Upper'], 'Signal'] = -1  # Sell at upper band

        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def macd_strategy(df, fast=12, slow=26, signal=9):
        """MACD Strategy"""
        df = df.copy()
        df['EMA_Fast'] = df['Close'].ewm(span=fast, adjust=False).mean()
        df['EMA_Slow'] = df['Close'].ewm(span=slow, adjust=False).mean()
        df['MACD'] = df['EMA_Fast'] - df['EMA_Slow']
        df['MACD_Signal'] = df['MACD'].ewm(span=signal, adjust=False).mean()

        df['Signal'] = 0
        df.loc[df['MACD'] > df['MACD_Signal'], 'Signal'] = 1  # Buy
        df.loc[df['MACD'] < df['MACD_Signal'], 'Signal'] = -1  # Sell

        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def breakout_strategy(df, lookback=20):
        """Break of Structure / Breakout Strategy"""
        df = df.copy()
        df['Resistance'] = df['High'].rolling(window=lookback).max()
        df['Support'] = df['Low'].rolling(window=lookback).min()

        df['Signal'] = 0
        # Buy on resistance breakout
        df.loc[df['Close'] > df['Resistance'].shift(1), 'Signal'] = 1
        # Sell on support breakdown
        df.loc[df['Close'] < df['Support'].shift(1), 'Signal'] = -1

        df['Position'] = df['Signal'].diff()
        return df


class Backtester:
    """Backtesting engine"""

    def __init__(self, initial_capital=INITIAL_CAPITAL):
        self.initial_capital = initial_capital

    def run_backtest(self, df, strategy_name):
        """Run backtest on strategy signals"""
        if df is None or len(df) < 50:
            return None

        df = df.copy()
        capital = self.initial_capital
        position = 0
        entry_price = 0
        trades = []
        equity_curve = [capital]

        for i in range(1, len(df)):
            if pd.isna(df['Position'].iloc[i]):
                equity_curve.append(capital)
                continue

            price = df['Close'].iloc[i]

            # Entry signals
            if df['Position'].iloc[i] == 2 and position == 0:  # Buy signal
                position = 1
                entry_price = price
                position_size = (capital * RISK_PER_TRADE) / (price * 0.01)  # Simple position sizing

            elif df['Position'].iloc[i] == -2 and position == 0:  # Sell signal
                position = -1
                entry_price = price
                position_size = (capital * RISK_PER_TRADE) / (price * 0.01)

            # Exit signals
            elif df['Position'].iloc[i] == -2 and position == 1:  # Exit long
                pnl = (price - entry_price) / entry_price * (capital * RISK_PER_TRADE) * 10
                capital += pnl
                trades.append({
                    'type': 'LONG',
                    'entry': entry_price,
                    'exit': price,
                    'pnl': pnl,
                    'capital': capital
                })
                position = 0

            elif df['Position'].iloc[i] == 2 and position == -1:  # Exit short
                pnl = (entry_price - price) / entry_price * (capital * RISK_PER_TRADE) * 10
                capital += pnl
                trades.append({
                    'type': 'SHORT',
                    'entry': entry_price,
                    'exit': price,
                    'pnl': pnl,
                    'capital': capital
                })
                position = 0

            equity_curve.append(capital)

        # Calculate metrics
        if len(trades) == 0:
            return None

        trades_df = pd.DataFrame(trades)
        winning_trades = trades_df[trades_df['pnl'] > 0]
        losing_trades = trades_df[trades_df['pnl'] < 0]

        total_return = ((capital - self.initial_capital) / self.initial_capital) * 100
        win_rate = len(winning_trades) / len(trades) * 100 if len(trades) > 0 else 0

        avg_win = winning_trades['pnl'].mean() if len(winning_trades) > 0 else 0
        avg_loss = abs(losing_trades['pnl'].mean()) if len(losing_trades) > 0 else 1
        profit_factor = (winning_trades['pnl'].sum() / abs(losing_trades['pnl'].sum())) if len(losing_trades) > 0 and losing_trades['pnl'].sum() != 0 else 0

        # Max drawdown
        equity_series = pd.Series(equity_curve)
        rolling_max = equity_series.cummax()
        drawdown = (equity_series - rolling_max) / rolling_max * 100
        max_drawdown = drawdown.min()

        return {
            'strategy': strategy_name,
            'final_capital': round(capital, 2),
            'total_return': round(total_return, 2),
            'total_trades': len(trades),
            'win_rate': round(win_rate, 2),
            'profit_factor': round(profit_factor, 2),
            'max_drawdown': round(max_drawdown, 2),
            'avg_win': round(avg_win, 2),
            'avg_loss': round(avg_loss, 2)
        }


async def main():
    print("=" * 70)
    print("DERIV SYNTHETIC INDICES BACKTESTING SYSTEM")
    print("=" * 70)
    print(f"\nConfiguration:")
    print(f"  - Initial Capital: ${INITIAL_CAPITAL}")
    print(f"  - Timeframe: 5 minutes")
    print(f"  - Risk per trade: {RISK_PER_TRADE * 100}%")
    print(f"  - Fetching maximum available historical data...")
    print()

    fetcher = DerivDataFetcher()
    strategies = TradingStrategies()
    backtester = Backtester()

    all_results = []

    for symbol_name, symbol_code in SYMBOLS.items():
        print(f"\n{'='*70}")
        print(f"Testing: {symbol_name} ({symbol_code})")
        print("=" * 70)

        # Fetch data
        print(f"Fetching historical data...")
        df = await fetcher.fetch_candles(symbol_code, count=5000)

        if df is None or len(df) < 100:
            print(f"  Insufficient data for {symbol_name}, skipping...")
            continue

        print(f"  Loaded {len(df)} candles from {df.index[0]} to {df.index[-1]}")

        # Test each strategy
        strategy_tests = [
            ('MA Crossover (10/30)', strategies.ma_crossover(df)),
            ('RSI (14)', strategies.rsi_strategy(df)),
            ('Bollinger Bands (20,2)', strategies.bollinger_bands(df)),
            ('MACD (12/26/9)', strategies.macd_strategy(df)),
            ('Breakout (20)', strategies.breakout_strategy(df)),
        ]

        symbol_results = []
        for strategy_name, strategy_df in strategy_tests:
            result = backtester.run_backtest(strategy_df, strategy_name)
            if result:
                result['symbol'] = symbol_name
                symbol_results.append(result)
                all_results.append(result)

        # Display results for this symbol
        if symbol_results:
            print(f"\nResults for {symbol_name}:")
            results_table = [[
                r['strategy'],
                f"${r['final_capital']}",
                f"{r['total_return']}%",
                r['total_trades'],
                f"{r['win_rate']}%",
                r['profit_factor'],
                f"{r['max_drawdown']}%"
            ] for r in symbol_results]

            print(tabulate(results_table,
                          headers=['Strategy', 'Final $', 'Return', 'Trades', 'Win %', 'PF', 'Max DD'],
                          tablefmt='grid'))

    # Final Summary
    print("\n" + "=" * 70)
    print("OVERALL RESULTS SUMMARY - RANKED BY TOTAL RETURN")
    print("=" * 70)

    if all_results:
        # Sort by total return
        sorted_results = sorted(all_results, key=lambda x: x['total_return'], reverse=True)

        summary_table = [[
            r['symbol'][:15],
            r['strategy'],
            f"${r['final_capital']}",
            f"{r['total_return']}%",
            r['total_trades'],
            f"{r['win_rate']}%",
            r['profit_factor'],
            f"{r['max_drawdown']}%"
        ] for r in sorted_results]

        print(tabulate(summary_table,
                      headers=['Symbol', 'Strategy', 'Final $', 'Return', 'Trades', 'Win %', 'PF', 'Max DD'],
                      tablefmt='grid'))

        # Best Strategy
        best = sorted_results[0]
        print("\n" + "=" * 70)
        print("MOST PROFITABLE STRATEGY")
        print("=" * 70)
        print(f"\n  Symbol:         {best['symbol']}")
        print(f"  Strategy:       {best['strategy']}")
        print(f"  Final Capital:  ${best['final_capital']}")
        print(f"  Total Return:   {best['total_return']}%")
        print(f"  Total Trades:   {best['total_trades']}")
        print(f"  Win Rate:       {best['win_rate']}%")
        print(f"  Profit Factor:  {best['profit_factor']}")
        print(f"  Max Drawdown:   {best['max_drawdown']}%")

        # Risk-adjusted best (highest profit factor with positive returns)
        profitable = [r for r in sorted_results if r['total_return'] > 0 and r['profit_factor'] > 1]
        if profitable:
            risk_adjusted = sorted(profitable, key=lambda x: x['profit_factor'], reverse=True)[0]
            print("\n" + "=" * 70)
            print("BEST RISK-ADJUSTED STRATEGY (Highest Profit Factor)")
            print("=" * 70)
            print(f"\n  Symbol:         {risk_adjusted['symbol']}")
            print(f"  Strategy:       {risk_adjusted['strategy']}")
            print(f"  Final Capital:  ${risk_adjusted['final_capital']}")
            print(f"  Total Return:   {risk_adjusted['total_return']}%")
            print(f"  Profit Factor:  {risk_adjusted['profit_factor']}")
            print(f"  Max Drawdown:   {risk_adjusted['max_drawdown']}%")

    print("\n" + "=" * 70)
    print("DISCLAIMER: Past performance does not guarantee future results.")
    print("Always use proper risk management when trading.")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
