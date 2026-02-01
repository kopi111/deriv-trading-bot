#!/usr/bin/env python3
"""
Optimized Deriv Synthetic Indices Backtesting System
Tests multiple strategies with various parameter combinations
"""

import asyncio
import json
import pandas as pd
import numpy as np
from websockets import connect
from tabulate import tabulate
import warnings
warnings.filterwarnings('ignore')

# Configuration
INITIAL_CAPITAL = 1000
RISK_PER_TRADE = 0.02
TIMEFRAME = 300  # 5 minutes

SYMBOLS = {
    'Volatility 75 Index': 'R_75',
    'Volatility 100 Index': 'R_100',
    'Step Index': 'stpRNG',
}

class DerivDataFetcher:
    def __init__(self):
        self.ws_url = "wss://ws.binaryws.com/websockets/v3?app_id=1089"

    async def fetch_candles(self, symbol, count=5000):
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

                if 'error' in data or 'candles' not in data:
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


class OptimizedStrategies:
    """Optimized trading strategies with multiple parameter sets"""

    @staticmethod
    def ema_crossover(df, fast=5, slow=13):
        """EMA Crossover - faster response than SMA"""
        df = df.copy()
        df['EMA_Fast'] = df['Close'].ewm(span=fast, adjust=False).mean()
        df['EMA_Slow'] = df['Close'].ewm(span=slow, adjust=False).mean()
        df['Signal'] = 0
        df.loc[df['EMA_Fast'] > df['EMA_Slow'], 'Signal'] = 1
        df.loc[df['EMA_Fast'] < df['EMA_Slow'], 'Signal'] = -1
        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def rsi_strategy(df, period=7, oversold=25, overbought=75):
        """RSI with tighter thresholds for more signals"""
        df = df.copy()
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0).ewm(span=period, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0)).ewm(span=period, adjust=False).mean()
        rs = gain / (loss + 0.0001)
        df['RSI'] = 100 - (100 / (1 + rs))

        df['Signal'] = 0
        # Buy when RSI crosses above oversold
        df.loc[(df['RSI'] > oversold) & (df['RSI'].shift(1) <= oversold), 'Signal'] = 1
        # Sell when RSI crosses below overbought
        df.loc[(df['RSI'] < overbought) & (df['RSI'].shift(1) >= overbought), 'Signal'] = -1
        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def bollinger_mean_reversion(df, period=14, std_dev=1.5):
        """Bollinger Bands with tighter bands for more signals"""
        df = df.copy()
        df['MA'] = df['Close'].rolling(window=period).mean()
        df['STD'] = df['Close'].rolling(window=period).std()
        df['Upper'] = df['MA'] + (df['STD'] * std_dev)
        df['Lower'] = df['MA'] - (df['STD'] * std_dev)

        df['Signal'] = 0
        # Buy when price crosses above lower band (from below)
        df.loc[(df['Close'] > df['Lower']) & (df['Close'].shift(1) <= df['Lower'].shift(1)), 'Signal'] = 1
        # Sell when price crosses below upper band (from above)
        df.loc[(df['Close'] < df['Upper']) & (df['Close'].shift(1) >= df['Upper'].shift(1)), 'Signal'] = -1
        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def macd_histogram(df, fast=8, slow=17, signal=9):
        """MACD with histogram crossover"""
        df = df.copy()
        df['EMA_Fast'] = df['Close'].ewm(span=fast, adjust=False).mean()
        df['EMA_Slow'] = df['Close'].ewm(span=slow, adjust=False).mean()
        df['MACD'] = df['EMA_Fast'] - df['EMA_Slow']
        df['MACD_Signal'] = df['MACD'].ewm(span=signal, adjust=False).mean()
        df['Histogram'] = df['MACD'] - df['MACD_Signal']

        df['Signal'] = 0
        # Buy when histogram crosses above zero
        df.loc[(df['Histogram'] > 0) & (df['Histogram'].shift(1) <= 0), 'Signal'] = 1
        # Sell when histogram crosses below zero
        df.loc[(df['Histogram'] < 0) & (df['Histogram'].shift(1) >= 0), 'Signal'] = -1
        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def momentum_breakout(df, lookback=10, threshold=0.001):
        """Momentum breakout strategy"""
        df = df.copy()
        df['Momentum'] = df['Close'].pct_change(lookback)
        df['Volatility'] = df['Close'].pct_change().rolling(lookback).std()

        df['Signal'] = 0
        # Buy on positive momentum breakout
        df.loc[df['Momentum'] > threshold, 'Signal'] = 1
        # Sell on negative momentum
        df.loc[df['Momentum'] < -threshold, 'Signal'] = -1
        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def triple_ema(df, fast=5, medium=10, slow=20):
        """Triple EMA trend following"""
        df = df.copy()
        df['EMA1'] = df['Close'].ewm(span=fast, adjust=False).mean()
        df['EMA2'] = df['Close'].ewm(span=medium, adjust=False).mean()
        df['EMA3'] = df['Close'].ewm(span=slow, adjust=False).mean()

        df['Signal'] = 0
        # Strong uptrend: all EMAs aligned
        df.loc[(df['EMA1'] > df['EMA2']) & (df['EMA2'] > df['EMA3']), 'Signal'] = 1
        # Strong downtrend
        df.loc[(df['EMA1'] < df['EMA2']) & (df['EMA2'] < df['EMA3']), 'Signal'] = -1
        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def range_breakout(df, period=15):
        """High-Low range breakout"""
        df = df.copy()
        df['HighRange'] = df['High'].rolling(period).max()
        df['LowRange'] = df['Low'].rolling(period).min()
        df['Range'] = df['HighRange'] - df['LowRange']

        df['Signal'] = 0
        # Buy on high breakout
        df.loc[df['Close'] > df['HighRange'].shift(1), 'Signal'] = 1
        # Sell on low breakdown
        df.loc[df['Close'] < df['LowRange'].shift(1), 'Signal'] = -1
        df['Position'] = df['Signal'].diff()
        return df

    @staticmethod
    def stochastic_rsi(df, rsi_period=7, stoch_period=7, oversold=20, overbought=80):
        """Stochastic RSI"""
        df = df.copy()
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0).ewm(span=rsi_period, adjust=False).mean()
        loss = (-delta.where(delta < 0, 0)).ewm(span=rsi_period, adjust=False).mean()
        rs = gain / (loss + 0.0001)
        df['RSI'] = 100 - (100 / (1 + rs))

        # Stochastic of RSI
        df['RSI_Low'] = df['RSI'].rolling(stoch_period).min()
        df['RSI_High'] = df['RSI'].rolling(stoch_period).max()
        df['StochRSI'] = (df['RSI'] - df['RSI_Low']) / (df['RSI_High'] - df['RSI_Low'] + 0.0001) * 100

        df['Signal'] = 0
        df.loc[(df['StochRSI'] > oversold) & (df['StochRSI'].shift(1) <= oversold), 'Signal'] = 1
        df.loc[(df['StochRSI'] < overbought) & (df['StochRSI'].shift(1) >= overbought), 'Signal'] = -1
        df['Position'] = df['Signal'].diff()
        return df


