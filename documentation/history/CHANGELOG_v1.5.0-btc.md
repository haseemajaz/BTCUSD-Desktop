# BTCUSD Super Agent Research v1.5.0-btc

## Added

- Seven-timeframe default coverage: M1, M5, M15, M30, H1, H4, and D1.
- M30 support in the MT5 feed.
- Complete closed-candle matrix with body, wick, trend, momentum, named
  patterns, weighted consensus, alignment, conflict, and coverage.
- Candle confirmation gate before grade A/B alerts.
- Upcoming Trade Radar for EMA pullbacks, 20-bar boundary approaches, and
  volatility squeezes.
- Watch/forming/armed stages, readiness, trigger, invalidation, two targets,
  time horizon, reasons, and blockers.
- Desktop radar display, standalone visual radar, console viewer, JSON files,
  and local API endpoints.
- Exact candle matrix and matching radar context in signal audit records.

## Safety

- Radar candidates are always marked `WATCHLIST_ONLY`.
- Missing all-timeframe coverage blocks new trade alerts.
- Higher-timeframe opposition can block lower-timeframe setups.
- No automatic live-order execution was added.