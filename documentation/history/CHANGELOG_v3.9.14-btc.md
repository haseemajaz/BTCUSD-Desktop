# Changelog — v3.9.14-btc

## Corrected

- Legacy setup persistence validates grade and confluence-count metadata in addition to directional geometry and confidence.
- Legacy signal persistence validates side/direction agreement, timeframe, finite confidence, and coherent stop/target geometry, and recomputes R:R from stored levels.
- Legacy setup deduplication rejects invalid entry, direction, timeframe, and window inputs.
- Retained live ticks record the observed executable stop-gap price and realized R instead of fixing every stop loss at exactly `-1R`.
- Historical bars detect stop gaps at the executable bar open and record losses beyond `-1R`; target gaps remain conservatively capped at the planned target.
- Completed legacy outcomes must contain finite timestamps, confidence, and R with status-consistent signs before analytics are published.
- Research-ledger signal context uses strict JSON and rejects non-finite values.
- Approved paper-trade plans require finite positive sizing and coherent geometry before persistence.
- Candle persistence rejects non-finite or negative volume.
- Daily risk state uses a process-wide reentrant lock, reloads persisted state immediately before anchor use, and rejects future-dated state instead of resetting limits.

## Validation

- 249 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- The detector harness produced 10,904 outputs and 272 actionable events with zero invariant failures.
- Python compilation, five frontend JavaScript syntax checks, strict JSON, integrity verification, and prohibited execution-call scans passed.
- The revised 58-page handbook was rendered and visually inspected.

## Scope

These changes improve accounting and persisted risk integrity. They do not establish profitability or reproduce real broker slippage, latency, partial fills, or queue behavior.