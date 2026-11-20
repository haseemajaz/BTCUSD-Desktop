# Changelog — v3.9.13-btc

## Corrected

- Event research requires a timezone-aware `DatetimeIndex` with no missing timestamps instead of accepting ambiguous or non-time indices.
- Multi-timeframe configuration validates every timeframe, requires the base timeframe in the scan set, and validates confidence, grade, and experimental-mode settings before execution.
- Base histories are normalized before multi-timeframe close alignment.
- Candle feature extraction rejects missing, non-finite, non-positive, or impossible OHLC geometry.
- Candle-matrix frames with malformed OHLC are excluded from coverage rather than emitting NaN scores.
- Candle gating blocks unsupported directions, non-finite aggregate scores, and invalid per-timeframe scores.
- Bitcoin derivatives and options context loaders ignore timezone-naive rows rather than silently assuming UTC.
- Context evaluation requires an actual timezone-aware datetime.
- Intelligence synthesis discards invalid OHLC frames and non-finite or out-of-range pattern confidence.
- Invalid volume data is neutralized instead of crashing intelligence generation or publishing NaN.
- Portfolio count limits reject booleans and malformed evaluation times fail closed.
- Alert cooldowns must be finite and positive, use a monotonic clock, and protect shared deduplication state with a reentrant lock.

## Validation

- 243 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- Python compilation, five frontend JavaScript syntax checks, strict JSON, integrity verification, and prohibited execution-call scans passed.
- The randomized detector harness completed with zero actionable invariant failures.
- The revised 57-page handbook was rendered and visually inspected.

## Scope

These controls improve chronology, evidence, and optional-context integrity. They do not demonstrate profitability or substitute for broker-specific bid/ask history and demo-forward fills.