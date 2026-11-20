# Trade Logic Research and Validation Guide — v3.8

## Research principles applied

### Treat strategy search as multiple testing

The Deflated Sharpe Ratio literature explains that selection across many trials and non-normal returns can inflate an apparently strong Sharpe ratio. The Probability of Backtest Overfitting framework similarly evaluates whether the selected backtest is likely to degrade out of sample. v3.7 therefore reports candidate counts, applies chronological folds and an embargo, requires minimum samples, and selects on a conservative expectancy bound rather than the largest raw mean.

- Bailey & López de Prado, *The Deflated Sharpe Ratio*: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551
- Bailey, Borwein, López de Prado & Zhu, *The Probability of Backtest Overfitting*: https://papers.ssrn.com/sol3/Papers.cfm?abstract_id=2326253

This release does not claim full DSR or PBO estimation. Those require a carefully defined universe of all attempted configurations, not only the winner.

### A confidence score is not automatically a probability

Calibration research distinguishes ranking quality from probability reliability. v3.7 records bin support and evaluates out-of-sample probabilities with Brier score, log loss, expected calibration error, and reliability bins. Sparse bins can be blocked.

- Niculescu-Mizil & Caruana, *Predicting Good Probabilities with Supervised Learning*: https://doi.org/10.1145/1102351.1102430
- Gneiting et al., *Stable reliability diagrams for probabilistic classifiers*: https://www.pnas.org/doi/10.1073/pnas.2016191118

### Microstructure features must be point-in-time and horizon matched

Research suggests that order-flow imbalance can contain information, but effects vary through time and by forecast horizon. Snapshot order-book imbalance must not be treated as a universal directional trigger, and current public snapshots cannot be inserted retrospectively into an OHLC backtest.

- *Nowcasting bitcoin’s crash risk with order imbalance*: https://pmc.ncbi.nlm.nih.gov/articles/PMC10040314

The platform therefore keeps public order-book, funding, basis, and open-interest data as contextual evidence unless timestamped historical snapshots are available.

## Detailed trade lifecycle

1. **Completed-bar decision:** calculate features only through the current closed candle.
2. **Independent evidence:** require distinct evidence groups rather than counting correlated indicators multiple times.
3. **Regime and freshness:** reject a setup that conflicts with configured regime routing or is no longer near its technical level.
4. **Next executable entry:** enter no earlier than the next bar open and apply the applicable spread and slippage assumptions.
5. **Preserve the thesis:** retain the original invalidation and target. Reject stale geometry after a gap; do not silently move the levels.
6. **Conservative ambiguity:** when one OHLC bar touches stop and target, record the stop first unless higher-resolution data proves otherwise.
7. **Cost-adjusted outcome:** include entry/exit spread, slippage, commission, and the actual next-open risk denominator.
8. **Chronological evaluation:** train and calibrate only on prior completed outcomes, add an embargo, and score the following unseen block.
9. **Uncertainty disclosure:** report confidence intervals, sample sufficiency, rejected setups, exit reasons, and calibration quality.
10. **Promotion gate:** do not promote a family until it remains positive after costs across multiple folds, regimes, directions, sessions, and a final untouched holdout.

## Recommended next data upgrades

- Capture broker bid/ask snapshots or bar-level spread history in price units.
- Persist every public-data snapshot with its original source timestamp and availability timestamp.
- Record actual demo fills, requested price, filled price, latency, spread, commission, and funding.
- Evaluate detector families separately before combining them; preserve a registry of every attempted configuration for selection-bias analysis.
- Add a final untouched holdout period and do not use it for threshold, detector, or risk-rule decisions.

No technical rule, research paper, or backtest guarantees profitable trading.

## v3.8 execution and scoring refinements

### Preserve technical invalidation across timeframes

A lower-timeframe structure stop should not be replaced with an H1 ATR distance merely because H1 defines the broad regime. v3.8 keeps detector-specific stops and targets intact, records the setup-timeframe ATR when available, and asks the risk engine to reject pathologically tight or wide stops rather than silently moving them.

### Model costs before approving R:R and size

The risk engine now reports raw R:R separately from cost-adjusted R:R. Spread and configured slippage buffer increase the loss distance and reduce the achievable reward before approval and position sizing. Research on real implementation costs finds that models calibrated to realized trading costs can differ materially from simplified literature assumptions:

- Frazzini, Israel & Moskowitz, *Trading Costs*: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3229719
- Hudson & Urquhart, *Technical Analysis and Cryptocurrencies*: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3387950

### Do not equate detector agreement with independent evidence

EMA, MACD, RSI, candle direction, and many structure labels can all be transformations of the same OHLC history. v3.8 caps each evidence group and requires multiple independent groups rather than increasing conviction merely because more correlated detectors fired.

### Make OHLC execution ambiguity explicit

An OHLC bar cannot reveal the intrabar path or prove whether a resting limit order filled before an adverse move. Limit-order fill assumptions can create selection effects, and a filled limit order may exhibit adverse subsequent drift. The platform therefore retains conservative stop-first ambiguity handling and does not claim queue-aware fills:

- *When Backtests Guess: How Trading Platforms Silently Resolve Ambiguous OHLC Bars*: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6240638
- *The Negative Drift of a Limit Order Fill*: https://arxiv.org/abs/2407.16527

### Scale volatility, not price units

Hard-coded absolute ATR thresholds do not transfer across Bitcoin price levels or timeframes. v3.8 classifies volatility using ATR ratio and historical ATR percentile, while exposing ATR as a percentage of price. Volatility-scaling research likewise sizes exposure inversely to estimated volatility rather than treating nominal price movement as stable:

- *Constructing Time-Series Momentum Portfolios with Deep Multi-Task Learning*: https://arxiv.org/abs/2306.13661

These references guide validation design; they do not prove that any included BTCUSD rule has a live edge.
