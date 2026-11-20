# Bitcoin-Native Strategy Pack

The core scanner still includes candlesticks, structure, SMC/ICT, momentum,
volume, multi-timeframe, risk, lifecycle, and portfolio controls. v1.1 adds
rules that are specific to how Bitcoin trades.

## OHLCV-native rules

1. **BTC weekly-open reclaim/rejection** — Monday 00:00 UTC is treated as a
   widely watched 24/7 weekly reference level. A close crossing near the level
   can become support or resistance.
2. **BTC squeeze expansion** — a low-percentile 20-bar Bollinger width must be
   followed by a 20-bar range break and volume expansion.
3. **Liquidation-cascade exhaustion** — an ATR-large candle, extreme wick, and
   volume anomaly identify a possible forced-liquidation flush. OI contraction
   or a large long/short liquidation imbalance raises confidence.

## Optional derivatives and institutional context

`data/crypto_context.csv` may supply timestamped observations for:

- perpetual funding rate (8h)
- open interest and 24h OI change
- perpetual basis
- 1h long and short liquidations
- daily spot-Bitcoin ETF net flows
- explicit CME gap boundaries

Copy `data/crypto_context.example.csv` to `data/crypto_context.csv` and replace
example values with verified observations. The default maximum age is six
hours. A missing file, missing field, future observation, malformed row, or
stale observation disables the dependent strategy.

## Important boundaries

- ETF flow confirms an existing EMA trend; it cannot originate a trade alone.
- CME gaps are accepted only from explicit input and are never guessed from
  continuously traded BTC candles.
- Funding/OI crowding requires funding, OI expansion, and a stretched 20-bar
  move before emitting a reversal signal.
- These are research hypotheses, not guaranteed Bitcoin edges. Recalibrate by
  broker, venue, timeframe, and weekday/weekend regime.
