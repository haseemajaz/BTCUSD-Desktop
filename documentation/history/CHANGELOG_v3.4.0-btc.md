# BTCUSD Super Agent Platform v3.4.0-btc

## Data correctness, portability, and observability

- Corrected the headline BTCUSD change metric. It now measures from the previous completed D1 close instead of the prior scanner tick; both interfaces label the reference explicitly.
- Fixed paper-trade resolution against MT5 bars. A timezone-naive fired timestamp could not be compared with the feed's timezone-aware UTC index, silently forcing fallback behavior.
- Added SQLite WAL mode, a 10-second busy timeout, foreign-key enforcement, and guaranteed connection cleanup during initialization for safer concurrent dashboard/scanner access.
- Made core scanner output, intelligence packets, radar, Fib/FVG, SMC, momentum, audit, risk, ledger, public-cache, and AI-export paths resolve from the installed project directory rather than the caller's working directory.
- Bounded every public market-data HTTP response to 2 MB, including streamed responses without Content-Length.
- Guaranteed MT5 backtest feed shutdown with `finally` and removed an unnecessary second MT5 connection.
- Persistence failures are no longer swallowed silently in the integrated scanner; the dashboard diagnostics state records the database error and the console reports it.
- Added centralized defensive sanitization of signal strings before legacy dashboard HTML rendering.
- Added eight v3.4 regression tests, bringing the suite to 124 tests.

## Boundary

This remains BTCUSD research/shadow software. No automatic order path was added, and no feature or test demonstrates profitability.
