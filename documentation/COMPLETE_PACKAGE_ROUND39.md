# Complete package — merged build, technical context and visual pass (Round 39)

This is the complete source-based desktop app, built from `BTCUSD_Desktop_v3.9.102-btc_Merged_R38_FULL.zip` (SHA-256 `34a04100deaf2f9cf6d59ee03b8df7616788b9ae7402ef7acee4cfd501c1ad97`). Round 39 is this follow-up to the merged build, not a new backend release. Earlier improvements, test evidence and documentation remain included.

## What's new

On **Workspace**, open **Latest closed candle · price details** under the chart. A new **Closed-candle context** section shows:

- Latest candle's full high–low range, absolute real body, upper and lower wicks, plus whether the close is above, below or equal to the open.
- A simple average of the latest 20 closes, available only with at least 20 valid bars.
- A 14-bar **simple mean true range**, available only with 15 valid bars because each true range uses the previous close. This is not Wilder-smoothed ATR and may differ from other indicator implementations.
- A visible warning for intervals longer than 1.5 times the selected timeframe within the latest 20 loaded candles, and a repeated cached/unverified view-only warning. Smaller gaps and source-quality problems may still exist; a current snapshot does not guarantee that candles are recent. No bars are created or removed by this check.

The expandable method explains formulas, rounding and limitations. Computed values are shown to two decimals with `≈`; nonzero values below 0.005 display as `<0.01`. The original OHLC readout retains the source JavaScript numeric values. There is no forecast, trading recommendation, order, alert or execution decision from these calculations. Missing or invalid bars are not replaced with invented values.

The only changed runtime file is `application/engine/workspace.html`: its additions are read-only presentation and arithmetic. Python backend, MT5 execution, risk safeguards, paper engine, alerts and market-data calculations are unchanged from Round 38. The Round 38 browser-test selector was made more specific because the new methodology has a nested disclosure; its behavior and assertions were retained.

## Install and preserve state

Read `START_HERE.md` and `PAPER_AND_RECOVERY.md`. Extract the entire ZIP into a **new writable local folder** and launch `RUN_BTCUSD.bat`. This is a Python-based Windows app, not a standalone compiled EXE. Python 3.11/3.12, WebView2 and MT5 are separate prerequisites; initial setup downloads dependencies.

Before upgrading, stop new entries and close the old app, reconcile broker activity, and consistently back up the entire old installation, history, risk anchors and execution journals. Extraction **does not automatically migrate** data or safety state. Do not reset safety records to bypass a warning, run executing copies together or copy an active SQLite/WAL database. If state compatibility or an order outcome is uncertain, stop and reconcile before arming. Start disarmed and complete `LOCAL_DEMO_ACCEPTANCE.md` on a demo account.

## Validation and limits

- 2,942 isolated Linux Python tests passed with no failures, errors, skips or captured resource warnings.
- 480 new synthetic browser checks passed across 12 viewport widths. They cover formula examples including up/down gaps, flat candles, insufficient bars, rounding, interval threshold, stale and invalid data, keyboard operation, contrast, and no mutation traffic.
- 318 Round 38 workspace-readout checks, 614 existing history checks, and 104 existing workspace scenarios passed. The history suite compared actual chart pixels and data with Round 38. Historical evidence remains separate.
- Test sources, results and synthetic previews are in `support/round39`. Prices and records shown in the tests are not real-market or performance evidence.

No real broker orders were placed. Linux/browser checks do not validate native Windows, WebView2, MT5 connectivity, broker fills, profitability or production safety. Test the complete package on a separate copy and demo account first. This is not an error-free certification.
