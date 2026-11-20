# BTCUSD Super Agent Research v2.3.0-btc

## Added

- HMA21, HMA55, and VWMA20.
- UTC-session VWAP with distance and reclaim/loss events.
- MACD 12/26/9 line, signal, histogram, acceleration, zero-line event, and
  cross lifecycle.
- Wilder +DI, -DI, and ADX14 with trend-strength and acceleration state.
- Stochastic RSI K/D, zone, direction, and cross events.
- Bollinger Bands and Keltner Channels.
- BB/KC squeeze-on and squeeze-release state.
- Bandwidth and ATR percentile volatility regime.
- Multi-indicator vote and conflict-group counts.
- MACD + ADX Momentum Cross radar.
- BB/KC Squeeze Watch and Release radar.
- Session VWAP Momentum Shift radar.
- Stochastic RSI Re-entry radar.
- Expanded eight-timeframe Momentum Stack visualization.

## Safety

- Every indicator uses completed candles.
- No indicator is treated as a standalone trade approval.
- Squeeze, crossover, VWAP, and oscillator events require later price
  confirmation and all independent gates.
- No automatic order execution was added.