# Complete app package — Visual Round 29

## Start here
This is one complete source-based Windows desktop app ZIP. The Round29 demo setup visual update (including Rounds27–28) and cumulative Round26 Chart Studio interface are **already installed**. You do not need any earlier patch ZIP or manual HTML replacement.

1. Extract the entire ZIP into a new writable local folder; do not run inside the ZIP.
2. Before upgrading an existing installation, stop it cleanly and follow the safety-state preservation instructions below.
3. Double-click **RUN_BTCUSD.bat** in the top-level app folder.
4. On first setup, approve the existing dependency installer if desired. It uses the app's private environment, not a global Python installation.

## Included
- The complete supplied v3.9.102-btc desktop application: launcher, bootstrap, native-window host, analysis server, dashboards, guarded DEMO trader, resources, requirements and tests.
- All cumulative Chart Studio enhancements through Round26, pre-applied to application/engine/market_terminal.html.
- Visual Round29 applied to application/trade_setup.html, with the Round27–28 workspace already included; no extra patch installation.
- Original help/recovery/acceptance documentation, plus this current complete-package guide.
- Regenerated engine and whole-package file-integrity manifests.
- Full-package validation evidence under support/validation/.
- The original Round26 handoff, including its visual previews and detailed UI evidence, archived under support/source-handoffs/. That archive is historical evidence, not an additional installation step.

## New in Visual Round29
- The paired numeric limits align across wrapped labels in two-column layouts. Modern Chromium uses subgrid to share label/input/help rows; a tested fallback preserves readable fields without clipping. Narrow screens retain single-column order.
- Keyboard focus outlines the entire news-review checkbox row. Checked styling supplements, never replaces, the native checkmark. No review is checked automatically.
- Setup instructions now name the real native menu: MT5 Demo Trader → Review news calendar and MT5 Demo Trader → STOP new entries. This also corrects the armed-success message.
- Account details use slightly looser line spacing and retain safe wrapping for long paths.
- All numeric defaults/ranges/steps, form requirements, account binding, bridge calls, pending/rejected/committed transitions and native safeguards are unchanged. All Python, workspace and Chart Studio files remain byte-identical to Round28. The setup script differs only in visible stop-menu wording.

Current previews and validation are under support/. Round28 evidence is archived under support/history/round28/; older historical evidence keeps its original label and is not counted as newly run tests.

## What is not bundled
Python, WebView2 Runtime, MetaTrader5, third-party Python dependency binaries, broker credentials, your saved workspace, trade history and native execution journals are not bundled. This is not a compiled standalone EXE or an offline dependency installer.

You need 64-bit Windows, 64-bit Python 3.11 or 3.12 with the Windows Python launcher, Microsoft Edge WebView2 Runtime and an installed/running MT5 terminal. Initial setup normally needs internet to install the declared requirements. See START_HERE.md and LOCAL_DEMO_ACCEPTANCE.md. No administrator permissions or firewall disabling are intended.

## Version and provenance
This round starts from the verified complete `BTCUSD_Desktop_v3.9.102-btc_Visual_Round28_FULL.zip`, SHA-256 recorded in support/validation/scope.json. The backend remains the supplied v3.9.102-btc, with cumulative Chart Studio Round26 and workspace Rounds27–28 retained. No missing v3.9.103 backend has been reconstructed. Package identity: **v3.9.102-btc + Visual Round29 FULL**.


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
