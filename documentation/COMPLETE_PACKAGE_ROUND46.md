# Complete merged package · Round 46

This complete source-based Windows package is built from the merged Round 45 package. Prior improvements, docs and evidence remain included. The underlying engine remains v3.9.102-btc, not a reconstructed v3.9.103 release. No patch installation is required.

## This update

In **Workspace → Latest closed candle → Candle history & spacing**, the **Inspect flagged intervals** disclosure appears when unusual spacing is found. It shows the newest five flagged adjacent-candle intervals, their classification, exact elapsed duration and both timestamps in UTC, plus how many intervals were flagged in all loaded candles. The selected timeframe and current or cached/view-only state are shown. The list updates on timeframe and snapshot changes and is initially collapsed; its open state is retained across refreshes.

The existing heuristic flags an interval **long** when it exceeds 1.5 times the nominal selected timeframe and **very short** when it is less than 0.5 times that timeframe; the boundary values themselves are not flagged. These are timestamp comparisons, not proof that a particular number of bars are missing or that the feed is complete, current, or defective. Normal closures can create long intervals, and other problems may go undetected. No bars are altered, filled or inferred. The counts cover loaded history only; the chart may display fewer bars. Empty or unflagged histories have no inspection list.

This is display-only diagnostic information, not a trade signal or a forecast. No alert, simulation, backend, execution, safety or risk code was changed.

## Upgrade and prerequisites

Stop the old app and back up the complete installation, paper history, execution/safety journals and other state. Extract this ZIP to a new writable local folder; existing state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; first-time setup downloads dependencies. This is not a standalone offline EXE.

## Validation and limits

Synthetic browser checks covered 12 widths, UTC endpoints, exact duration formatting, strict threshold boundaries in all supported timeframes, newest-five ordering, keyboard focus, timeframe switching, no additional request on opening, cached, empty and insufficient-history states. Earlier browser suites and the Python unit suite were also run. Reports and synthetic previews are under `support/round46`. These are not live-market or profit evidence. Windows, WebView2, actual MT5 integration and broker behavior were not validated here; complete the native acceptance checklist before relying on even demo execution.
