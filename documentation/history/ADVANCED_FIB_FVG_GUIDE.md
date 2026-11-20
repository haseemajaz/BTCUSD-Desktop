# Advanced Fibonacci and Fair-Value-Gap Engine — v1.9

## Active swing selection

The engine finds alternating three-bar pivot highs and lows in the latest 200
completed candles. Starting from the newest pivot, it selects the latest
opposite pivot that produces a leg of at least three ATR or 0.4% of price.
If no leg qualifies, it falls back to the chronological range extremes and
labels the method `RANGE_FALLBACK`.

Every timeframe records the swing method, direction, low/high, start/end
timestamps, price size, and ATR-normalized size.

## Fibonacci map

Retracements:

`0%, 23.6%, 38.2%, 50%, 61.8%, 65%, 70.5%, 78.6%, 100%`

Extensions:

`127.2%, 161.8%, 200%`

The packet separately identifies the golden pocket, OTE zone, in-zone state,
distance, equilibrium, and current premium/discount classification.

## FVG lifecycle and quality

Each three-candle imbalance contains its bounds, midpoint, consequent
encroachment, age, freshness, mitigation status and percentage, size in price
and ATR, displacement-body percentage, formation-volume ratio, and quality
score. The score ranks evidence; it is not a probability.

## Inverse FVG and balanced price range

A bullish FVG becomes a bearish inverse-FVG candidate after a completed candle
closes below its lower boundary. A bearish FVG becomes bullish after a close
above its upper boundary. When active bullish and bearish FVGs overlap, the
engine publishes a balanced price range with midpoint and average quality.

## Multi-timeframe clusters

OTE, FVG, and IFVG zones are compared across timeframes. Every overlap contains
exact bounds, midpoint, contributing timeframes/components, aligned or mixed
direction, conflict flag, and higher-timeframe-weighted score. Mixed clusters
are disclosed but not promoted to directional radar candidates.

## Radar families

- `FIBONACCI OTE RETRACEMENT`
- `FIB + FVG CONFLUENCE`
- `INVERSE FVG RECLAIM`
- `MULTI-TIMEFRAME FIB/FVG CLUSTER`

Every candidate remains `WATCHLIST_ONLY` until its closed-candle trigger and all
normal safety gates pass.