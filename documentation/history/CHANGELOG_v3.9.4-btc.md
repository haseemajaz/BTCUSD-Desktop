# Changelog — v3.9.4-btc

## Corrected

- Excluded `EXPIRED` research setups from weekly portfolio loss, drift detection, trade-ledger win rate, expectancy, and R statistics. Only economic outcomes (`WIN` and `LOSS`) now affect those measures.
- Risk configuration now rejects non-finite, non-positive, inconsistent, or empty safety settings instead of allowing NaN comparisons to bypass controls.
- Corrupt or non-finite persisted daily-risk state now fails closed and blocks new plans rather than silently resetting the loss anchor.
- Portfolio-risk evaluation validates plan risk, timestamps, limits, and count thresholds before applying safeguards.
- Portfolio snapshots now use the research ledger's shared lock to prevent mixed reads during concurrent writes.
- Legacy backtests now disconnect MT5 in a `finally` block, including detector, persistence, and reporting failures.

## Validation

- 183 automated tests passed; one optional Flask route execution test was dependency-skipped.
- Randomized detector stress test: 10,894 outputs, 272 actionable events, zero actionable invariant failures.
- Python compilation, frontend JavaScript syntax, strict JSON, integrity verification, and prohibited execution-call scans passed.

## Scope

The platform remains research and shadow-only. These corrections improve defensive control behavior and analytical validity; they do not establish profitability.
