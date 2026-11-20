# BTCUSD Super Agent Platform v3.1.0-btc

## Reliability and chart-core hardening

- Precomputes EMA, SMA, Bollinger, VWAP, RSI, and MACD from the complete closed-candle history before slicing the visible viewport. EMA200 and slow indicators no longer restart when the user zooms.
- Anchors every drawing to the source candle timestamp and price, so trend lines, rectangles, Fibonacci drawings, and horizontal levels remain attached while panning, zooming, replaying, or refreshing.
- Preserves replay state, replay percentage, pan offset, and viewport on the 12-second background refresh. Explicit timeframe changes still reset to a safe live view.
- Isolates optional API failures. Candles continue to load if radar, Fib/FVG, SMC, MA/RSI, or candle-matrix endpoints are temporarily unavailable.
- Uses animation-frame scheduling for pointer redraws and cached indicator arrays for smoother interaction.
- Replaces row-by-row pandas iteration in the chart cache with tuple serialization for lower deep-history overhead.
- Adds contract regressions for full-history calculations, timestamp anchors, safe API loading, and refresh preservation.

## Safety boundary

BTCUSD research/shadow mode only. This release does not place orders, predict profitability, or remove broker-specific validation requirements.
