# Multi-Leg Fibonacci and FVG Delivery Engine — v1.9

## Fibonacci ensemble

The engine maintains three independent dealing ranges per timeframe:

1. latest qualified active pivot leg;
2. latest 50 completed candles;
3. latest 200 completed candles.

Retracement prices from these legs are clustered within a volatility-normalized
tolerance. A published cluster requires at least two levels from at least two
independent legs. Each cluster records price, strength, source legs, ratios,
support/resistance side, and distance.

## FVG touch and reaction analytics

Every imbalance now records:

- first-touch timestamp and bars-to-touch;
- total touch count;
- maximum post-touch reaction in ATR;
- completed closes through the boundary;
- 25%, 50%, and 75% internal levels;
- UTC formation session;
- aggressive, consequent-encroachment, and deep-mitigation references.

These statistics describe what happened; they are not proof that the next touch
will react.

## Stacked FVG and liquidity void

A stacked FVG requires overlapping active gaps in the same direction. A
liquidity void requires two or more nearby same-direction active imbalances.
Both publish union/overlap boundaries, gap count, and quality ranking.

## Delivery and execution context

Each timeframe publishes:

- 20-bar structure confirmation: `BOS_UP`, `BOS_DOWN`, or `RANGE`;
- delivery state based on the nearest actionable original or inverse FVG;
- a conditional plan containing direction, closed-candle trigger, invalidation,
  targets, preferred entry references, and mandatory safety requirements.

The plan is research output. It never bypasses voting, news, lifecycle, spread,
risk, or portfolio gates.

## New radar families

- `FIBONACCI LEVEL CLUSTER RETEST`
- `STACKED FVG CONTINUATION`

Existing OTE, FIB/FVG confluence, inverse-FVG, and multi-timeframe-cluster
families remain active.