# BTCUSD Super Agent Research v2.1.0-btc

## Added

- Dedicated closed-candle SMC and price-action packet.
- Confirmed fractal swings with confirmation timestamps.
- HH, HL, LH, and LL sequence classification.
- Bullish, bearish, transition, and insufficient structure states.
- Point-in-time BOS and CHOCH events.
- Order-block body, wick, midpoint, mitigation, invalidation, age, and quality.
- Breaker-block polarity after closed-candle invalidation.
- Internal inducement references.
- Expansion, compression, and normal price-action regimes.
- Inside/outside bars, NR7, engulfing, rejection, ATR body/range, and close
  location fields.
- Multi-timeframe SMC bias and alignment.
- BOS/CHOCH Order Block Retest, Breaker Block Retest, Price Action Compression
  Break, and Structure-Aligned Rejection radar families.
- Eight-timeframe SMC structure-map panel.
- SMC API and complete AI TXT export integration.

## Safety

- Swing points are published only after right-side closed-candle confirmation.
- Block touch, BOS, CHOCH, and price-action labels do not approve trades.
- All radar candidates still require a completed-candle trigger and every
  independent safety gate.
- No automatic order execution was added.