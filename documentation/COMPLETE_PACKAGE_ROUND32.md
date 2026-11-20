# Complete app package — Visual Round 32

This is the complete source-based v3.9.102-btc Windows application with Visual Round 32 and the earlier improvements through Round 31 pre-applied. It is not a patch or a standalone compiled EXE. It was built from the supplied Round 31 complete ZIP, SHA-256 `af2d5c3d8c7dc51c75b77453f412b47eba040650dcef01a113a7ca0894b61010`. It does not reconstruct a v3.9.103 backend.

## Start and upgrade

Extract the entire ZIP into a new writable local folder, read `START_HERE.md`, then run `RUN_BTCUSD.bat`. 64-bit Windows, Python 3.11/3.12, WebView2 and an installed/running MT5 are required; first setup normally downloads dependencies. Back up the old installation before upgrading and follow the detailed state-preservation instructions in `START_HERE.md` and `COMPLETE_PACKAGE_ROUND30.md`. Extraction does not migrate history, browser profile data, risk anchors or execution journals. Stop the old app cleanly, preserve a consistent backup, reconcile broker activity, and never run executing copies together or discard safety state to bypass warnings. Do not assume different backend versions can safely share state.

## Improvements

- Chart Studio's candle context and UTC timestamp now have stable separate rows. Previously, changing from “Latest visible candle” to “Inspected candle” could reflow the readout at narrow widths, shifting the plot under the pointer and causing the tooltip to vanish.
- At 440px and below, candle values use two columns instead of squeezing four values into one row. At 360px and below, drawing controls use a three-column layout so button labels and touch targets fit.
- Only presentation CSS in `application/engine/market_terminal.html` and its engine integrity entry changed. All Chart Studio script blocks and all other application files are byte-identical to the Round 31 baseline. Market values, chart calculations, alert handling, trading logic and safeguards were not modified.

## Validation and limitations

The offline Python suite passed 2,942 tests under Linux/Python 3.13, with pandas deprecation warnings. All 24 existing synthetic browser suites passed, comprising 1,062 checks, including the previously failing Chart Studio tooltip case; the Round 31 adapter remains in use for the intentional research-navigation change. An additional 255 focused assertions covered pointer inspection at plot edges, keyboard inspection, replay, light theme, layout stability and unchanged chart state across eight widths. The earlier focused research (122), history (614), setup (419) and radar (462) checks also passed. See `support/round32/` for source diff, reproduction instructions, results and synthetic previews. Prior evidence in other support folders is historical.

Synthetic/offline testing cannot validate actual Windows/WebView2 startup, MT5 orders, recovery, touch, scaling or profitability. Complete `LOCAL_DEMO_ACCEPTANCE.md` in a safe demo setup. Do not interpret this as a guarantee of error-free behavior or live-money readiness.
