# Changelog — v3.9.2-btc

## Execution and research-integrity corrections

- Corrected live-tick outcome resolution to use bid for BUY exits and ask for SELL exits instead of midpoint.
- Corrected MT5-bar SELL resolution by applying the observed spread proxy to bid-chart highs and lows.
- Included the active execution bar when its open precedes setup firing but its close follows firing; the old open-time filter could miss first-bar stops and targets.
- Refused MT5 history that begins after setup entry. The resolver now falls back to retained bid/ask ticks rather than assigning an outcome without observing the earliest path.
- Added explicit resolution labeling when SELL outcomes use an MT5 bar plus current-spread proxy.

## Decision-order corrections

- Added a centralized candle-matrix map filter and moved candle compatibility ahead of independent-group voting.
- Candle-blocked patterns can no longer contribute votes that approve another setup.
- Aligned web scanning with the main path by applying regime routing, independent-group voting, and the USD/BTC high-impact news gate before publication and database setup promotion.
- Rechecked broker-tick freshness after analysis so a quote cannot become stale during a slow cycle and still be published.
- Cached the web regime router and news calendar rather than rebuilding/re-reading them every scan.

## Stress validation

- Randomized 10,894 detector outputs across M1, M5, M15, M30, H1, and H4.
- All 272 actionable events had finite prices, valid directional geometry, and current closed-candle timestamps.
- 174 automated tests passed; one optional Flask route test dependency-skipped.
