# v3.9.80-btc

## v3.9.80 — Stored analytics display and validation

Restores the existing stored grade/timeframe/recent-trade dashboard panels, displays all eight already-supported timeframes, clears stale breakdowns on refresh, and rejects malformed displayed metrics instead of inventing zeros. Validated numbers and escaped text remain distinct; genuine zero and null profit-factor N/A remain supported. Trading and database calculations are unchanged.

**Checks:** 2,362 tests (20 new methods), 199 actual-page browser scenarios; no final failures/errors/skips/captured warnings. One isolated fixture adds renderer stubs; all previous test assertions/method ASTs are preserved. See `V3.9.80_STORED_ANALYTICS_AUDIT.md` for evidence and limits.

Native Windows/MT5/BTCUSDm demo acceptance remains required before enhancements. Stop processes, back up and extract the full ZIP separately. No runtime-data migration or global bug-free/live-trading certification.

