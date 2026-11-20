# Complete package — merged visual branches

This is the full source-based v3.9.102-btc desktop app, not a patch or standalone executable. The supplied Visual Round 37 ZIP was the base (SHA-256 `7bd2a33b9d048d9ef9f2893156c96fe99b8f68d47c5eff1d0ef343c31b500f9e`). The other source was our separate Visual Round 30 ZIP (SHA-256 `45bf466bdc266db32cb3a4f676f7ebf5f59fcd7340fa872a2e55d6f347f65e4b`). These were divergent branches: their similarly numbered earlier rounds do not represent the same sequence. Historical release notes and validation are retained but are not validation of this merged build.

## What was combined

- The supplied Round 37 retains its radar filter count and clear action, compact research strategy records, improved demo setup, Advanced analysis connection and account/readiness panels, chart controls and keyboard-accessible tabs.
- The other Round 30 contributes the paper-trade value styling and selected-record marker, tighter mobile workspace layout, mobile radar and research navigation, narrow research summary cards, and chart candle-readout refinements. At the narrowest sizes the compact five-button drawing toolbar avoids pushing the chart down; buttons and labels were tested at mobile widths.
- These merged application changes are CSS-only in four HTML files. The supplied Round 37 script blocks, Python, execution/risk controls and all other runtime files are unchanged. One old navigation test expectation was updated to match the existing non-sticky mobile navigation. No new trading strategy, performance claim or broker functionality is implied.

## Install and safe upgrade

Read `START_HERE.md`. On supported Windows, extract the whole ZIP to a **new writable local folder**, then run `RUN_BTCUSD.bat`. Python 3.11/3.12, WebView2 and an installed/running MT5 are prerequisites; initial dependency installation normally needs internet. This is not an offline compiled EXE.

Before upgrading, stop new entries and close the old app, reconcile broker activity, and make a consistent backup of the entire existing installation, paper history, risk anchors and native execution journals. Never delete or reset safety state to bypass a warning, run executing copies together, or copy an active partial SQLite/WAL database. Extraction does not migrate user data, browser profile, history or safety state. See `START_HERE.md` and `PAPER_AND_RECOVERY.md`; if compatibility or order outcome is uncertain, stop and obtain reconciliation before arming.

## Validation and limits

Current merge results and synthetic previews are in `support/merge-validation/`; prior branch evidence remains separately archived. Offline and browser tests cannot establish native Windows/WebView2 behavior, MT5 connectivity, real fills, production safety, or profitability. No broker orders were placed during merge testing. Complete `LOCAL_DEMO_ACCEPTANCE.md` on the target machine and start disarmed.
