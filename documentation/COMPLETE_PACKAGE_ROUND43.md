# Round 43 — complete merged desktop package

This complete source-based Windows app builds on Merged Round 42 (SHA-256 `ec4313ed5eec623151ec7228ad25888df50f75f3b74927d310feeb773a9f0a9a`). Earlier features, files and documentation are retained; no patch copying is required. The backend remains v3.9.102-btc. The only changed application file is `application/engine/workspace.html`; no backend trading, risk, alert, data-feed, stored-record or order-execution code changed.

## Candle history and quality

Under **Latest closed candle · price details → Candle history & spacing**, the selected timeframe now shows the number of loaded closed candles, the number drawn on the chart, first and latest loaded timestamps in UTC, and interval counts over the full loaded history. The chart draws at most the last 90 candles; RSI uses all loaded closes. The disclosure is optional and adapts to narrow screens.

Previously the existing recent-history heuristic warned only about long intervals. It now also flags **very short** intervals: strictly less than 0.5 times the nominal timeframe. Long remains strictly greater than 1.5 times the nominal timeframe. The highlighted overview checks at most the latest 20 candles; the full-history coverage summary and RSI warning check all loaded candles. Boundaries equal to 0.5 or 1.5 times are not flagged. With fewer than two candles the spacing check is unavailable; no missing bars are invented.

These are descriptive heuristics, not a data audit. Normal market closures can cause long intervals; intervals between the thresholds may still be irregular, and timestamp spacing does not establish freshness, completeness or source correctness. Cached or unverified snapshots stay view-only. Check timestamps and data source before relying on any metric. These labels do not change validation, alerts, execution gates, simulation, orders or trading decisions.

## Validation and limitations

- 351 focused synthetic browser checks across 12 widths, including all supported timeframe thresholds, strict edge boundaries, short/long intervals inside and outside the recent window, loaded-versus-charted counts, empty/one-candle/cached states, keyboard use, contrast and chart preservation.
- Prior synthetic regressions passed: 314 movement/snapshot, 288 range, 225 RSI, 480 candle-context, 318 workspace and 614 history checks, plus 48, 45 and 104 workspace scenarios.
- 2,942 Python tests passed in an isolated Linux copy with zero failures, errors, skips or captured resource warnings. `support/round43` contains the test, synthetic previews and machine-readable results. Older reports are historical, not live broker certifications.

## Install / upgrade safely

Extract the entire ZIP to a new writable folder, read `START_HERE.md`, then run `RUN_BTCUSD.bat`. Python 3.11/3.12, Microsoft WebView2 Runtime and MetaTrader 5 are external Windows prerequisites; first setup may download dependencies. This is not a standalone EXE. Stop the old installation and back up the entire installation, paper history, runtime execution journals and safety records before upgrading. They are not migrated automatically; follow `START_HERE.md`.

Native Windows, WebView2, actual MT5 connection and broker operation were not tested here. Test a separate copy disarmed with a demo account, following `LOCAL_DEMO_ACCEPTANCE.md`. No profitability, error-free-operation or production-readiness claim is made.
