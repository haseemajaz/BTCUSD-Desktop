# Opportunity Command Center — v2.0

## Purpose

The command center converts closed-candle Fibonacci, FVG, liquidity, and
displacement evidence into a ranked upcoming watchlist. It does not predict a
profitable trade and does not place orders.

## New price-delivery evidence

### Liquidity pools

Repeated pivot highs and lows are clustered within an ATR-normalized tolerance.
Each pool is labeled `RESTING`, `SWEPT`, or `SWEPT_RECLAIMED`. A sweep is
historical evidence, not a reason to enter without later displacement and a
closed-candle trigger.

### Displacement

A displacement event requires a large candle body and a close through the
previous ten-bar structure. The packet records direction, body/range in ATR,
volume ratio when available, broken level, age, and quality.

### Delivery chain

Each timeframe links the selected Fibonacci impulse, premium/discount
location, OTE state, latest displacement, nearest active FVG, and nearest
liquidity objective. Conflicting displacement or inverse-gap polarity stays
visible.

### Fibonacci time symmetry

The system compares bars since the active swing with 0.618x, 1.0x, 1.618x, and
2.0x of the impulse duration. `ACTIVE_WINDOW` means timing is near one ratio; it
is context only and cannot confirm a setup.

### FVG state

Every FVG includes revisit state, remaining imbalance percentage, proximity in
ATR, decay score, original/inverse support or resistance role, and nested-gap
relationships.

## Radar workflow

Candidates move through:

1. `MONITORING`
2. `APPROACHING_TRIGGER`
3. `AWAITING_CLOSED_CANDLE`
4. independent runtime gates

`BLOCKED` candidates remain visible with the reason. Grades and confluence
scores rank evidence; they are not win probabilities.

The v2.0 setup families are:

- Liquidity Sweep + Displacement
- Nested FVG Reaction
- Fibonacci Price + Time Window
- all earlier OTE, FIB/FVG cluster, inverse-FVG, stacked-FVG, trend,
  breakout, and squeeze families

## Interface

Open `http://localhost:5000/radar` while `server.py` is running. The command
center provides candidate filters, multi-timeframe clusters, a heatmap, nearest
FIB/FVG zones, and the existing complete AI TXT export.