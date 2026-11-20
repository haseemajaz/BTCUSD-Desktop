# Changelog — v3.8.0-btc

## Live trade-logic correctness

- Stopped replacing detector-specific technical stops and targets with H1 ATR multiples on every timeframe.
- Replaced the absolute `ATR > 50` volatility rule with price-scale-invariant ATR ratio, ATR percentage, and rolling ATR percentile.
- Prevented HTF alignment and the correlated regime label from both receiving full score credit.
- Removed R:R as a win-probability bonus; R:R is now treated as payoff geometry and evaluated by the risk engine.
- Disabled the synthetic derived-context signal by default in both detector registries.
- Fixed that legacy context detector to use the historical bar timestamp instead of wall-clock time when explicitly enabled.

## Evidence and explainability

- Multi-timeframe confluence now caps correlated signals by independent evidence group.
- The web scanner now runs the same signal filter semantics as the research scanner.
- Each web signal exposes grade, ranking-score semantics, score components, setup ATR, and entry mode.
- Audit records now store `ranking_score`, explicit semantics, and the component breakdown instead of an ambiguous confidence field.
- Browser and desktop labels now state that heuristic rankings are not calibrated probabilities.

## Execution-aware risk

- Position sizing now budgets spread and optional slippage buffer in the stop distance.
- Approval separately checks raw R:R and cost-adjusted R:R.
- Advisory plans expose raw R:R, cost-adjusted R:R, spread bps, effective stop distance, and stop distance in setup ATR.
- Configurable minimum and maximum ATR stop-distance guards reject fragile or excessively wide geometry without rewriting the setup.

## Validation

- 154 automated tests passed; 1 Flask route-execution test was dependency-skipped in the audit sandbox.
- Strict resource-warning checks, Python compilation, frontend JavaScript parsing, offline integrity, archive integrity, and no-execution scans passed.
