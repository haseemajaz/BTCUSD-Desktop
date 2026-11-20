# BTCUSD Super Agent Research v2.3.1-btc

Maintenance, correctness, and performance-safety release. No automatic order execution was added.

## Correctness fixes

- Flat OHLC series now produce neutral RSI (50) rather than a false oversold reading.
- MACD, DMI, HMA, and Stochastic RSI now expose explicit neutral tie states instead of defaulting bearish.
- SMC swing detection requires strict confirmed local extrema, preventing plateau candles from being labelled as simultaneous highs and lows.
- Equal highs/lows no longer become false LH/LL bearish structure.
- Fibonacci legs now carry a qualification flag and minimum range requirement; zero-range or undersized legs cannot produce OTE, Fib clusters, or multi-timeframe Fib radar ideas.
- Liquidity pools and support/resistance pivots now reject flat plateaus.
- Radar suppresses directional candidates when the retained sample has no meaningful price variation.
- Session VWAP is UTC-normalized and explicitly intraday-only; D1/W1 can no longer emit meaningless session reclaim/loss events.
- MT5 ticks and OHLC indexes are now timezone-aware UTC.

## Reliability and efficiency

- Core JSON artifacts reject NaN and Infinity instead of writing browser-incompatible JSON.
- Degenerate markets are rejected before candidate enrichment, reducing needless ranking and dashboard payload work.
- HMA weighted averages now use vectorized NumPy convolution, and repeated Fib pivot slices use NumPy arrays.
- Median synthetic 8-timeframe × 500-bar pipeline time improved from about 4.13 s to 2.58 s in the audit environment.
- Five regression tests cover flat-market neutrality, strict SMC pivots, Fib qualification, intraday VWAP scope, and radar suppression.

## Validation

- 101 automated tests passed.
- Python syntax compilation passed.
- Strict JSON serialization passed on flat, trending, random, and zero-volume synthetic data.
- Research/shadow mode and all existing closed-candle, risk, news, spread, portfolio, and lifecycle gates remain intact.
