# BTCUSD Super Agent Research v3.0.0-btc

Major integrated-platform release: BTCUSD Super Agent plus BTCUSD Chart Studio.

## BTCUSD Chart Studio

- Added a responsive, dependency-free TradingView-style BTCUSD workstation at `/terminal` and `/btcusd-terminal`.
- Added MT5-backed M1/M5/M15/M30/H1/H4/D1/W1 candlesticks with crosshair, pan, zoom, OHLC readout, price/volume scales, and 500-bar history.
- Added EMA ribbon, SMA20, Bollinger Bands, UTC session VWAP, RSI14, MACD, and volume controls.
- Added trend-line, horizontal-line, rectangle, and Fibonacci drawing tools with undo, clear, and local save/restore.
- Added replay controls, PNG chart export, browser-local BTCUSD price alerts, dark/light theme, and responsive side panels.
- Added Super Agent overlays for qualified OTE, FVG/IFVG, SMC blocks, and radar triggers.
- Added timeframe analysis, upcoming radar, and price-delivery panels.

## Integration and delivery

- Added a dedicated deep-candle API and cache without expanding the existing dashboard state payload.
- The deep cache serializes a timeframe only when a new closed candle appears.
- Added Chart Studio buttons to the main Super Agent dashboard and Opportunity Radar.
- Added browser, desktop app-mode, and combined-platform Windows launchers.
- Audited user-facing labels for BTCUSD-only terminology; no XAUUSD/Gold-market labels remain in the interface.

## Safety

- BTCUSD only.
- Closed candles only for chart history and research overlays.
- No automatic or manual live-order transmission was added.
- Radar, drawings, indicators, alerts, and replay remain research tools rather than trade approvals.
