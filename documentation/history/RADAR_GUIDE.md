# Upcoming Trade Radar and All-Timeframe Candle Matrix — v1.9

## Coverage

The default scanner uses completed bars from M1, M5, M15, M30, H1, H4, D1,
and W1.
Each timeframe contributes body, wick, trend, momentum, and named candle-pattern
evidence. Higher timeframes receive more weight.

The matrix publishes:

- `coverage_pct` — available required timeframes
- `consensus_bias` and `consensus_score`
- `alignment_pct` and cross-timeframe conflict
- complete per-timeframe OHLC, ATR, trend, wick/body ratios, components, and
  matched candle formations

## Confirmation gate

A grade A/B setup is blocked when:

1. fewer than 70% of required timeframes are available;
2. H4, D1, or W1 closed-candle structure strongly opposes the direction;
3. weighted all-timeframe consensus strongly opposes the direction; or
4. the setup timeframe itself prints an exceptionally strong opposing candle.

Neutral or mildly mixed candles do not automatically block a setup. Every
decision records the exact matrix used at the time.

## Radar stages

- `WATCH` — early structure; substantial confirmation is still missing.
- `FORMING` — the setup is approaching its trigger.
- `ARMED` — near the trigger with stronger supporting evidence.

Radar scans EMA20 pullbacks, 20-bar boundary approaches, volatility
compression, Fibonacci OTE approaches, and FIB–FVG confluence. It produces a
trigger, invalidation, two research targets, estimated horizon, supporting
reasons, and blockers.

Readiness is a deterministic proximity/structure score—not a win probability.
An `ARMED` row is still `WATCHLIST_ONLY`; it is never sent to the trade ledger
as an approved setup until the normal signal path independently confirms it.

## Outputs

- Desktop dashboard: six highest-readiness setups plus candle consensus.
- `VIEW_RADAR.bat`: detailed console output.
- `OPEN_RADAR.bat`: opens the local visual radar at `/radar`.
- `data/latest_radar.json` and `GET /api/radar`.
- `data/latest_candle_matrix.json` and `GET /api/candle-matrix`.

## Safety

No radar condition bypasses the existing independent-vote, news, lifecycle,
drift, spread, sizing, daily-loss, or portfolio-risk controls. The system
remains research/shadow only and does not place live orders.