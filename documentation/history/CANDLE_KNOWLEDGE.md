# Candle and Asian chart-study knowledge

## The correct hierarchy

A candle pattern is evidence, not a complete trade. Evaluate it in this order:

1. higher-timeframe direction
2. market regime
3. structural location
4. liquidity or breakout event
5. candle confirmation
6. independent volume/momentum evidence
7. news, spread, and risk approval

A visually perfect pattern in the middle of random price action should normally
be ignored.

## Japanese candle families

### Rejection

Hammer, Hanging Man, Shooting Star, Inverted Hammer, and Pin Bars describe
rejection. Their names depend on the preceding trend and location. Wick length
alone is insufficient.

### Indecision

Doji, Long-Legged Doji, Dragonfly, Gravestone, Four-Price Doji, and Spinning
Top show varying forms of balance or indecision. Confirmation from a later
closed candle is required.

### Body reversal

Engulfing, Harami, Harami Cross, Piercing Line, Dark Cloud Cover, Belt Hold,
Kicking, and Tweezer formations compare the newest body with earlier price
action. They become more meaningful near tested structure or after a liquidity
sweep.

### Multi-candle reversal

Morning/Evening Star, Three Inside, and Three Outside require the full sequence
to close. Never act while the final confirmation candle is still forming.

### Continuation

Three White Soldiers, Three Black Crows, Rising Three Methods, Falling Three
Methods, Inside Bars, and some Outside Bars can describe continuation, but
late entries after an extended move have poor reward-to-risk.

## Japanese derived chart studies

### Heikin-Ashi

Heikin-Ashi smooths OHLC values. It can help identify trend persistence and
transitions but its displayed prices are synthetic. The agent uses real prices
for entries, stops, targets, and trade checking.

### Ichimoku

The experimental rule requires a close through the historical cloud and
Tenkan/Kijun agreement. Displaced cloud values are computed point-in-time so
future bars are not used. Cloud breakouts should be rejected in low-energy
ranges or immediately before major news.

### Three-Line Break

Three-Line Break ignores fixed time spacing and adds a line only after a
meaningful closing-price break. The candidate strategy acts only on a generated
line reversal and still requires the standard safety gates.

## Chinese ChanLun-inspired study

There is no single universal “Chinese candlestick strategy.” This project
includes a clearly labelled, simplified ChanLun-inspired candidate:

- identify confirmed three-bar top and bottom fractals
- collapse consecutive same-side fractals
- build alternating structural points
- identify overlap among recent stroke ranges
- act only after a close outside the overlap zone

This is not a complete implementation of all ChanLun theory and must not be
presented as one. It is disabled by default until independently validated.

## Research rules

- Test each named strategy separately.
- Use closed candles and next-bar entries.
- Include spread, slippage, commission, and gaps.
- Use walk-forward folds and a final untouched holdout.
- Require enough trades for a confidence interval.
- Do not choose rules from the final holdout.
- Keep experimental studies disabled in normal demo operation until their
  forward performance is positive after costs.
- Never assume a culturally famous or old technique is profitable in the
  current broker, symbol, timeframe, and cost environment.