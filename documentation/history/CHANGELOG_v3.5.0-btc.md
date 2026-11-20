# BTCUSD Super Agent Platform v3.5.0-btc

## Research-accounting and tamper-evidence upgrade

- Corrected database performance analytics so expired setups no longer dilute win rate, expectancy, strategy statistics, grade statistics, timeframe statistics, or the R-equity curve.
- Added explicit `resolved_records` alongside decided `total_trades`, preserving visibility of expirations without counting them as wins or losses.
- Added finite-number validation to the primary RiskManager for account, spread, setup geometry, R:R, broker tick values, and volume constraints; configured risk is bounded to 0–10%.
- Strengthened the research ledger's shared SQLite connection with a 10-second busy timeout and locks around summary, open-trade, and close operations.
- Upgraded audit events into a linked SHA-256 chain using `previous_event_hash`, with verification and tamper-location reporting. Existing unchained logs remain a valid legacy boundary.
- Added `integrity_check.py` and `VERIFY_BTCUSD_INTEGRITY.bat` to verify the release manifest, both SQLite databases, runtime JSON packets, and the audit chain without starting MT5.
- Added five v3.5 regression tests, bringing the suite to 129 tests.

## Boundary

Integrity verification proves file/record consistency, not strategy profitability. The platform remains research/shadow-only and has no automatic order execution path.
