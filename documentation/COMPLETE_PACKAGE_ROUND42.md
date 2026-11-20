# Round 42 — complete merged desktop package

This is the complete source-based Windows app, based on Merged Round 41 (SHA-256 `0fc6ab2b82c304726ca10caba3909ac6bc82a59e437afa6ae5f1af1555d3ac9e`). Earlier features, files and documentation remain; no patch copying is required. The desktop backend remains v3.9.102-btc. The only changed application file is `application/engine/workspace.html`: no backend trading, risk, alert, stored-record, data-feed or order-execution code changed.

## Read-only movement context

Under **Latest closed candle · price details → 20-candle range & movement**, two new cards complement the existing range, close-change, moving-average and RSI context:

- **Close vs 20-close mean** is `(latest close / simple average of the latest 20 closes − 1) × 100`. A positive value is above the mean; negative is below it.
- **Average absolute close move** is the arithmetic mean of the 19 values `abs(current close / previous close − 1) × 100` between the 20 closes. It measures the average magnitude of these discrete moves, not direction, ATR, annualized volatility, a probability, a trade return or a prediction.

Both require 20 valid closed candles in the selected timeframe and include the latest closed candle. The UI shows unavailable with a count if too few candles exist, and does not invent replacement bars. Zero is shown as zero; very small nonzero percentages are identified rather than rounded to zero. Calculations use unrounded inputs. The last-20 gap warning covers this window but cannot establish completeness or freshness: market closures can trigger it and smaller gaps or other quality problems may go undetected. Check source and timestamps. Cached or unverified data remains view-only.

This context is descriptive only—not a signal, risk recommendation or profitability claim. It does not affect alerts, simulation, decisions, trades or broker orders. The optional layout now uses a responsive three-column desktop and two-column narrow-screen card grid.

## Clearer rejected-response status

A successfully decoded workspace response that fails the existing workspace validation is now labeled **Workspace response rejected**, rather than being presented as an unavailable app service. The existing fail-closed behavior remains: the previous validated chart is retained as view-only, or no chart is shown if none was accepted; workspace/MT5 and paper-worker status remain unverified. A later accepted response clears the warning. Raw response/error text is not added to this diagnostic message. Network, HTTP and JSON-reading failures remain in the general unavailable/unreadable category, so this label does not diagnose every failure or prove that the app or MT5 is healthy.

## Validation and limitations

- 314 focused synthetic browser checks at 12 screen widths, including independently checked arithmetic, flat and insufficient histories, gaps, rejected snapshots, retained views, unavailable service and recovery.
- Earlier browser regressions passed: 288 range, 225 RSI, 480 candle-context, 318 workspace and 614 history checks, plus 45, 48, 45 and 104 prior workspace scenarios. These use simulated fixtures and intercepted HTTP.
- 2,942 Python tests passed in an isolated Linux copy with zero failures, errors, skips or captured resource warnings. `support/round42` contains test code, synthetic screenshots and machine-readable results. Historical reports describe their own builds; none is a live broker certification.

## Install / upgrade

Extract the entire ZIP to a new writable folder, read `START_HERE.md`, then run `RUN_BTCUSD.bat`. Python 3.11/3.12, Microsoft WebView2 Runtime and MetaTrader 5 are external Windows prerequisites; first setup may download dependencies. This is not a standalone EXE. Stop the old installation and back up the complete installation, paper history, runtime execution journals and safety records before upgrading. They are not automatically migrated; follow the preservation instructions in `START_HERE.md`.

Native Windows, WebView2, actual MT5 connection and broker operation were not tested here. Test a separate copy disarmed with a demo account, following `LOCAL_DEMO_ACCEPTANCE.md`. No error-free-operation or production-readiness claim is made.
