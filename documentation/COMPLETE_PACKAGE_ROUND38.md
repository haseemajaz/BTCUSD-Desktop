# Complete package — merged build, workspace accessibility pass (Round 38)

This is the entire source-based desktop package, built from `BTCUSD_Desktop_v3.9.102-btc_Merged_R37_R30_FULL.zip` (SHA-256 `b3b53549aa7b60c198582f30ef7ecd29895a4e60a284c954bd23ed7d1e7d36c6`). The Round 38 label identifies this follow-up to the merged package; it is not a new backend release. Earlier rounds and their documentation remain included as history.

## What changed

- The Workspace chart has a keyboard-operable **Latest closed candle · price details** disclosure with open, high, low, close and UTC candle timestamp from the selected timeframe. Values reflect the JavaScript numbers supplied by the app, without the two-decimal display rounding used elsewhere.
- The disclosure explicitly separates a closed candle from the current quote. If the market snapshot is cached or the service cannot be verified, the data is marked **view only**; unavailable or invalid candle sets show no values.
- Connection live-region text is no longer rewritten when it has not changed, reducing repeated screen-reader announcements while retaining actual status changes.
- Presentation and the Workspace readout are the only runtime changes. Python backend, saved-record format, MT5 execution, risk controls, alerts, and market-data calculations are unchanged from the merged input.

## Installation and safety

Read `START_HERE.md` and `PAPER_AND_RECOVERY.md`. Extract to a **new writable local folder** and run `RUN_BTCUSD.bat` on supported Windows. Python 3.11/3.12, WebView2 and MT5 remain separate prerequisites; initial setup downloads dependencies. This is not a compiled standalone EXE.

Stop the old app and new entries, reconcile broker activity, and back up the entire old installation, history and safety journals before upgrading. Data is **not automatically migrated**. Do not reset or delete risk state to bypass a warning, run multiple executing copies, or copy a live SQLite/WAL database. If state compatibility or an order outcome is uncertain, stop and reconcile before arming. Start disarmed and complete `LOCAL_DEMO_ACCEPTANCE.md`.

## Validation

- 2,942 isolated Python tests passed in Linux (no failures, errors or skips). The first attempt used a faulty test runner that recursively started the suite in multiprocessing children; the runner was corrected and the whole suite was rerun in isolation.
- 318 new synthetic browser checks across 12 widths passed, including keyboard use, candle values, missing/invalid data, stale/recovery status, unchanged chart pixels, status-text mutation behavior and contrast.
- 104 existing workspace scenarios and 614 existing history checks passed using synthetic fixtures, including a pixel comparison against the supplied merged Workspace.
- Test results, synthetic previews and the new test script are in `support/round38`. Historical logs are retained separately and are not new validation.

No real broker orders were placed for these tests. Linux browser fixtures do not validate native Windows, WebView2, MT5 connectivity, broker execution or profitability. Test on a separate installation and demo account first; this is not an error-free certification.
