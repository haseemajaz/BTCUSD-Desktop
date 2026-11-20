# BTCUSD Super Agent Research v1.8.0-btc

## Added

- Active-pivot, 50-bar, and 200-bar Fibonacci ensemble.
- Volatility-normalized multi-leg Fibonacci level clusters.
- FVG touch count, first touch, bars-to-touch, and maximum ATR reaction.
- Internal 25%/50%/75% gap levels and three entry-reference models.
- Close-through count and UTC formation-session classification.
- Stacked same-direction FVG zones.
- Multi-gap liquidity-void sequences.
- Per-timeframe market-structure confirmation and delivery state.
- Conditional FVG execution plan with trigger, invalidation, targets, and gates.
- Fibonacci-cluster-retest and stacked-FVG-continuation radar families.
- Expanded external-AI prompt for all new fields.

## Safety

- Touch and reaction statistics do not predict the next reaction.
- Entry models are references, not orders.
- Conditional plans remain research-only and cannot bypass safety gates.
- No automatic live-order execution was added.