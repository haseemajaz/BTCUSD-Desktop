# Complete merged package · Round 51

This complete source-based Windows package builds on merged Round 50. Prior improvements, documents and evidence remain included. The underlying engine remains v3.9.102-btc; it is not a reconstructed v3.9.103 release. No patch copying is required.

## Review loaded candle history

The Workspace's **Latest closed candle · price details → Review loaded closed candles** now lets you review the selected timeframe's validated loaded history, ten candles at a time, newest first. Newer/Older controls appear above and below longer lists, with keyboard focus and narrow-screen layout support. Each candle shows UTC time and loaded open, high, low and close values, and says whether it is in the chart's latest-90-candle window. The review does not pan the chart or fetch additional history. Only the existing loaded snapshot is available; it may be incomplete or out of date.

The newest page follows the latest snapshot. On an older page, the first candle is anchored by its timestamp across refreshes while it remains loaded; page numbers can shift as new candles arrive. If the anchor disappears, the review returns to newest and explains why. Changing timeframes also returns to newest. Cached, rejected and unverified data remain visibly labeled. Timestamp spacing and snapshot status do not establish freshness or completeness. Values are reference data, not a trade signal, broker order or fill.

Application changes are confined to `application/engine/workspace.html`. No backend, market calculations, alerts, paper monitoring, execution, risk or safety code changed. The feature does not change stored records, the chart, or make a new request when paging.

## Upgrade and prerequisites

Stop the old app and back up the complete installation, paper history, execution/safety journals and other state. Extract this ZIP to a new writable local folder; existing state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; first-time setup downloads dependencies. This is not a standalone offline EXE.

## Validation and limits

513 synthetic browser checks covered 12 widths, keyboard navigation, changing pages, a 1,000-candle history, chart-window membership, refresh anchoring, equivalent timestamp formats, removed and returning anchors, rejected responses, cached data, timeframe switches, no additional page request, and chart stability. Twenty-four additional synthetic canvas comparisons match the exact Round 50 baseline. Earlier browser regressions and 2,942 Python tests passed; the prior candle and scale suites were also rerun after refresh hardening. Evidence and synthetic previews are in `support/round51`.

These checks do not establish market freshness, trading performance or profitability. Windows, WebView2 and actual MT5 integration were not tested here; complete the native acceptance checklist before relying on even demo execution.
