# BTCUSD Super Agent Platform v3.2.0-btc

## Research-integrity hardening

- Historical replay now locks to an exact completed-candle timestamp instead of a moving percentage of the live dataset.
- Current radar candidates, Fib/OTE, FVG/IFVG, SMC blocks, and delivery-zone lists are hidden during replay to prevent look-ahead contamination.
- Replay analysis explicitly displays `HISTORICAL REPLAY`, the historical RSI value, and a no-look-ahead notice.

## Runtime reliability

- Timeframe requests receive sequence IDs and AbortController cancellation; a late response can no longer overwrite a newer timeframe.
- Each terminal load has an eight-second timeout and uses no-store requests.
- A temporary candle/API outage preserves the last valid chart and analysis packets instead of blanking the workstation.
- Last-bar OHLCV is included in chart-cache signatures and frontend change detection so broker corrections refresh indicators.
- Empty-chart pointer events are safely ignored.
- Dashboard, radar, and terminal polling stop while hidden and cannot overlap an active request.

## Workspace and browser safety

- Corrupt local-storage JSON is removed without stopping Chart Studio startup.
- Saved timeframes, indicator flags, alerts, and drawing objects are validated and bounded.
- API-provided radar and zone labels are HTML-escaped before insertion.
- Dynamic APIs return no-store headers, framing is restricted to same origin, and MIME sniffing is disabled.
- The server binds to localhost by default. Remote/LAN binding and CORS require explicit environment configuration.
- Database history deletion requires a deliberate JSON confirmation phrase; signal history queries are bounded to 1,000 rows and validated to BTCUSD timeframes.

## Validation

- 110 automated tests passed, plus Python and JavaScript syntax checks.
- A 500-bar Chromium mock verified full-history EMA200, corrupt-storage recovery, exact 250-bar replay cutoff, and hidden current-context overlays.

BTCUSD research/shadow mode only. No automatic order execution or profitability claim.
