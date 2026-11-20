# Complete app package — Visual Round 28

## Start here
This is one complete source-based Windows desktop app ZIP. The Round28 workspace visual update (including Round27) and cumulative Round26 Chart Studio interface are **already installed**. You do not need any earlier patch ZIP or manual HTML replacement.

1. Extract the entire ZIP into a new writable local folder; do not run inside the ZIP.
2. Before upgrading an existing installation, stop it cleanly and follow the safety-state preservation instructions below.
3. Double-click **RUN_BTCUSD.bat** in the top-level app folder.
4. On first setup, approve the existing dependency installer if desired. It uses the app's private environment, not a global Python installation.

## Included
- The complete supplied v3.9.102-btc desktop application: launcher, bootstrap, native-window host, analysis server, dashboards, guarded DEMO trader, resources, requirements and tests.
- All cumulative Chart Studio enhancements through Round26, pre-applied to application/engine/market_terminal.html.
- Visual Round28 applied to application/engine/workspace.html; no extra patch installation.
- Original help/recovery/acceptance documentation, plus this current complete-package guide.
- Regenerated engine and whole-package file-integrity manifests.
- Full-package validation evidence under support/validation/.
- The original Round26 handoff, including its visual previews and detailed UI evidence, archived under support/source-handoffs/. That archive is historical evidence, not an additional installation step.

## New in Visual Round28
- Paper-history controls have a separate Outcome group and a labelled group of view actions.
- At 651–980px, the three actions stay in one aligned row rather than leaving JSON export orphaned below the other actions.
- On smaller screens, the outcome selector uses the available width. At 360px and below, each action has its own full-width row; other mobile widths group refresh/export below pause.
- Existing action labels remain intact. Visible helper text clarifies that pause affects the view only and JSON exports the verified page, not a full backup. Export help is associated with its control; the actions group has accessible explanatory text.
- Keyboard focus, 44px minimum targets, disabled/pressed states, all five filters and existing unavailable-history warnings are retained.
- Only workspace HTML markup and scoped CSS changed. The complete workspace script, all runtime Python, Chart Studio, native demo popup, safety controls and storage behavior are byte-identical to the supplied Round27 app.

Screenshots and current test evidence are under `support/`. Round27 evidence is retained under `support/history/round27/`; older evidence keeps its historical labels. Old test results are not represented as current-round checks.

## What is not bundled
Python, WebView2 Runtime, MetaTrader5, third-party Python dependency binaries, broker credentials, your saved workspace, trade history and native execution journals are not bundled. This is not a compiled standalone EXE or an offline dependency installer.

You need 64-bit Windows, 64-bit Python 3.11 or 3.12 with the Windows Python launcher, Microsoft Edge WebView2 Runtime and an installed/running MT5 terminal. Initial setup normally needs internet to install the declared requirements. See START_HERE.md and LOCAL_DEMO_ACCEPTANCE.md. No administrator permissions or firewall disabling are intended.

## Version and provenance
This round starts from the user-supplied `BTCUSD_Desktop_v3.9.102-btc_Visual_Round27_FULL.zip`, verified against its accompanying SHA-256 file. Its full desktop baseline is v3.9.102-btc. The exact supplied ZIP hash is recorded in `support/validation/scope.json`. The later Chart Studio packages target a v3.9.103 draft, but a complete v3.9.103 desktop release was not supplied. This assembly therefore keeps the verified v3.9.102 backend unchanged and applies the cumulative Round26 Chart Studio file. The Chart Studio release badge is aligned to v3.9.102-btc; that single badge change does not alter any script block.

No missing backend release has been invented. Do not describe this assembly as an original audited v3.9.103 desktop release. Its identity is **v3.9.102-btc + Visual Round28 FULL**.

## Safe upgrade — preserve existing records
A new folder must not become a way to reset daily limits or bypass an unresolved trade submission.

- Stop new entries, inspect MT5 orders/deals/positions, close the old app and confirm all its processes have stopped. Never run executing copies together.
- Back up the whole old installation first.
- Preserve the stopped, consistent **.runtime/trading/** execution journal and matching **application/engine/data/demo-risk-*.json** risk anchors.
- Preserve your stopped, consistent **application/engine/data/paper-auto.sqlite3** paper history and, optionally, **last-good-workspace.json** display cache.
- Do not copy only part of an active SQLite/WAL database. If shutdown, ownership, sidecars, compatibility or native order outcome is uncertain, stop and obtain reconciliation/consistent-backup review before arming.
- Do not copy virtual environments, process locks or generated caches. Do not delete/reset safety state to clear a warning.
- Verify existing tightened limits and unresolved records before manually arming DEMO execution.

The package intentionally contains no user history or journals. Merely extracting or switching installations does not migrate your existing records. Browser/WebView2 local drawings and alerts may also depend on the old profile/origin; their transfer to a new installation is not guaranteed. Retain the complete old profile/installation backup rather than promising automatic migration.

Read START_HERE.md and PAPER_AND_RECOVERY.md for the detailed upgrade path and older schema restrictions. If your current installed backend differs from v3.9.102, do not assume a downgrade is safe: retain the old installation and confirm schema compatibility before moving its live state.

## Trading boundaries
Automatic paper simulation remains separate from broker orders. Native broker execution remains manually armed DEMO-only, with the original safeguards. REAL and CONTEST accounts remain blocked. No security restriction, risk limit or order-send logic is relaxed by this assembly.

## Validation and limitations
Read support/validation/PACKAGE_VALIDATION.json and the accompanying logs for the exact tests run for this full assembly. Earlier UI evidence in the archived handoff is clearly separated from the current complete-package validation.

Offline Python/fake-broker tests and synthetic browser checks do not validate actual Windows/WebView2 startup, real MT5 recovery/fills, OS scaling, touch behavior, profitability or live-money readiness. Complete LOCAL_DEMO_ACCEPTANCE.md on your machine. This is not an error-free guarantee.

## Rollback
Keep the complete old installation and its consistent state backup. Do not roll back only the UI while assuming runtime data from a different backend is compatible. Reconcile any intervening broker submissions and retain current safety records; do not overwrite them with older state to bypass an unresolved event.