class Backtester:
    def __init__(self, initial_capital=INITIAL_CAPITAL):
        self.initial_capital = initial_capital

    def run_backtest(self, df, strategy_name, sl_pct=0.01, tp_pct=0.02):
        """Run backtest with stop loss and take profit"""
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
            high = df['High'].iloc[i]
            low = df['Low'].iloc[i]

            # Check stop loss / take profit for open positions
            if position == 1:  # Long position
                sl_price = entry_price * (1 - sl_pct)
                tp_price = entry_price * (1 + tp_pct)

                if low <= sl_price:  # Stop loss hit
                    pnl = -sl_pct * capital * RISK_PER_TRADE * 10
                    capital += pnl
                    trades.append({'type': 'LONG', 'result': 'SL', 'pnl': pnl})
                    position = 0
                elif high >= tp_price:  # Take profit hit
                    pnl = tp_pct * capital * RISK_PER_TRADE * 10
                    capital += pnl
                    trades.append({'type': 'LONG', 'result': 'TP', 'pnl': pnl})
                    position = 0

            elif position == -1:  # Short position
                sl_price = entry_price * (1 + sl_pct)
                tp_price = entry_price * (1 - tp_pct)

                if high >= sl_price:  # Stop loss hit
                    pnl = -sl_pct * capital * RISK_PER_TRADE * 10
                    capital += pnl
                    trades.append({'type': 'SHORT', 'result': 'SL', 'pnl': pnl})
                    position = 0
                elif low <= tp_price:  # Take profit hit
                    pnl = tp_pct * capital * RISK_PER_TRADE * 10
                    capital += pnl
                    trades.append({'type': 'SHORT', 'result': 'TP', 'pnl': pnl})
                    position = 0

            # Entry signals (only if no position)
            if position == 0:
                if df['Position'].iloc[i] == 2:  # Buy signal
                    position = 1
                    entry_price = price
                elif df['Position'].iloc[i] == -2:  # Sell signal
                    position = -1
                    entry_price = price

            equity_curve.append(max(capital, 0))

        if len(trades) < 5:
            return None

        trades_df = pd.DataFrame(trades)
        winning = trades_df[trades_df['pnl'] > 0]
        losing = trades_df[trades_df['pnl'] < 0]

        total_return = ((capital - self.initial_capital) / self.initial_capital) * 100
        win_rate = len(winning) / len(trades) * 100

        profit_factor = 0
        if len(losing) > 0 and losing['pnl'].sum() != 0:
            profit_factor = abs(winning['pnl'].sum() / losing['pnl'].sum())

        equity_series = pd.Series(equity_curve)
        rolling_max = equity_series.cummax()
        drawdown = (equity_series - rolling_max) / (rolling_max + 0.0001) * 100
        max_drawdown = drawdown.min()

        return {
            'strategy': strategy_name,
            'final_capital': round(capital, 2),
            'total_return': round(total_return, 2),
            'total_trades': len(trades),
            'win_rate': round(win_rate, 2),
            'profit_factor': round(profit_factor, 2),
            'max_drawdown': round(max_drawdown, 2),
        }


