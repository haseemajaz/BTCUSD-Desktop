# Complete merged package · Round 45

This complete source-based Windows desktop package is built from the merged Round 44 package; earlier features and documentation remain included. The engine is v3.9.102-btc, not a reconstructed v3.9.103 release. No patch installation is required.

## This update

The Workspace's **Latest closed candle · price details** includes a collapsed **True range & Wilder ATR 14** section. It compares:

- **Wilder ATR 14:** the mean of the first 14 true ranges (15 candles needed), then Wilder smoothing using every subsequent loaded closed candle: `(previous ATR × 13 + current true range) / 14`.
- **ATR / latest close:** that ATR divided by the latest closed price, expressed as a percentage.
- **14-bar mean true range:** the simple mean of the latest 14 true ranges; not Wilder-smoothed.

True range is `max(high − low, abs(high − previous close), abs(low − previous close))`. The first loaded candle supplies the initial previous close; its own true range is not guessed. The history length and seed can make ATR differ from a broker's implementation. Gaps and short intervals across loaded history are flagged using the existing spacing heuristics; these do not establish freshness or feed completeness. No missing candles are synthesized. Unverified or cached data is labeled view-only. Fewer than 15 candles or unavailable calculations show a dash. Zero is a valid ATR for flat bars. Price values and percentages are rounded for display.

These are descriptive reference values, not signals, direction forecasts, annualized volatility, a measure of profitability, or a guarantee of risk. They are computed only in the workspace presentation; no backend, alert, simulation, broker execution, safety or risk code was changed.

## Upgrade and prerequisites

Stop the old app and back up the complete installation, paper history, execution/safety journals and other state before making changes. Extract this ZIP to a new writable local folder; existing state is not automatically migrated. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on Windows. Python 3.11/3.12, WebView2 and MT5 remain external prerequisites; first-time setup downloads dependencies. This is not a standalone offline EXE.

## Validation and limits

Synthetic offline browser checks cover multiple viewport widths, keyboard/focus, no extra request on opening, empty, insufficient, flat, cached and irregular-spacing states. Forty independently generated high-precision Python Decimal vectors test ATR and rolling mean against browser calculations. Earlier browser regression suites and the Python unit suite were run separately. Test reports and synthetic previews are under `support/round45`; earlier evidence remains in its own folders. These tests are not live-market or profit evidence. Windows, WebView2, real MT5 integration and broker behavior were not validated here; complete the native acceptance checklist before relying on even demo execution.
