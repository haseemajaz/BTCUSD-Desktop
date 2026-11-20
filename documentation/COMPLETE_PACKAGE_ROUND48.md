# Complete merged package · Round 48

This complete source-based Windows package builds on the merged Round 47 package. Prior improvements, documents and evidence remain included. The underlying engine remains v3.9.102-btc, not a reconstructed v3.9.103 release. No patch installation is required.

## This update

The Workspace chart positions consecutive candle records at equal horizontal distances. That is **not a time-proportional axis**: an unusually long or short time interval can appear as the same distance as a normal one. A new note below the chart explains this limitation and, when at least two candles are displayed, counts unusual intervals among the displayed candles only (up to 90 bars, or 89 intervals). With a single bar it says spacing cannot be checked; an empty chart has no note.

When flagged intervals are present, **Inspect flagged intervals** opens the existing candle-history inspection with keyboard focus. That list covers the entire loaded history, newest first, up to five entries; it may contain more history than the chart. The chart and history checks use the same existing thresholds: long means greater than 1.5 times the selected nominal timeframe; very short means less than 0.5 times. Equality is not flagged.

These heuristics do not prove candles are missing, prove freshness or completeness, or detect every irregularity. Normal market closures can cause long intervals. No bars are invented or changed; flagged data remains reference-only and is not a trade signal. Cached/view-only status is retained in the analysis panel. No candle data, plotting algorithm, alerts, simulation, backend, execution, safety or risk code was changed.

## Upgrade and prerequisites

Stop the old app and back up the complete installation, paper history, execution/safety journals and other state. Extract this ZIP to a new writable local folder; existing state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; first-time setup downloads dependencies. This is not a standalone offline EXE.

## Validation and limits

Synthetic browser checks cover 12 widths, displayed-versus-loaded interval scope, threshold boundaries across all supported timeframes, empty and single-bar states, cached data, accessible keyboard navigation to interval details, unchanged chart pixels and request behavior. Prior browser regression suites and the Python unit suite were also run. Reports and synthetic previews are under `support/round48`. These are not live-market or profit evidence. Windows, WebView2, actual MT5 integration and broker behavior were not validated here; complete the native acceptance checklist before relying on even demo execution.
