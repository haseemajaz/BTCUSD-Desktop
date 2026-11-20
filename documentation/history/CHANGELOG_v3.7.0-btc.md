# Changelog — v3.7.0-btc

## Trade simulation accuracy

- Replaced the web dashboard's five-bar-step legacy backtest path with the chronological event engine.
- Signals are evaluated at a completed bar and entered no earlier than the next bar open.
- Technical stop and target levels are preserved by default instead of being silently moved with a gap.
- Setups whose stop/entry/target geometry is stale at the next executable open are rejected and counted.
- Added optional historical spread-column support, maximum-spread rejection, per-trade entry/exit spreads, and estimated trading costs.
- The dashboard discloses that MT5 OHLC lacks historical spreads and therefore uses the current broker spread as a constant proxy.

## Validation and calibration

- Added embargo bars between walk-forward training and testing windows.
- Test folds receive past-only warmup context without scoring warmup-period decisions.
- Confidence-threshold selection requires a minimum training sample and maximizes the lower 95% block-bootstrap expectancy bound rather than raw in-sample expectancy.
- Calibration bins expose sample support; unsupported bins can be rejected.
- Added out-of-sample Brier score, log loss, expected calibration error, and reliability-bin reporting.

## Statistical reporting

- Fixed the legacy backtest analyzer so expired records do not affect win rate, expectancy, strategy rankings, drawdown, or total R.
- Added Wilson win-rate intervals, moving-block bootstrap expectancy intervals, minimum-sample flags, exit-reason counts, holding time, and cost totals.
- Replaced independent Bernoulli Monte Carlo with moving-block resampling of observed R sequences to preserve local win/loss streaks.
- Replaced UI labels “PROFITABLE,” “MARGINAL,” and “AVOID” with sample-qualified, non-promotional descriptions.

## Validation

- 145 automated tests passed; 1 Flask route-execution test was dependency-skipped in the audit sandbox.
- Python compilation, frontend JavaScript parsing, strict JSON, offline integrity, archive integrity, and no-execution scans passed.
