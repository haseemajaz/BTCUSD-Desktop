# Review of the uploaded BTCUSD agents

## Verdict

**Best base: `btcusd_scanner_v4`.**

It is the strongest starting point because it adds the most useful controls to
the simpler scanner architecture: higher-timeframe bias, regime-aware stops,
session awareness, confidence recalibration, pattern ranking, and signal
deduplication. It is also easier to test and maintain than the 8,864-line v18
terminal.

This does **not** mean v4 is proven profitable. Its saved base result is 3,246
trades, 38.7% wins, profit factor 1.46, and 118.41R maximum drawdown. The
claimed v4 improvement comes from filtering a retrospective subset of only 100
labelled trades: 55 passed, 50.9% won, and simulated profit factor was 2.18.
That subset used known regime information and is not an out-of-sample test.

## Version comparison

| Candidate | Strengths | Main concerns | Decision |
|---|---|---|---|
| Scanner v4 | Clean scanner flow; HTF/regime/session gates; ranking and dedup; offline validator | Retrospective filter validation; stale README; no original tests; no broker-aware sizing | **Use as base** |
| Terminal v18 | Richest UI and analysis; multi-timeframe TA; news context; trade journal; multiple LLM providers | 8,864-line monolith; LLM decisions are nondeterministic; difficult to test; no saved comparable performance proof | Keep as UI/research reference |
| v4 IF micro | Adds sizing and structure targets | Hard-coded account/broker assumptions; minimum-lot rounding can exceed risk budget | Reimplement sizing safely |
| v3.7 family | More pattern and verdict logic in some copies | Saved run: 163 trades, 9.8% wins, PF 0.40; many conflicting copies and mislabeled versions | Do not use as base |
| Earlier scanners | Simpler and easier to inspect | Fewer quality gates and much duplication | Superseded |
| Pine versions | Useful independent chart prototypes | Different runtime and semantics; unsafe to combine mechanically with Python | Validate separately |

## What was merged

- v4 scanner and deterministic pattern engine
- v4 signal filter and multi-timeframe confluence
- v4 dashboard, alerts, database, and backtest utilities
- a new broker-aware risk manager derived from the intent of the IF-micro
  branch, but using MT5 tick value, tick size, and volume constraints
- hard blocks for invalid stop/target geometry, low R:R, wide spread, low
  grade, daily equity loss, missing symbol specs, and minimum-lot over-risk
- unit tests for the new risk controls

No automatic order execution was added. The original archive did not contain
an `order_send` call in the reviewed Python source.

## What should not be merged yet

- LLM-generated trade levels or position sizes
- every pattern from every branch
- hard-coded prop-firm rules or BTCUSD contract values
- live execution before realistic walk-forward and demo-forward validation

Adding all features would increase correlated signals, curve fitting, and
maintenance risk. A better “super agent” is a smaller ensemble of independently
validated components with strict abstention and risk controls.

## Highest-priority improvements

1. Rebuild the backtester as a bar-by-bar event engine with spread, slippage,
   commission, latency, and gap handling.
2. Eliminate look-ahead risk and enforce signal-at-close, entry-next-bar rules.
3. Use walk-forward testing and a final untouched holdout period.
4. Calibrate confidence from observed out-of-sample probabilities rather than
   hand-assigned percentages.
5. Persist start-of-day equity and circuit-breaker state across restarts.
6. Break `patterns.py` into modules and unit-test each detector.
7. Add structured signal lineage: data timestamp, feature values, rule version,
   filter reasons, and outcome.
8. Treat LLMs as commentary only; deterministic code must own the final gate,
   levels, sizing, and risk limits.
9. Add model/strategy drift monitoring by session, direction, volatility
   regime, and broker.
10. Promote only after 4–8 weeks of unchanged demo-forward results.

## Applied in research edition v0.2

Items 1–9 now have working research implementations: event-driven next-bar
backtesting, costs and gaps, chronological walk-forward folds, empirical
calibration, detector registry, persistent risk state, decision audit logs,
and demo outcome reporting. Item 10 is a real-time observation requirement and
cannot be completed from the archive alone; follow `DEMO_VALIDATION.md`.

## Applied in research edition v0.3

The next five priorities are now implemented: point-in-time multi-timeframe
research, broker-data validation and hashing, deterministic news gating,
regime-based strategy routing, and timeframe look-ahead regression tests.
These features improve test validity and operational reliability; they do not
by themselves prove trading profitability.

## Applied in research edition v0.4

The system now has its own permanent candle, signal, and paper-trade database;
a continuous trade checker; exhaustive pass/fail records for 24 candle rules;
independent evidence voting; paper-performance drift quarantine; and runtime
health monitoring. These are research controls and still do not place orders.

## Applied in research edition v0.5

Five established playbooks now run as separately measured strategies, and a
portfolio guard enforces total open risk, weekly loss, consecutive-loss
cooldown, session trade count, and simultaneous-position limits. Losses cannot
be removed; the objective is positive expectancy with bounded drawdown.

## Applied in research edition v0.6

The candle audit now contains 40 Japanese candle rules. Heikin-Ashi, Ichimoku,
Three-Line Break, and a simplified ChanLun-inspired structure study are
available as explicitly experimental candidates. They remain disabled by
default until broker-specific evidence justifies promotion.