async def main():
    print("=" * 80)
    print("OPTIMIZED DERIV SYNTHETIC INDICES BACKTESTING SYSTEM")
    print("=" * 80)
    print(f"\nConfiguration:")
    print(f"  - Initial Capital: ${INITIAL_CAPITAL}")
    print(f"  - Timeframe: 5 minutes")
    print(f"  - Risk per trade: {RISK_PER_TRADE * 100}%")
    print(f"  - Stop Loss: 1% | Take Profit: 2% (1:2 RR)")
    print()

    fetcher = DerivDataFetcher()
    strategies = OptimizedStrategies()
    backtester = Backtester()

    all_results = []

    for symbol_name, symbol_code in SYMBOLS.items():
        print(f"\n{'='*80}")
        print(f"Testing: {symbol_name} ({symbol_code})")
        print("=" * 80)

        df = await fetcher.fetch_candles(symbol_code, count=5000)

        if df is None or len(df) < 100:
            print(f"  Insufficient data, skipping...")
            continue

        print(f"  Loaded {len(df)} candles ({df.index[0].strftime('%Y-%m-%d')} to {df.index[-1].strftime('%Y-%m-%d')})")

        # Test all strategies with different parameter combinations
        strategy_tests = [
            # EMA Crossovers
            ('EMA Cross (5/13)', strategies.ema_crossover(df, 5, 13)),
            ('EMA Cross (8/21)', strategies.ema_crossover(df, 8, 21)),
            ('EMA Cross (3/8)', strategies.ema_crossover(df, 3, 8)),

            # RSI variations
            ('RSI (7, 25/75)', strategies.rsi_strategy(df, 7, 25, 75)),
            ('RSI (14, 30/70)', strategies.rsi_strategy(df, 14, 30, 70)),

            # Bollinger Bands
            ('BB (14, 1.5)', strategies.bollinger_mean_reversion(df, 14, 1.5)),
            ('BB (20, 2.0)', strategies.bollinger_mean_reversion(df, 20, 2.0)),

            # MACD variations
            ('MACD (8/17/9)', strategies.macd_histogram(df, 8, 17, 9)),
            ('MACD (5/13/6)', strategies.macd_histogram(df, 5, 13, 6)),

            # Momentum
            ('Momentum (10)', strategies.momentum_breakout(df, 10, 0.001)),
            ('Momentum (5)', strategies.momentum_breakout(df, 5, 0.0005)),

            # Triple EMA
            ('Triple EMA (5/10/20)', strategies.triple_ema(df, 5, 10, 20)),
            ('Triple EMA (3/7/15)', strategies.triple_ema(df, 3, 7, 15)),

            # Range Breakout
            ('Range Break (15)', strategies.range_breakout(df, 15)),
            ('Range Break (10)', strategies.range_breakout(df, 10)),

            # Stochastic RSI
            ('StochRSI (7/7)', strategies.stochastic_rsi(df, 7, 7, 20, 80)),
            ('StochRSI (14/14)', strategies.stochastic_rsi(df, 14, 14, 20, 80)),
        ]

        symbol_results = []
        for strategy_name, strategy_df in strategy_tests:
            result = backtester.run_backtest(strategy_df, strategy_name)
            if result:
                result['symbol'] = symbol_name
                symbol_results.append(result)
                all_results.append(result)

        if symbol_results:
            sorted_sym = sorted(symbol_results, key=lambda x: x['total_return'], reverse=True)[:5]
            print(f"\n  Top 5 Strategies for {symbol_name}:")
            table = [[r['strategy'], f"${r['final_capital']}", f"{r['total_return']}%",
                     r['total_trades'], f"{r['win_rate']}%", r['profit_factor']]
                    for r in sorted_sym]
            print(tabulate(table, headers=['Strategy', 'Final $', 'Return', 'Trades', 'Win%', 'PF'],
                          tablefmt='simple'))

    # Final Rankings
    print("\n" + "=" * 80)
    print("TOP 10 MOST PROFITABLE STRATEGIES OVERALL")
    print("=" * 80)

    if all_results:
        sorted_results = sorted(all_results, key=lambda x: x['total_return'], reverse=True)[:10]

        final_table = [[
            i+1,
            r['symbol'][:12],
            r['strategy'],
            f"${r['final_capital']}",
            f"{r['total_return']}%",
            r['total_trades'],
            f"{r['win_rate']}%",
            r['profit_factor'],
            f"{r['max_drawdown']}%"
        ] for i, r in enumerate(sorted_results)]

        print(tabulate(final_table,
                      headers=['#', 'Symbol', 'Strategy', 'Final $', 'Return', 'Trades', 'Win%', 'PF', 'MaxDD'],
                      tablefmt='grid'))

        # Best overall
        best = sorted_results[0]
        print("\n" + "=" * 80)
        print("WINNER: MOST PROFITABLE STRATEGY")
        print("=" * 80)
        print(f"""
    Symbol:         {best['symbol']}
    Strategy:       {best['strategy']}
    Final Capital:  ${best['final_capital']} (from $1000)
    Total Return:   {best['total_return']}%
    Total Trades:   {best['total_trades']}
    Win Rate:       {best['win_rate']}%
    Profit Factor:  {best['profit_factor']}
    Max Drawdown:   {best['max_drawdown']}%
        """)

        # Best risk-adjusted
        profitable = [r for r in all_results if r['total_return'] > 0 and r['profit_factor'] > 1.2]
        if profitable:
            risk_best = sorted(profitable, key=lambda x: x['profit_factor'], reverse=True)[0]
            print("=" * 80)
            print("BEST RISK-ADJUSTED (Highest Profit Factor > 1.2)")
            print("=" * 80)
            print(f"""
    Symbol:         {risk_best['symbol']}
    Strategy:       {risk_best['strategy']}
    Total Return:   {risk_best['total_return']}%
    Win Rate:       {risk_best['win_rate']}%
    Profit Factor:  {risk_best['profit_factor']}
    Max Drawdown:   {risk_best['max_drawdown']}%
            """)

    print("=" * 80)
    print("DISCLAIMER: Past performance does not guarantee future results.")
    print("Always use proper risk management. Test on demo before live trading.")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
