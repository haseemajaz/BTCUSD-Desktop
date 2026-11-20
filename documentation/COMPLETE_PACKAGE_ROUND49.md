# Complete merged package · Round 49

This complete source-based Windows package builds on the merged Round 48 package. Prior improvements, documents and evidence remain included. The underlying engine remains v3.9.102-btc, not a reconstructed v3.9.103 release. No patch installation is required.

## This update

When a selected paper trade matches the chart symbol and timeframe and candles are available, the initially collapsed **Inspect paper marker placement** section explains the entry (E) and exit (X) markers. For each event it shows the event timestamp, the nearest displayed candle timestamp and their exact time difference. It says when a marker is not plotted because its time or price is unavailable, or its time falls outside displayed candle timestamps. Current/cached chart and saved-record verification are labeled separately.

The chart's existing mapping uses the nearest displayed candle timestamp, choosing the earlier one for an exact tie. The event must lie between the first and last displayed candle timestamps and have a finite marker price. Up to 90 candles are displayed; a bar outside that window is not used. The canvas and textual inspection now share that same mapping routine. Tests compare canvas pixels against the exact Round 48 workspace for synthetic examples, including ties, bounds and missing values; chart appearance matched in those tested cases.

The timestamp difference can be large across gaps. It describes chart placement only—not a broker fill, intrabar execution time, financial performance or trade signal. Paper outcomes are simulations. The chart, records, prices and market indicators are not changed by opening the panel; no backend, alert, simulation, execution, safety or risk code was changed.

## Upgrade and prerequisites

Stop the old app and back up the complete installation, paper history, execution/safety journals and other state. Extract this ZIP to a new writable local folder; existing state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; first-time setup downloads dependencies. This is not a standalone offline EXE.

## Validation and limits

Synthetic browser checks cover 12 widths, exact matches, ties, long gaps, before/after time offsets, out-of-window events, missing time or price, unverified states, keyboard focus and no extra request when opening. Separate parity checks compare the chart canvas to the included unmodified Round 48 workspace in multiple synthetic scenarios. Earlier browser suites and the Python unit suite were also run. Reports and synthetic previews are under `support/round49`. These are not live-market or profit evidence. Windows, WebView2, actual MT5 integration and broker behavior were not validated here; complete the native acceptance checklist before relying on even demo execution.
