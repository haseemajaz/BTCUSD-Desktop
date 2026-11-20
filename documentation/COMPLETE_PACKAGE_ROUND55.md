# Complete merged package · Round 55

This complete source-based Windows package builds on Round 54. Earlier improvements, documentation and evidence remain included. The engine remains v3.9.102-btc; this is not a reconstructed v3.9.103 release. No patch copying is required.

## Interval price context

In **Workspace → Latest closed candle · price details → Closed-candle context → Candle history & spacing → Inspect flagged intervals**, each flagged interval now includes the percentage change from the earlier candle's close to the later candle's close: `(later close − earlier close) / earlier close × 100`. It is rounded to two decimals; nonzero changes smaller than 0.005% are shown as `<0.01%` with a sign. Unrepresentable calculations are shown as unavailable. A corrected close refreshes the card even when timestamps do not change. The existing filter, paging, cached labels and endpoint review remain available.

This value includes the later candle. It is not a measured opening-price gap or intrabar price path and does not predict direction. Flags are spacing heuristics, not proof of missing data, a feed audit, a signal or an order. The analysis is display-only and makes no additional requests. The chart, strategy decisions, paper monitoring, execution and risk rules were not changed by this display feature.

## Feed compatibility maintenance

The OHLCV feed now assigns the result of `set_index` and `rename` rather than using the deprecated pandas in-place variants. The same UTC index, output columns, checks and request modes are retained. Synthetic old/new comparisons passed on pandas 2.3.3 and 3.1.1. **This changes the market-feed transformation code**, even though intended behavior is equivalent; actual MT5 and Windows operation were not tested. Test the feed on a separate copy and demo account before relying on it.

## Upgrade safely

Stop the old app and back up the entire installation, paper history, execution and safety journals and other state first. Extract this ZIP to a new writable local folder; state is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on 64-bit Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; initial setup downloads dependencies. This is not a standalone offline EXE.

## Validation and known limits

101 focused synthetic browser checks passed across five widths, including positive, negative, flat, tiny, unavailable and corrected-close cases, cached/rejected data and unchanged chart output. Earlier affected browser suites passed 1,708 synthetic checks/comparisons. The OHLCV feed passed 52 old/new synthetic fixture comparisons on each of pandas 2.3.3 and 3.1.1. The full isolated backend suite passed 2,946 tests in each environment, using Python 3.13 on Linux. Evidence is in `support/round55`.

The earlier feed-specific pandas in-place warnings were not observed after the fix. Other deprecation warnings remain: pandas frequency aliases in test fixtures, and NumPy generic-unit timedelta warnings in other modules and tests under the pandas 2.3.3 / NumPy 2.5.5 environment. These have not been fixed or certified for future versions. No test establishes data freshness, completeness, profitability or trading safety. Windows, WebView2 and actual MT5 integration remain untested; complete the native acceptance checklist before relying on even demo execution.
