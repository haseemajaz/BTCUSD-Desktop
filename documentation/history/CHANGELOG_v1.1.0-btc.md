# BTCUSD Super Agent Research v1.1.0-btc

## Bitcoin-native strategy pack

- BTC Monday 00:00 UTC weekly-open reclaim/rejection.
- Bitcoin volatility-squeeze expansion with range and volume confirmation.
- Liquidation-cascade exhaustion using ATR, wick structure, volume anomaly, OI change, and liquidation imbalance.
- Crowded-long/crowded-short reversals using 8h funding, 24h OI change, price extension, and optional perpetual basis.
- Explicit CME gap-magnet context from supplied gap boundaries; the system never infers CME gaps from spot/CFD candles.
- Spot-Bitcoin ETF flow confirmation, only when aligned with the EMA trend.
- Independent derivatives evidence group in strategy voting.
- Timestamped context input with strict stale-data rejection and full audit persistence.

External context is optional. Missing or stale values disable dependent rules rather than being guessed.
