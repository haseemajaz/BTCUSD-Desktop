# Changelog — v3.9.9-btc

## Corrected

- MT5 initialization and shutdown now use process-wide reference counting protected by a reentrant lock.
- A backtest or secondary feed can no longer call `mt5.shutdown()` while the primary scanner still owns the shared terminal connection.
- Reconnection after terminal loss no longer drops and re-adds ownership incorrectly.
- Feed construction rejects blank symbols, boolean retry counts, and retry counts below one.
- Broker ticks require finite positive bid, ask, and timestamp values, with ask not below bid.
- Broker quote precision is bounded from zero through ten digits.
- OHLCV requests validate timeframe, bar count, and `closed_only` type before touching MT5.
- Returned OHLCV data must contain every required field, finite numeric values, a chronological unique timestamp index, positive prices, non-negative volume, and valid high/low candle geometry.
- Public-provider failure-isolation tests no longer rely on thread sleep timing and are deterministic under loaded test environments.

## Validation

- 213 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- Randomized detector stress test: 11,144 outputs, 272 actionable events, zero actionable invariant failures.
- Python compilation, five frontend JavaScript syntax checks, strict JSON, integrity verification, and prohibited execution-call scans passed.

## Scope

These fixes protect MT5 session continuity and input quality. They do not guarantee that broker history is complete, that spreads are historically accurate, or that demo/live fills will match bar-based research.
