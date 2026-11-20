# Changelog — v3.9.5-btc

## Corrected

- Event backtests now reject empty, non-numeric, NaN/Infinity, and impossible OHLC candles before analysis.
- Non-finite confidence and invalid calibrated probabilities can no longer pass threshold comparisons.
- Event-backtest configuration now validates warmup, holding period, costs, sizing, price basis, level policy, spread limits, and calibration thresholds.
- Moving-block bootstrap now rejects zero/negative simulations, invalid horizons, non-finite balances or risk, and invalid block sizes.
- Statistical summaries reject non-finite R results and probabilities outside `[0,1]`.
- The legacy analyzer now reports no-loss profit factor as unavailable rather than dividing by an artificial `0.01` loss.
- Drift monitoring now uses the shared ledger lock and quarantines invalid configuration or non-finite stored outcomes.
- Portfolio controls now fail closed on non-finite stored exposure/P&L and malformed or timezone-naive loss timestamps.
- Calibration now validates strictly increasing finite bins, coherent beta priors, finite rows, binary outcomes, finite predictions, and positive reliability-bin counts.
- Walk-forward fold generation now rejects invalid or negative step geometry, preventing malformed folds and possible non-terminating loops.

## Validation

- 193 automated tests passed; one optional Flask route execution test was dependency-skipped.
- Randomized detector stress test: 10,894 outputs, 272 actionable events, zero actionable invariant failures.
- Python compilation, five frontend JavaScript syntax checks, strict JSON, integrity verification, and prohibited execution-call scans passed.

## Scope

The platform remains research and shadow-only. Input validation improves analytical trustworthiness but does not establish trading profitability.
