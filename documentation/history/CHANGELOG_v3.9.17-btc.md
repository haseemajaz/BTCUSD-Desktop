# Changelog — v3.9.17-btc

## Corrected

- Radar histories must use supported timeframes with chronological, finite, positive, coherent, on-grid OHLC data.
- Radar candidate limits reject booleans and values outside one through 100.
- Candle-matrix coverage, consensus score, bias, and frame metadata are validated before watchlist construction.
- BUY candidates require `stop < trigger < target`; SELL candidates require `target < trigger < stop`.
- Non-finite, non-positive, wrong-side, or otherwise malformed candidates are discarded instead of receiving an absolute-value R:R.
- Candidate-specific candle blockers no longer leak into unrelated breakout or opposite-side squeeze candidates.
- Candidate blocker lists are normalized and deduplicated.
- Radar, intelligence, candle-matrix, Fib/FVG, SMC, MA/RSI, and Fib/FVG research writers now use shared collision-safe atomic strict-JSON publication.
- Packet publication failures are visible to scanner/server health handling instead of being silently ignored.
- Concurrent packet writers use unique temporary files and cannot overwrite one another's in-progress state.

## Validation

- 271 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- The detector harness produced 10,894 outputs and 272 actionable events with zero invariant failures.
- Python compilation, five frontend JavaScript checks, strict JSON, integrity verification, and prohibited execution-call scans passed.
- The revised 61-page handbook was rendered and visually inspected.

## Scope

Radar records remain pre-confirmation watchlist hypotheses. These controls prevent malformed geometry and publication state from appearing authoritative, but they do not establish trade quality, execution performance, or profitability.
