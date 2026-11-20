# Round 40 — complete merged desktop package

This complete source-based Windows app builds on the supplied Merged Round 39 archive (SHA-256 `2630414bc8151bfbf80c735e383da7391869842ab8c9d9e158453f9a0b5adc2f`). All earlier features and documentation are retained. No patch needs to be applied. The underlying desktop backend remains v3.9.102-btc. The only changed application file is `application/engine/workspace.html`; no trading, risk, alert, saved-record, data-feed, or execution backend code was changed.

## Improvements

The Workspace's expandable latest-closed-candle details now group candle geometry separately from history-based context. A new **RSI 14 · Wilder smoothing** card describes momentum from the selected timeframe's validated, loaded closed candles. It is informational only and does not generate a signal, drive alerts, change paper trading, or send broker orders. It needs at least 15 closes; insufficient or invalid data does not produce a value. The count of loaded closes is shown.

The calculation seeds average gain and loss with the mean of the first 14 close-to-close changes in the loaded sequence, then applies Wilder smoothing for every subsequent change. The result is on a 0–100 scale: a fully flat history gives 50; gains without losses give 100; losses without gains give 0. Values are rounded for display. Because it depends on the available history and initialization, RSI can differ from the app's backend or another feed; it is not proof of freshness or an execution recommendation. The existing 14-bar mean true range is a simple mean, **not** Wilder ATR.

The existing recent-20-candle spacing check flags intervals strictly greater than 1.5 times the selected nominal timeframe. RSI additionally flags such intervals anywhere in its loaded history. This heuristic can reflect normal market closures, misses smaller gaps, and does not establish freshness or source quality. Cached/unverified snapshots remain explicitly labeled view-only. Verify candle timestamps and the source before making decisions.

## Validation and limits

- 225 focused synthetic browser checks across 12 widths, including RSI edge cases, independent seed/recurrence examples, Chart Studio parity for an equivalent ordinary series, older gaps, empty/insufficient/cached states, keyboard use and contrast.
- 480 prior candle-context checks, 318 previous workspace checks, 614 history interaction checks, and 104 workspace visual-review scenarios passed in a simulated browser. These do not validate real market data.
- 2,942 Python tests passed in an isolated copy (zero failures, errors or skips); the initial incomplete test copy omitted the launcher and legacy documentation and failed three path checks. Those files were added to the copy before the successful rerun. The Python environment here is Linux, not the target Windows environment.
- The package includes synthetic previews and test evidence in `support/round40`. Previous validation records describe historical builds and are not certificates for current broker behavior.

## Install / upgrade safely

Extract the entire ZIP into a **new writable folder**, read `START_HERE.md`, and run `RUN_BTCUSD.bat`. Python 3.11/3.12, Microsoft WebView2 Runtime and MetaTrader 5 are external Windows prerequisites; setup may download dependencies. This is not a standalone EXE. Before upgrading, stop the existing app and back up its complete installation, paper history, runtime execution journals and safety records. They are not automatically migrated. Follow the preservation instructions in `START_HERE.md`; do not overwrite the old installation without a tested backup.

Windows, native WebView2, actual MT5 connection and broker behavior were not tested in this environment. Verify them on a separate copy with a demo account and the app disarmed, following `LOCAL_DEMO_ACCEPTANCE.md`. No claim of profitability, error-free operation, or production readiness is made.
