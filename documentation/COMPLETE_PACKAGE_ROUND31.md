# Complete app package — Visual Round 31

This is the complete source-based v3.9.102-btc Windows application, with the Round 31 research display changes and all earlier changes through Round 30 pre-applied. It is not a patch or a compiled EXE. Its source is the supplied Round 30 complete ZIP (SHA-256 `a37b31b6aec79c5ddcefccb162316039a385bdbd908e4ff4d5c9435c5044c48b`). It does not reconstruct a v3.9.103 backend.

## Start and upgrade

Extract the entire ZIP into a new writable local folder, read `START_HERE.md`, then run `RUN_BTCUSD.bat`. 64-bit Windows, Python 3.11/3.12, WebView2 and an installed/running MT5 are required; first setup normally downloads dependencies. Back up the old installation before upgrading and follow the detailed state-preservation instructions in `START_HERE.md` and `COMPLETE_PACKAGE_ROUND30.md`. Extraction does not migrate history, browser profile data, risk anchors or execution journals. Stop the old app cleanly, preserve a consistent backup, reconcile broker activity, and never run executing copies together or discard safety state to bypass warnings. Do not assume different backend versions can safely share state.

## Changes in this round

- Research strategy results present the same seven fields as labelled records at widths of 1000px and below. Wider layouts retain the original table and horizontal scrolling when needed. Empty results stay explicit.
- Research navigation scrolls away at widths of 760px and below rather than covering content. Section links use a shorter scroll offset there, and narrow jump links fit in two columns.
- Result generation, metrics, validation, report handling and all research script blocks are byte-identical to Round 30. The other application files were checked against the source archive; only `backtest.html` and its engine integrity entry were changed. Trading logic and safeguards were not modified.

## Validation and limitations

The offline Python suite passed 2,942 tests under Linux/Python 3.13 (with pandas deprecation warnings). Focused synthetic research checks passed 122 assertions across nine widths, including unchanged generated rows, empty state, overflow, navigation, keyboard focus and Chromium table semantics. The historical browser runner passed 22 of 24 suites (885 checks); its old narrow-screen sticky-navigation expectation fails for the intentional change, and a separately adjusted adapter passed all 60 cases. The remaining Chart Studio suite failed a tooltip-position assertion both on Round 31 and on an untouched Round 30 extraction in this environment. This is unresolved; a failing test does not establish whether the issue is in the chart or the test harness. No chart code was changed. See `support/round31/` for logs and screenshots. The older `support/validation/` and `support/previews/` contain historical Round 30 evidence, not this round's results.

Synthetic/offline tests cannot validate actual Windows/WebView2 startup, MT5 orders, recovery, touch, scaling or profitability. Complete `LOCAL_DEMO_ACCEPTANCE.md` in a safe demo setup. Do not interpret this as a guarantee of error-free behavior or live-money readiness.
