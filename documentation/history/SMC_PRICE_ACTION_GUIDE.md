# SMC and Price Action Engine — v2.1

## Confirmation boundary

The engine uses completed candles only. A fractal swing with order three is not
published until three later candles have closed. This prevents the current bar
or an unfinished pivot from being treated as confirmed structure.

## Structure state

The latest two confirmed highs and lows produce:

- `HH` or `LH` high sequence
- `HL` or `LL` low sequence
- `BULLISH`, `BEARISH`, `TRANSITION`, or `INSUFFICIENT` trend state

A close through a confirmed swing records a structure event. Continuation in
the prior direction is labeled `BOS`; the first confirmed directional reversal
is labeled `CHOCH`.

## Order blocks and breakers

For each structure event, the engine finds the latest opposite candle before
the break. It records:

- body, wick, midpoint, direction, and source event
- touch and mitigation state
- completed-close invalidation
- age and deterministic quality
- distance from price in absolute units and ATR

An invalidated block can become a `BREAKER_BLOCK` with reversed polarity. This
is a research classification, not an entry.

## Inducement and price action

Internal confirmed swings between current price and an external objective are
listed as inducement references. The latest candle also publishes:

- expansion, compression, or normal regime
- inside bar, outside bar, NR7, and inside-bar run
- bullish/bearish engulfing
- upper/lower-wick rejection
- body and range in ATR
- close position within the candle

## Radar families

- BOS Order Block Retest
- CHOCH Order Block Retest
- Breaker Block Retest
- Price Action Compression Break
- Structure-Aligned Rejection

All are upcoming watchlist items. Activation requires a completed-candle
trigger plus voting, news, spread, drift, risk, and portfolio controls.

## Files and API

- `data/latest_smc_price_action.json`
- `GET /api/smc-price-action`
- Included automatically in the complete AI TXT export