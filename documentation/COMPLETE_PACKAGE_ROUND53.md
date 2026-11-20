# Complete merged package · Round 53

This complete source-based Windows package builds on the supplied Round 52 release. Earlier improvements, documents and test evidence remain included. The underlying engine remains v3.9.102-btc; this is not a reconstructed v3.9.103 release. No patch copying is required.

## Review all flagged intervals in loaded history

In **Workspace → Latest closed candle · price details → Closed-candle context → Candle history & spacing → Inspect flagged intervals**, long and very short intervals from the entire loaded, validated snapshot can now be reviewed five at a time, newest first. The **Newest / Newer / Older / Oldest** controls above and below the list allow page navigation and quick jumps. Each interval keeps the Round 52 **Review adjacent candles** action. Controls wrap on narrow screens, announce the page position, and preserve a useful focus target when a control becomes unavailable.

On an older page, the first interval is anchored by both endpoint instants as new candles arrive. If it is no longer adjacent, loaded and flagged, the review returns to the newest page and explains the reset. Timeframe changes reset the interval page; the chart's interval-review shortcut opens the newest flags. Cached or rejected snapshots remain labeled view-only. The view does not retrieve older history: it covers only what is already loaded, at most 1,000 validated candles per timeframe.

The threshold is unchanged: long means strictly over 1.5× the nominal timeframe and very short strictly under 0.5×. These are spacing heuristics, not proof of missing candles or data freshness; closures and feed irregularities can cause flags. They do not forecast price, indicate a trade or establish profitability. No chart pixels, market data, saved records, trading, paper monitoring, execution or risk behavior was changed. Runtime changes are confined to `application/engine/workspace.html`; the engine manifest is refreshed to reflect it.

## Upgrade safely

Stop the old app and back up the entire installation, paper history, execution and safety journals and other state first. Extract this ZIP to a new writable local folder; state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; initial setup downloads dependencies. This is not a standalone offline EXE. Test on a separate copy and demo account.

## Validation and known limitations

142 focused synthetic browser checks passed across five widths, including all flags in a multi-page fixture, a 1,000-candle / 999-flag case, first/last jumps, anchoring and removed anchors, rejected responses, cache status, focus and no extra requests. The affected earlier spacing, chart, candle pagination, canvas parity and interval review suites passed 1,406 checks/comparisons. The isolated Linux backend suite passed 2,942 tests using Python 3.13, pandas 3.1.1 and Flask 3.1.3. Test scripts, results and synthetic previews are under `support/round53`.

The backend test run emitted pandas `Pandas4Warning` notices about deprecated `inplace=True` operations in `mt5_feed.py`. This release does not change that code or claim future pandas compatibility; investigate and test before upgrading pandas or relying on a newer environment.

None of the checks establish data freshness, completeness, profitability or trading safety. Windows, WebView2 and actual MT5 integration were not tested here; complete native acceptance tests before relying on even demo execution.
