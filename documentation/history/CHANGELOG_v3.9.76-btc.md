# v3.9.76-btc

## v3.9.76 — Request consistency and confluence repairs

Fixes request-local publication-transition races across generated packet reads, chart-cache responses, regime/confluence calculations and export validation, plus an inherited offline confluence import failure. Live confluence on the backtest page now clears on HTTP/network/schema/unavailable failures, expires locally, avoids overlapping polls and recovers only with valid eligible responses. Algorithms and risk controls are unchanged.

**Checks:** 2,274 automated tests (25 new), 83 actual-page browser scenarios, no final failures/errors/skips/ResourceWarnings. All 112 prior test files unchanged. See `V3.9.76_REQUEST_CONSISTENCY_AUDIT.md` and `BUILD_VALIDATION.md`.

This is request-local validation, not a new cross-file/Desktop transaction. Native Windows/MT5 demo acceptance remains required before enhancements. Back up the installation, stop processes and extract the full ZIP separately, including `publication_guard.js`. Regime/confluence responses gain additive readiness fields; external clients should use documented timeframe keys.

