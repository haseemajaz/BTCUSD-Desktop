# BTCUSD Super Agent Research v1.2.0-btc

## Resilient no-key public-data mode

- Added optional no-key public REST adapters for Coinbase, Kraken, Binance,
  Bybit, OKX, Deribit, and Hyperliquid.
- Providers are polled concurrently in a daemon service and cannot block the
  MT5 scan loop.
- Added per-provider timeout isolation, exponential retry backoff, jitter,
  freshness labels, cached state, and a self-restarting poller watchdog.
- Public feeds are confirmation-only. Missing, stale, blocked, malformed, or
  rate-limited sources never reject an MT5 signal and never stop the scanner.
- The broker MT5 price remains authoritative for spread, entry geometry, sizing,
  paper outcomes, and lifecycle checks.
- Added median spot reference, broker-deviation context, median funding, median
  perpetual basis, normalized known-venue OI, and locally accumulated 24h OI
  change after sufficient history exists.
- Manual/verified CSV context takes precedence; public data fills only missing
  fields.
- Initial MT5 connection failure now enters retry mode instead of exiting.
- Added `CHECK_PUBLIC_DATA.bat`, `START_ALWAYS_ON.bat`, local cache/history,
  `--no-public-data`, and `--public-data-timeout`.
- Added provider parser, failure isolation, outlier median, disabled-mode, and
  merge-precedence tests.
