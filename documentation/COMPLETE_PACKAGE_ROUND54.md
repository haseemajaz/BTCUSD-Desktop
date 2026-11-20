# Complete merged package · Round 54

This is the complete source-based Windows package built on Round 53. Earlier improvements, documents and evidence remain included. The engine remains v3.9.102-btc; this is not a reconstructed v3.9.103 release. No patch copying is required.

## Filter and compare flagged intervals

In **Workspace → Latest closed candle · price details → Closed-candle context → Candle history & spacing → Inspect flagged intervals**, use **Filter intervals** to show all flags, only long intervals, or only very short intervals. Filtered counts are shown alongside the total flagged intervals in loaded history. If there are no results in the selected category, the filter and total stay visible. Changing the filter returns to its newest page; changing timeframe or opening the chart's interval shortcut resets to all types. The existing newest/oldest and page controls, timestamp anchoring and **Review adjacent candles** action work within the chosen category.

Each interval now shows its nominal timeframe and the signed difference **observed elapsed timestamp interval − nominal timeframe**. For example, a 30-minute interval on M15 shows +15 minutes; a 5-minute interval shows −10 minutes. The difference is calculated from the two loaded timestamps at millisecond resolution, not an estimate of the number of missing candles. Long means strictly over 1.5× nominal; very short means strictly under 0.5×. These thresholds are unchanged.

The controls are read-only, use the already-loaded snapshot (up to 1,000 validated candles per timeframe), and make no additional request. Flags do not prove missing data or freshness and may reflect market closures or feed irregularities; they are not a feed audit, forecast or trade signal. Cached or rejected data stays labeled view-only. No backend, trading, risk, execution, paper monitoring, chart rendering or stored data behavior was changed. Runtime changes are confined to `application/engine/workspace.html`; the engine manifest was refreshed accordingly.

## Upgrade safely

Stop the old app and back up the entire installation, paper history, execution and safety journals and other state first. Extract this ZIP to a new writable local folder; state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on 64-bit Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; initial setup downloads dependencies. This is not a standalone offline EXE. Test on a separate copy and demo account.

## Validation and known limits

160 focused synthetic browser checks passed across five widths, including filter states, precise duration differences, boundary conditions, a 1,000-candle fixture, anchoring, rejected responses, keyboard focus, contrast, and no additional requests. Earlier affected spacing, chart, pagination and interval-review suites passed 1,548 synthetic checks/comparisons. The isolated Linux backend suite passed 2,942 tests using Python 3.13, pandas 3.1.1 and Flask 3.1.3. Test scripts, results and synthetic previews are in `support/round54`.

The Python run emitted pandas `Pandas4Warning` notices about deprecated `inplace=True` operations in `mt5_feed.py`. This release does not change that code or claim future pandas compatibility; investigate and test before upgrading pandas or relying on a newer environment.

These checks do not establish data freshness, completeness, profitability or trading safety. Windows, WebView2 and actual MT5 integration were not tested here; complete the native acceptance checklist before relying on even demo execution.
