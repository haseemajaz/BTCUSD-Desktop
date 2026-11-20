# BTCUSD Super Agent Platform v3.3.0-btc

## Deep runtime and data-integrity hardening

- Added finite-number, broker-volume, stop-distance, and 0–10% risk validation to the advisory position-size API.
- Position sizing now floors to the broker step conservatively and cannot silently exceed the requested cash-risk budget because of floating-point step rounding.
- Added same-origin protection for browser-triggered API mutations, blocking cross-site POST requests while retaining local CLI use and explicitly configured CORS origins.
- Made HTML and analysis-file loading independent of the process working directory.
- Backtest result writes and database JSON exports are now atomic, flushed, strict-JSON writes; interrupted writes cannot replace the last valid result and NaN/Infinity are rejected.
- Database clear now creates a JSON backup first and transactionally clears setups, all signals, and ticks. The previous implementation left `all_signals` behind.
- Centralized the active runtime version and aligned the dashboard, radar, Chart Studio, scanner, installer, and documentation labels.
- Added six regression tests covering risk validation, conservative sizing, atomic-write recovery, path portability, cross-origin rejection, and complete database clearing.

## Boundary

The platform remains research/shadow software. It does not place orders and does not establish or guarantee a trading edge.
