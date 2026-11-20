# Changelog — v3.9.15-btc

## Corrected

- Event-backtest integer fields reject booleans, and overlap/same-bar policies must be actual booleans.
- Optional test-start boundaries must be timezone-aware datetimes.
- Moving-block bootstrap rejects boolean simulation counts and any malformed or non-finite historical R instead of silently dropping bad trades.
- Chronological fold geometry rejects booleans; walk-forward confidence candidates must remain between zero and 100.
- Walk-forward sample-count settings reject booleans.
- Forward-demo audit JSONL validates each row and requires unique non-empty signal hashes.
- Demo outcomes require unique hashes, finite numeric R, and valid completed BUY/SELL sides; flat `0R` outcomes are retained.
- Forward-demo reports publish through atomic strict-JSON writes.
- FVG zone tracking validates positive integer expiry, timezone-aware evaluation time, and finite positive zone geometry.
- Zone-state and event files use the shared atomic strict-JSON writer.
- Health monitoring validates tick and candle metadata and bounds the error counter.
- Drift configuration rejects boolean sample limits and invalid strategy names quarantine immediately.

## Validation

- 256 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- The detector harness produced 10,904 outputs and 272 actionable events with zero invariant failures.
- Python compilation, five frontend JavaScript checks, strict JSON, integrity verification, and prohibited execution-call scans passed.
- The revised 59-page handbook was rendered and visually inspected.

## Scope

These controls improve research-statistics and reporting integrity. They do not establish profitability or remove selection bias from repeatedly inspecting the same historical data.