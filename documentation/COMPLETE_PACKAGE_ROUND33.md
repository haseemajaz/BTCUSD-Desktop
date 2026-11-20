# Complete app package — Visual Round 33

This is the complete source-based v3.9.102-btc Windows app, with Visual Round 33 and earlier improvements through Round 32 pre-applied. It is not a patch or a compiled EXE. The source is the supplied Round 32 complete ZIP, SHA-256 `6737f7c31e4d9e16e9a44f3c97e5aee0ece8deb385f5b0d55c11fd0f83269727`. It does not reconstruct a v3.9.103 backend.

## Start and upgrade

Extract the entire ZIP into a new writable local folder, read `START_HERE.md`, then run `RUN_BTCUSD.bat`. 64-bit Windows, Python 3.11/3.12, WebView2 and installed/running MT5 are required; first setup normally downloads dependencies. Back up the old installation before upgrading and follow the detailed state-preservation instructions in `START_HERE.md` and `COMPLETE_PACKAGE_ROUND30.md`. Extraction does not migrate history, browser profile data, risk anchors or execution journals. Stop the old app cleanly, preserve a consistent backup, reconcile broker activity, and never run executing copies together or discard safety state to bypass warnings. Do not assume different backend versions can safely share state.

## Improvements

- On Advanced analysis, application navigation scrolls away at widths of 760px and below, instead of covering chart controls. Section links use a short scroll offset on those screens; desktop sticky navigation remains unchanged.
- Strategy filter buttons have clearer contrast and outlines. At 599px and below they form two aligned columns, and at 600–760px they form three. Labels wrap where needed; all eleven filters and the existing active-state colors are retained.
- Changes are presentation CSS in `application/engine/dashboard.html` and its integrity entry only. Dashboard script blocks and all other application files were checked byte-for-byte against Round 32. Filter predicates, data handling, chart calculations, trading logic and safeguards were not modified.

## Validation and limitations

The offline Python suite passed 2,942 tests under Linux/Python 3.13, with pandas deprecation warnings. All 24 existing synthetic browser suites passed, comprising 1,062 checks, with a narrow-screen navigation expectation updated in a separate adapter. The focused dashboard suite passed 100 assertions over eight widths, including comparisons of all filter outputs on synthetic injected signals, keyboard use, selected-state text contrast, target sizes and section jumps. Earlier focused research (122), Chart Studio tooltip (255), history (614), setup (419) and radar (462) checks also passed. See `support/round33/` for source diff, reproduction instructions, results and synthetic previews. Previous evidence in other support folders is historical.

Synthetic/offline tests cannot validate actual Windows/WebView2 startup, MT5 orders, recovery, touch, scaling or profitability. Complete `LOCAL_DEMO_ACCEPTANCE.md` in a safe demo setup. This is not an error-free or live-money readiness guarantee.
