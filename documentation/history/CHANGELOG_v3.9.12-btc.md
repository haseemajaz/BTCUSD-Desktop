# Changelog — v3.9.12-btc

## Corrected

- OHLC quality inspection now identifies non-finite price rows instead of allowing NaN or Infinity to evade comparison-based checks.
- Empty datasets, non-positive prices, off-grid intervals, duplicate normalized columns, and missing timestamps fail the data-quality gate.
- Event simulation rejects zero or negative OHLC prices before detector or execution logic runs.
- Snapshot CSV and manifest publication use flush, fsync, and atomic replacement.
- Snapshot manifests are bound to their schema version, timeframe, canonical filename, and valid SHA-256 digest; unsafe or mismatched metadata is rejected.
- Loaded snapshots are quality-checked again after checksum verification.
- Research CLI runs validate every supplied timeframe before simulation and publish results through atomic strict-JSON writes.
- News-calendar CSV rows must include explicit timezone information rather than silently treating naive times as UTC.
- News-gate filter configuration and evaluation timestamps are validated.
- Regime routing rejects malformed or unknown regime names, pattern types, and grades instead of treating them as permissive neutral state.

## Validation

- 234 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- Randomized detector stress test: 10,904 outputs, 272 actionable events, zero actionable invariant failures.
- Python compilation, five frontend JavaScript syntax checks, strict JSON, integrity verification, and prohibited execution-call scans passed.
- The revised 56-page handbook was rendered and visually inspected.

## Scope

These changes protect research inputs and routing decisions. They do not establish profitability or replace broker-specific historical bid/ask data, latency records, or demo-forward fills.