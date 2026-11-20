# Advanced Momentum and Volatility Engine — v2.3

## Additional moving averages and mean value

- `HMA 21` and `HMA 55` provide a lower-lag directional comparison.
- `VWMA 20` weights the moving average by available broker volume.
- UTC-session VWAP resets each UTC day and records price position, ATR
  distance, and completed-candle reclaim or loss.

Broker volume may be tick volume rather than centralized Bitcoin volume, so it
must be interpreted as broker-specific context.

## MACD

The packet contains MACD 12/26/9 line, signal, histogram, histogram in ATR,
histogram acceleration, above/below-zero state, latest cross direction and age,
and zero-line reclaim/loss. A MACD cross requires DMI direction and ADX trend
strength before the dedicated radar family is published.

## ADX and DMI

Wilder-smoothed +DI, -DI, and ADX14 produce:

- bullish or bearish DMI direction;
- weak, trending, strong, or extreme trend strength;
- rising/falling state and three-bar ADX change.

ADX measures directional strength, not direction by itself.

## Stochastic RSI

The engine publishes K, D, overbought/oversold/mid zone, direction, and the
latest completed cross. A Stochastic RSI turn that opposes a complete EMA stack
is blocked or downgraded.

## Bollinger/Keltner volatility state

The engine records Bollinger bounds, band position, band-width percentile,
Keltner bounds, squeeze-on, squeeze-release, ATR percentile, and compression,
normal, or expansion regime. Squeeze candidates still require a completed
range-expansion close.

## Radar families

- `MACD + ADX MOMENTUM CROSS`
- `BB/KC SQUEEZE WATCH`
- `BB/KC SQUEEZE RELEASE`
- `SESSION VWAP MOMENTUM SHIFT`
- `STOCHASTIC RSI RE-ENTRY`

These remain pre-confirmation watchlist items. They cannot bypass candle,
structure, news, spread, voting, risk, portfolio, or lifecycle controls.