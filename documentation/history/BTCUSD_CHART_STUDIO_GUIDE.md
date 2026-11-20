# BTCUSD Chart Studio — v3.2.0-btc

BTCUSD Chart Studio is the integrated TradingView-style research workstation for BTCUSD Super Agent. It is deliberately BTCUSD-only, reads the same broker-native MT5 closed candles as the scanner, and never sends an order to MT5.

## Access

- From the Super Agent dashboard, select **BTCUSD Chart Studio**.
- From Opportunity Radar, select **Open BTCUSD Chart Studio**.
- Browser: `http://localhost:5000/terminal`
- Windows app-style window: `OPEN_BTCUSD_CHART_STUDIO_DESKTOP.bat`
- Start the complete bundled platform: `START_BTCUSD_PLATFORM.bat`

The desktop launcher uses Microsoft Edge or Google Chrome app mode when available. The browser route remains available simultaneously.

## Charting features

- BTCUSD M1, M5, M15, M30, H1, H4, D1, and W1 closed-candle charts
- Up to 500 cached MT5 bars per timeframe through `/api/terminal/candles`
- Mouse-wheel zoom, drag pan, crosshair, OHLC inspection, responsive price scale, and volume
- EMA 8/21/50/200, SMA20, Bollinger Bands, UTC session VWAP, RSI14, and MACD
- User trend lines, horizontal levels, rectangles, and Fibonacci retracements
- Undo, clear, local workspace save/restore, dark/light theme, and PNG export
- Closed-candle replay slider with bar-by-bar stepping
- Browser-local BTCUSD price alerts

## Super Agent overlays

The chart can render the same deterministic research packets as the scanner:

- Fibonacci OTE zones and qualified Fib context
- active original and inverse FVGs
- nearest SMC order/breaker block
- radar trigger levels
- candle bias, SMC structure, momentum bias, RSI, ATR, and volatility regime
- timeframe-filtered radar candidates and nearest delivery zones

## Data and performance model

The normal dashboard continues to receive its compact 120-bar chart payload. Chart Studio uses a separate deep-history cache so opening the workstation does not make every `/api/state` poll significantly larger. The deep cache is rebuilt only when a timeframe receives a new completed candle, not on every live tick.

## Safety boundary

Chart Studio is visualization and research software. Drawings, alerts, replay, radar cards, and indicator states cannot place live orders. Every potential setup remains conditional on completed-candle confirmation and the Super Agent's independent spread, news, lifecycle, risk, and portfolio gates.

## v3.2 integrity controls

- Historical replay uses an exact closed-candle timestamp and hides current radar, Fib/FVG, SMC, and delivery-zone packets so the replay view cannot leak present-day context.
- Only the latest timeframe request may update the screen; older responses are cancelled and ignored.
- An eight-second API timeout keeps the last valid chart and labels the feed as cached instead of blanking the workspace.
- Invalid browser-local JSON is discarded safely, saved drawings are validated, and the workspace is limited to 500 objects.
- The server binds to `127.0.0.1` by default. Advanced operators may set `BTCUSD_BIND_HOST` and `BTCUSD_PORT`; cross-origin access remains disabled unless `BTCUSD_CORS_ORIGIN` is explicitly configured.
