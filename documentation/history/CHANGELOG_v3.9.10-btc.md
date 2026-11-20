# Changelog — v3.9.10-btc

## Corrected

- Lifecycle evaluation now rejects missing timestamps and mixed naive/timezone-aware timestamp pairs instead of stripping timezone information.
- Future signal timestamps return `NOT_CLOSED` rather than being clipped to zero age and treated as current.
- Unsupported timeframes and invalid lifecycle thresholds now fail closed.
- Live qualification requires timezone-aware signal and evaluation timestamps.
- Live bid and ask must be finite, positive, and uncrossed before selecting an executable side price.
- Killzone evaluation normalizes aware timestamps to UTC and rejects naive timestamps.
- `SignalDedup` now uses its configured window instead of always using hard-coded 15-minute buckets.
- Deduplication windows must be positive integers and deduplication timestamps must be timezone-aware.
- Signal-filter confidence, grade, per-side limit, and dedup configuration are validated during construction.
- Non-finite/out-of-range confidence, R:R, and HTF-strength inputs are blocked before confidence recalibration.
- Strategy voting validates the minimum evidence-group count and ignores malformed, non-finite, or out-of-range confidence evidence.

## Validation

- 219 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- Randomized detector stress test: 11,144 outputs, 272 actionable events, zero actionable invariant failures.
- Python compilation, frontend JavaScript syntax, strict JSON, integrity verification, and prohibited execution-call scans passed.

## Scope

These changes improve temporal and score integrity. They do not prove that any strategy has a positive out-of-sample edge.
