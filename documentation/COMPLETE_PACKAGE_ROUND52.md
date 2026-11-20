# Complete merged package · Round 52

This is the full source-based Windows package, built on the supplied Round 51 archive. Earlier improvements, documentation and evidence remain included. The underlying engine is v3.9.102-btc, not a reconstructed v3.9.103 release. No patch copying is required.

## Inspect flagged intervals in their candle history

In **Workspace → Latest closed candle · price details → Closed-candle context → Candle history & spacing → Inspect flagged intervals**, choose **Review adjacent candles**. The loaded candle review opens at the two adjacent endpoint candles, with the newer “To” and older “From” candles explicitly labeled. It shows their loaded OHLC values and whether they are inside the chart's latest-90-candle window. Up to the five newest flagged intervals are listed, as before.

The selected pair remains anchored as new candles arrive while the endpoints remain adjacent and loaded. If the pair is removed or is no longer flagged, the selection clears and the review explains the change. Changing timeframes or navigating the review clears the selection. Cached or unverified snapshots remain labeled view-only. Keyboard focus moves to the review status; if an interval list changes while a button is focused, focus returns to an available disclosure.

Spacing flags are heuristics: they do not prove missing data or establish freshness, and may represent closures or feed irregularities. This feature is reference-only, not a signal. It does not fetch data, pan or alter the chart, change saved records, or affect trading, paper monitoring, execution or risk logic. Only `application/engine/workspace.html` changed among runtime files; the engine manifest was refreshed to reflect it.

## Upgrade safely

Stop the existing app and back up the entire installation, paper history, execution and safety journals and other state first. Extract the full ZIP to a new writable folder. State is **not automatically migrated**. Follow `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete or reset journals to bypass safeguards. Run `RUN_BTCUSD.bat` on 64-bit Windows. Python 3.11/3.12, WebView2 and MT5 are external prerequisites; initial setup downloads dependencies. This is not a standalone offline EXE. Test on a separate copy and demo account.

## Validation and limits

104 focused synthetic browser checks passed, including five viewport widths, keyboard navigation, contrast, refresh anchoring, disappearing endpoints, stale events, cached labels, no new requests and unchanged chart output. Earlier spacing, candle, marker, scale, pagination and chart parity suites passed (2,351 checks/comparisons). The isolated Linux backend run passed 2,942 Python tests using Python 3.13 and Flask 3.1.3. The synthetic results and previews are in `support/round52`; they are not live market evidence.

These checks do not establish data freshness, completeness, profitability or trading safety. Windows, WebView2 and actual MT5 integration were not tested here; complete the native acceptance checklist before relying on even demo execution.
