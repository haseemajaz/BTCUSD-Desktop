# Complete merged package · Round 47

This complete source-based Windows package builds on the merged Round 46 package. Prior improvements, documents and evidence remain included. The underlying engine remains v3.9.102-btc, not a reconstructed v3.9.103 release. No patch installation is required.

## This update

Under **Workspace → Latest closed candle · price details**, the initially collapsed **Review recent closed candles** section provides a text alternative to the chart for up to the ten latest loaded closed candles, newest first. It shows the selected timeframe, UTC candle timestamp, and labeled open, high, low and close values. Rows update with the selected timeframe and snapshot; a status line distinguishes current from cached or unverified view-only data and does not claim the candles are fresh. No rows are invented if data is unavailable or fails existing validation.

The displayed prices are the JavaScript numeric values loaded by the page without the analysis panel's two-decimal display rounding. This is not a preservation of the feed's original textual formatting or arbitrary precision; trailing zeroes are not retained and scientific notation can appear for extreme numbers. Timestamps describe candle records, not live quote time. This is reference data, not a trade signal, execution record or profitability evidence.

Only the workspace presentation changed. Chart data, market calculations, alerts, paper trading, backend, execution, safety and risk code remain unchanged.

## Upgrade and prerequisites

Stop the old app and back up the complete installation, paper history, execution/safety journals and other state. Extract this ZIP to a new writable local folder; existing state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; first-time setup downloads dependencies. This is not a standalone offline EXE.

## Validation and limits

Synthetic browser checks cover 12 widths, labels and OHLC values, UTC timestamps, latest-ten ordering, empty and malformed histories, keyboard navigation, cached state, decimal display, timeframe switching, and unchanged chart pixels and request behavior. Previous browser regression suites and the Python unit suite were also run. Reports and synthetic previews are under `support/round47`. These are not live-market or profit evidence. Windows, WebView2, actual MT5 integration and broker behavior were not validated here; complete the native acceptance checklist before relying on even demo execution.
