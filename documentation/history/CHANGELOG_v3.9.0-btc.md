# Changelog — v3.9.0-btc

## Live-entry correctness

- Connected the previously unused signal-lifecycle gate to the real scanner before voting, risk approval, alerts, dashboard publication, and paper-trade creation.
- Split persistent technical context from discrete entry events. Trend stacks, S/R proximity, RSI extremes, zones, bias, structure, funding, and other contextual conditions remain watchlist evidence and cannot open trades by themselves.
- Restricted actionable entries to fresh, completed-candle confirmation events and explicitly confirmed playbooks.
- Repriced an actionable advisory plan to the executable ask for BUY or bid for SELL while preserving the detector's technical stop and target.
- Added a strict next-open window: 15 seconds on M1, 75 seconds on M5, up to five minutes on larger timeframes.
- Rejects price chasing when the executable quote moves more than 0.20R from the confirmed setup entry.
- Rechecks remaining cost-free geometry and requires at least 1.80R before risk sizing.
- Records setup entry, executable entry, delay, gap in R, policy, and lifecycle reason in the audit context.

## Detector corrections

- Fixed the candlestick engine scanning the entire historical window while assigning every old match the latest candle's timestamp and current close.
- Live candlestick detection now evaluates only the newest completed candle.
- Candlestick invalidation now uses the actual one-to-three-candle formation extreme plus a 0.10 ATR noise buffer, rather than a generic current-price ATR stop.
- Static indicator states and broad structure labels no longer masquerade as trigger events; genuine crosses, exits, rejection candles, and confirmed playbooks remain eligible.

## Validation

- Added regression coverage for stale candlestick relabeling, context-only blocking, executable bid/ask rebasing, missed entry windows, chased entries, and event-vs-state classification.
- 161 built-in automated tests pass; one optional Flask execution test remains dependency-skipped.
