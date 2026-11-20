# Complete app package — Visual Round 30

## Start here
This is one complete source-based Windows desktop app ZIP. The Round30 radar visual/usability update (including Rounds27–29) and cumulative Round26 Chart Studio interface are **already installed**. You do not need any earlier patch ZIP or manual HTML replacement.

1. Extract the entire ZIP into a new writable local folder; do not run inside the ZIP.
2. Before upgrading an existing installation, stop it cleanly and follow the safety-state preservation instructions below.
3. Double-click **RUN_BTCUSD.bat** in the top-level app folder.
4. On first setup, approve the existing dependency installer if desired. It uses the app's private environment, not a global Python installation.

## Included
- The complete supplied v3.9.102-btc desktop application: launcher, bootstrap, native-window host, analysis server, dashboards, guarded DEMO trader, resources, requirements and tests.
- All cumulative Chart Studio enhancements through Round26, pre-applied to application/engine/market_terminal.html.
- Visual Round30 applied to application/engine/radar.html, with workspace Rounds27–28 and setup Round29 included; no patch installation.
- Original help/recovery/acceptance documentation, plus this current complete-package guide.
- Regenerated engine and whole-package file-integrity manifests.
- Full-package validation evidence under support/validation/.
- The original Round26 handoff, including its visual previews and detailed UI evidence, archived under support/source-handoffs/. That archive is historical evidence, not an additional installation step.

## New in Visual Round30
- Visible radar result count and active-filter description, with a keyboard-accessible Clear filters action. Clear resets only the three local watchlist filters; it makes no new API request and does not save preferences or delete data. Focus returns to Timeframe.
- Stale/unavailable packets show counts unverified, never a successful zero or a cached candidate total. Clearing filters cannot bypass publication guards.
- At 640px and wider, the three filters share a row. At smaller widths, existing single-column fields retain intact labels/native dropdowns. This cuts the tested 690px filter block from 243px to 73px, before the newly added result summary.
- At 760px and below, radar navigation scrolls with the page, preventing its tall block from obscuring scrolled content. Desktop sticky navigation and every route remain intact.
- At 360px and below, badges no longer inherit a vertical 200px flex basis. Direction/timeframe/grade/workflow text is preserved without artificial stretching.
- Candidate filtering predicates, candidate HTML, ordering, source packets, publication guards and backend code are unchanged. Only local display helpers, presentation markup/CSS and the engine integrity manifest changed. Workspace, Chart Studio and demo setup are byte-identical to Round29.

Current screenshots and evidence are under support/. Round29 evidence is retained under support/history/round29/. Historical tests/screenshots keep their own release labels and are not counted as current validation.

## What is not bundled
Python, WebView2 Runtime, MetaTrader5, third-party Python dependency binaries, broker credentials, your saved workspace, trade history and native execution journals are not bundled. This is not a compiled standalone EXE or an offline dependency installer.

You need 64-bit Windows, 64-bit Python 3.11 or 3.12 with the Windows Python launcher, Microsoft Edge WebView2 Runtime and an installed/running MT5 terminal. Initial setup normally needs internet to install the declared requirements. See START_HERE.md and LOCAL_DEMO_ACCEPTANCE.md. No administrator permissions or firewall disabling are intended.

## Version and provenance
This round starts from the verified complete `BTCUSD_Desktop_v3.9.102-btc_Visual_Round29_FULL.zip`, with SHA-256 in support/validation/scope.json. Backend identity remains v3.9.102-btc; cumulative Chart Studio Round26 and workspace/setup Rounds27–29 are retained. No missing v3.9.103 backend is reconstructed. Package identity: **v3.9.102-btc + Visual Round30 FULL**.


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
