# BTCUSD Desktop v3.9.102 — start here

**Current package: Round 83 (lint the tooling + radar tranche + server helpers tranche + canvas & chips colour honesty), on Round 82 and the landed Rounds 74–81.** Read `COMPLETE_PACKAGE_ROUND83.md` for the current changes and validation (the ruff gates now cover scripts/ as well as application/, with the two live F401s in the gate scripts removed; trade_radar.py coverage 69.6% → 98% via a scan-branch tranche, floored at 70 — every engine module now sits above 85 except the acknowledged GUI/tooling tier; server.py's confluence helpers and route arms covered, its floor raised 80 → 85, with a signal_filter regime/bias rider; the dashboard's pattern chips and hand-rolled canvas chart now read design tokens / the shared palette instead of inline colour literals, and the colour guard covers style attributes and the canvas draw() — engine still v3.9.102-btc); `COMPLETE_PACKAGE_ROUND82.md` covers the round beneath it; `COMPLETE_PACKAGE_ROUND68.md` explains the session-bound news calendar. Prior notes describe earlier baselines.

This is the **complete application package**, combining the supplied Visual Round 37 branch with complementary presentation improvements from the separate Round 30 branch. No patch copying is required. Read `COMPLETE_PACKAGE_MERGED.md` for merge provenance, safe upgrade instructions and current validation limits. Earlier package notes describe their own branches, not the current merge. The backend builds on v3.9.102-btc; this is not a reconstructed v3.9.103 desktop release.

## What to run

Extract the entire ZIP to a new writable local folder. **Double-click `RUN_BTCUSD.bat`** in the top-level folder (the other top-level files — `README.md`, `LICENSE`, `THIRD-PARTY-NOTICES.md`, `pyproject.toml`, `requirements-dev.txt` — are documentation and project metadata; the .bat is the only launcher). Do not run the application inside the ZIP and do not copy the runner away from its folders.

This is a Python application with a Windows launcher, **not a standalone compiled EXE**. The runner opens a native WebView2 application window; it does not open Chrome/Edge tabs. A private local HTTP service still runs internally on `127.0.0.1` using an automatically assigned port. You do not enter `localhost:5000` anywhere.

### Prerequisites

- 64-bit Windows with **64-bit Python 3.12 or 3.11**, installed with the Python Launcher (`py`).
- Microsoft Edge **WebView2 Runtime**. The app explicitly requires that renderer; it will not fall back to Internet Explorer or an external browser.
- MetaTrader 5 desktop installed, running, and already signed in to the intended account. The app does not collect/store your broker password.
- First setup needs internet access to download dependencies from PyPI. Setup asks permission, creates `.runtime/venv`, and installs there, not globally. Later launches normally reuse that environment.
- Keep the folder on a local writable drive, not Program Files, an email attachment viewer, or a network share. No administrator privileges are intended.

Install Python from https://www.python.org/downloads/windows/ and WebView2 Runtime from https://developer.microsoft.com/microsoft-edge/webview2/ if needed. External installation is not automatic.

## Folder layout

```text
BTCUSD_Desktop_Merged_FULL/
  RUN_BTCUSD.bat                <- your daily launcher (root also holds README/LICENSE/notices)
  application/
    bootstrap.py               <- private environment/preflight
    desktop_app.py             <- app window, native menus, lifecycle
    desktop_host.py            <- private loopback host, health/status
    auto_trader.py             <- guarded DEMO execution
    trade_setup.html           <- risk/lot confirmation popup
    requirements-desktop.txt
    engine/                    <- existing analysis, dashboards, tests, resources
      data/                    <- generated analysis, editable news calendar
      logs/
      tests/
  documentation/
    START_HERE.md
    RELEASE_NOTES_v3.9.98.md
    LOCAL_DEMO_ACCEPTANCE.md
    V3.9.98_DESKTOP_AUDIT.md
    history/                   <- historical docs/audits, not current certificates
    legacy-launchers/          <- archived .bat.txt files; not runnable shortcuts
  support/
    MANIFEST_SHA256.txt         <- complete shipped-file manifest
  .runtime/                    <- created on first run, not included in ZIP
    venv/
    logs/
    trading/demo-execution.sqlite3
    webview/
```

Tests/support code remains under `application/engine/tests` so the original engine's relative imports/resources stay together. The old numerous documents and launchers have not been scattered through the home folder or discarded.

## Start analysis

1. Open MT5 and select the intended **BTCUSD** contract. Broker suffixes such as BTCUSDm can be resolved by the existing scanner.
2. Run `RUN_BTCUSD.bat`. On first run, approve dependency setup if desired. A short setup console may appear; daily use is the app window, not a browser tab.
3. Wait for live data and a healthy completed scan. An unavailable quote/history remains unavailable; it is not permission to trade.
4. The app always starts **DISARMED**. Analysis alone cannot send orders.

## Navigate comfortably

The main window and settings popup scroll vertically. Use the **Workspace / Advanced analysis / Opportunity radar / Chart studio / Research** navigation. On narrow screens, navigation scrolls with the page where appropriate. Overview and Chart studio also provide section shortcuts. Panels stack in smaller windows instead of hiding the analysis sidebar. Enlarge or maximize the window if desired; the native main window can be resized down to 680 × 480. Risk setup uses a single-column form at narrower sizes.

## Automatic paper trading and retained charts

The new default **Workspace** opens in the app window. The paper worker starts with the app; no Start button or broker-trading permission is needed for simulation. It waits for fresh, qualified signals. This is local simulation, not a native MT5 order.

- Paper trades, entry/outcome events and last observed quote times are saved in `application/engine/data/paper-auto.sqlite3`. All rows are retained; the UI pages through them. This is separate from old research-history tables and the native execution journal.
- The workspace displays entry, stop, target, WIN/LOSS/OPEN/INCONCLUSIVE and sampled R return. Choose **View** on a record to inspect its levels on the matching timeframe. Entry/exit markers are mapped to the nearest displayed bar where available; they are not broker-fill evidence.
- The paper worker runs while the app process is running, not after it is closed. It is not a Windows service or computer-login auto-start task.
- It samples fresh quotes from completed scans, usually about every 8 seconds, not every market tick. Spread is included. Fees, swaps and liquidity are not simulated. An interval over 30 seconds makes an open simulation INCONCLUSIVE at the next matching fresh quote, with no invented P&L. A missed touch between shorter samples can still go unobserved.
- The last successful workspace chart snapshot is kept separately in memory and persisted up to once per minute to `application/engine/data/last-good-workspace.json`. It is display-only and can never authorize execution. The latest unsaved display minute may be lost on an abrupt close.
- During reconnect or analysis rebuild, charts stay visible and are marked cached/view-only. No new paper or broker entry uses stale publication data. Transport, analysis freshness, app HTTP availability and paper storage errors have distinct messages. Previous charts do not imply that a signal is still valid.
- Chart studio and Advanced analysis remain accessible. The legacy dashboard keeps cached candles but clears stale actionable signals, selections and account metrics.
- Paper simulation can use available market quotes while viewing a demo or real terminal account; **native REAL/CONTEST execution is still blocked**. The app does not send any real-money order.

Back up the paper database consistently while the app is stopped. Do not hand-copy a partial SQLite database while another process owns it. Legacy research history is not silently reclassified into this new simulation model. See `PAPER_AND_RECOVERY.md`.

## Start the DEMO auto-trader

**This release deliberately blocks REAL and CONTEST accounts. There is no live override.** Use a separate MT5 demo account to validate the integration first.

1. In MT5, allow algorithmic trading and external Python API trading as permitted by your broker. Demo-account trading/expert permissions must also be enabled. Do not weaken unrelated security settings.
2. In the app's native **MT5 Demo Trader** menu, choose **Review news calendar**. First use creates `application/engine/data/news_calendar.csv` with a header only; it does NOT download economic events.
3. Review today's USD/BTC news yourself and update that file using UTC timestamps. Columns: `time_utc,currency,impact,title`. Example: `2026-10-20T12:30:00+00:00,USD,HIGH,Example event`. The example is illustrative, not an actual event. Quote titles containing commas. Every row must use a currency code that normalizes to three ASCII letters and impact HIGH, MEDIUM or LOW; invalid values block demo execution even on unrelated or old rows. Three-letter typos and missing events may still go undetected. An empty reviewed file means there are no events recorded, NOT that there are no real events. HIGH USD/BTC events block entries for 30 minutes before/after.
4. Choose **Configure / start DEMO…**. Opening/reopening configuration stops the prior session until a new reviewed Start action. If the connection is initially unavailable, wait for a completed scan and press **Refresh connection**; you do not need to reopen the popup.
5. Verify the displayed account login, broker server, currency, equity and **exact broker contract**. This build requires broker currency metadata identifying BTC/USD, full trading permission and Fill-or-Kill support.
6. Enter **maximum risk per trade (%)** and **maximum lots**. Lots are a cap, not a forced fixed size. Actual volume is floored to the broker step and limited by risk, the lot cap and margin. If the broker minimum is unaffordable, the signal is skipped—never rounded up.
7. Set daily equity-loss/reserved-risk and daily trade-count caps. Open **How daily limits are calculated** for an illustrative, read-only explanation of the UTC anchor, larger-of accounting and preserving risk records. Defaults shown are examples, not financial advice. Review the displayed account and tick the calendar/risk acknowledgement. **There is no security phrase or code to type.** The displayed login, server, currency and exact contract are bound to this review. Refresh clears the review checkbox so the newly displayed account must be reviewed again.
8. Click **Start demo auto-trader**. Limits and Refresh are read-only while Start is pending and after success; Cancel remains available. On success, the form shows the tighter daily limits actually enforced by the existing journal. If a persisted daily cap is below the requested per-trade risk, reduce per-trade risk and try again. Success waits for a **new eligible closed-candle confirmation after arming**, not an old signal already on screen. A confirmation popup can be closed after successful arming without stopping the session. Closing/cancelling before confirmation, including during an unfinished confirmation, does not leave automation armed.
9. Check the app's execution banner or **MT5 Demo Trader → Status**. **STOP new entries** disarms. Closing the **main app window** also stops new entries. Neither action closes existing broker positions or cancels their SL/TP. A native submission already in flight may finish before Stop returns.

Every order includes SL and TP. This initial build refuses off-grid strategy levels rather than silently moving them, so some otherwise visible signals will be skipped. It also requires a fresh final vote from at least two independent evidence groups and repeats publication, account, news, quote, risk, margin and position checks. A changed quote or failed preflight may disarm and require fresh setup. No martingale, averaging, automatic closing, automatic stop modification or automatic rearming is added.

## Important limits

- Maximum 4-hour armed session; a UTC-day change requires configuration again.
- Limits apply to this app's local journal/account context, not every trade across every program/device. Do not run multiple copies or another auto-trader on this contract. Manual/external orders can race any local checks.
- Only one exact-contract position or pending order is permitted at the checks, including manual ones. The app waits while one exists. It does not enforce exclusivity for other Bitcoin aliases or unrelated contracts.
- Daily anchor starts on the first arm of a UTC day, not retrospectively at midnight. Daily limits, including subsequent tightening, persist across rearming/restarts. Same-day limits cannot be loosened by increasing setup values. Reserved stop-risk accumulates even after winning/closed trades. A new reservation must fit after the greater of observed equity drawdown from the daily anchor or previously reserved stop-risk. These are not added together, so the same loss is not charged twice. An external loss can therefore reduce the remaining allowance even when reserved risk is low.
- Stop-loss sizing is an estimate in deposit currency. Gaps, slippage (including execution modes that ignore deviation), fees, swaps, broker errors or rejected stops can exceed it. Stop/lot caps are not loss guarantees.
- A blocked send after durable reservation is recorded **NOT_SENT** only when `order_send` was never called. The event remains deduplicated and its risk/count reservation remains charged conservatively for that day. It is not an uncertain broker outcome and does not by itself block all future events; the current session still disarms.
- An ambiguous/failed submission, partial result, missing protection confirmation, account/connection change during post-send verification, interrupted result recording or uncertain prior intent blocks further trading. **Do not retry blindly, delete the journal, or clear records to bypass this.** Check MT5 orders, deals and positions and retain `.runtime/trading` for manual reconciliation/support. No automatic reconciliation or reset is supplied.
- Local storage or process failures can stop the app; existing positions remain on the broker. Watch MT5 independently. A successful `order_check` is not a guarantee of execution.
- No native Windows/WebView2 or real MT5 order was executed in the build environment. Complete `LOCAL_DEMO_ACCEPTANCE.md` before relying on even demo execution. Live-money execution and profitability are not certified.

## If the app does not open

Read `.runtime/logs/setup.log`, `launch.log`, `desktop.log` and `session.log` (as applicable). Dependency errors are shown before launch; desktop startup errors produce a Windows message. Missing Python, WebView2, MT5 permissions, a busy/blocked instance or unavailable broker data require different fixes.

The screenshot's `ERR_CONNECTION_REFUSED` only means port 5000 had no accepting service. It does not identify the underlying cause. This release removes the fixed-port/browser startup path and checks its owned server before creating the app window. It cannot diagnose every problem on an untested Windows installation.

Do not kill unrelated Python processes, disable firewalls, run as administrator by default, or open inbound network ports to solve this. The service is loopback-only and checks Host, Origin and a private per-run cookie.

## Visual Round 28: paper-history controls

Outcome and history actions are grouped across window sizes. At very narrow widths, actions stack with full labels; tablet widths keep the three actions together. Pause/resume changes only display refresh, not paper monitoring or MT5 execution. JSON saves the current verified page, not the full database or a backup. The new helper text explains these existing limits. No history schema, execution logic, or Chart Studio script is changed.

## Visual Round 29: demo setup presentation

Paired numeric limits now align when labels wrap, while narrow layouts retain their single-column reading order. The news-review checkbox has a full-row keyboard-focus outline and an explicit native checkmark. Setup guidance names the actual **MT5 Demo Trader → Review news calendar / STOP new entries** menu actions. Numeric defaults, constraints, account confirmation, bridge calls and execution gates are unchanged. The setup script differs only in visible stop-menu wording.

## Visual Round 30: radar filter clarity

Opportunity radar now shows the visible/current candidate count and active filters. **Clear filters** resets only Timeframe, Direction and Grade, then returns keyboard focus to Timeframe. It does not refresh the scanner, delete records, change analysis or authorize a trade. Unavailable/stale data shows **counts unverified**, not a false zero. At 640px and wider, the three filters align in one row. At 760px and below, radar navigation scrolls away instead of covering content. At 360px and below, candidate badges keep their natural height.

## Existing installation/data

Do not overlay a running old release. Keep it separately backed up. Old data lived next to the old engine; new analysis data lives under `application/engine/data`. **Automatic installation-folder migration is not implemented. Do not treat a fresh folder as a risk-limit or unresolved-intent reset.**

For an upgrade from desktop v3.9.88/v3.9.89/v3.9.90/v3.9.91/v3.9.92/v3.9.93/v3.9.94/v3.9.95, the execution-journal schema is unchanged in this release:

1. STOP new entries, check MT5 orders/deals/positions, then close both releases cleanly. Confirm all old processes have exited. If shutdown was uncertain, reconcile with MT5 before proceeding.
2. Back up the old installation's state with **Backup & Support → Back up state…** (or, from `application/engine`, `python -m state_bundle export <file>.zip`). One verified ZIP captures every store, the audit chain, the execution journal and the `demo-risk-*.json` anchors. Never discard unresolved INTENT/REVIEW records. Treat the bundle file as sensitive as the MT5 account itself.
3. In the NEW release's `application/engine` directory, restore into its still-empty state with `python -m state_bundle verify <file>.zip` then `python -m state_bundle import <file>.zip`. Import verifies hashes first and **refuses to overwrite** any existing state file — it is a fresh-install restore, never a merge. (Manual fallback: retain the old `.runtime/trading/` directory as the new release's `.runtime/trading/`, and the matching `demo-risk-*.json` files in the new engine data directory, using stopped, consistent copies only; if SQLite has recovery/WAL sidecar files or ownership is uncertain, do not hand-copy a partial database.)
4. Verify MT5 Demo Trader → Status reports the previously tightened daily limits. Missing/corrupt state, unresolved entries, or uncertain migration means **do not arm**. Do not delete/replace state to bypass a block.

Do not copy virtual environments, process locks, or generated caches. Research-history migration remains separate. Never run multiple executing copies together. Releases older than desktop v3.9.88 require a separate migration review. Limits are local to the retained journal, not a broker-wide/global control.


## v3.9.93 paper-history migration

Before the first launch, back up the stopped v3.9.92 installation and its paper database. v3.9.93 adds a nullable quote-source identity to the paper trade/quote tables in place; completed records and event IDs are preserved. An existing OPEN trade has no recorded source identity, so its next valid matching-symbol quote resolves it as INCONCLUSIVE, never an invented win/loss. New trades require a valid account login/server/currency identity. Switching that source makes the preceding simulation INCONCLUSIVE. This does not reset native daily limits or execution records.

Do not open the migrated paper database with v3.9.92: that older writer is not compatible with the added column. To roll back, restore the complete pre-upgrade backup, including its paper database; do not overwrite current native execution safety state or discard unresolved broker submissions. Obtain a migration/reconciliation review if native trading occurred after the backup.


## v3.9.94 storage and display checks

There is no additional paper or native execution schema migration from v3.9.93. Keep the stopped, consistent paper database and native safety records using the upgrade instructions above. The v3.9.93 migration and v3.9.92 rollback restriction still apply when upgrading older data.

Once paper storage is initialized in the running app, a later missing database is an explicit storage fault, not a successful empty history. Stop and retain the installation/logs for review; do not delete storage or safety journals to clear a warning. This is not a missing-file detector across fresh app starts: a new process cannot distinguish a genuinely new install from a deliberately emptied data folder.

Malformed history/chart/status responses keep the previous good display marked unverified. Native execution status older than 10 seconds is unknown, not confirmation that trading stopped. Use the native Status/Stop action and check MT5 independently. The service-health strip is informational and cannot arm trading. Narrow workspace history now uses labelled record cards; other legacy tables may still scroll within their own region.


## v3.9.95: recovered data and honest status

No new paper or native execution schema migration from v3.9.93/v3.9.94. Preserve stopped, consistent paper history and native safety state exactly as described above. Older v3.9.92 paper migration/rollback restrictions still apply.

Saved chart files are checked before retaining them in memory. Invalid identity/price, quote timestamps, timeframe or candle structure/order produce a cache-storage warning rather than poisoning the display until restart. A consistently restored valid file is retried automatically when no good cache is already loaded. Do not edit/replace a live trading database; this recovery applies only to display-only JSON, not native safety records or execution authorization.

Paper-storage faults remain visible through no-data cycles until successful processing proves recovery. Invalid record timelines or WIN/LOSS results inconsistent with the sampled target/stop model require review, not automatic repair. Retain a backup and logs; do not remove history or execution journals to bypass errors.

Workspace connection receipts older than 10 seconds become unverified. The selected-record strip states whether its saved-history read is verified or retained/unverified. The older Advanced analysis dashboard status banner now also bounds its polling, rejects nonboolean flags and expires stale status; this does not disarm native trading. Use the native Status/Stop action and inspect MT5 independently.

History cards now apply at tablet widths through 980px, with all fields and View visible without sideways scrolling. A missing timeframe shows its own empty state and never inherits another timeframe's candle count. Markers use the nearest displayed bar, not an always-next-bar approximation.


## v3.9.96 history review

See RELEASE_NOTES_v3.9.96.md. Use Outcome to inspect all/open/win/loss/inconclusive records. The metric counters remain global. Save page · JSON exports only the displayed verified page, not your full history or backup. It excludes broker context but contains trade details. Downloads inside the native WebView2 host require local acceptance. History now validates all contributing paper records; a damaged off-page row can correctly make history unavailable. Preserve the database and logs for review, never delete safety state to clear a warning. No schema change from v3.9.93–v3.9.95.


## v3.9.97 connection details and cache validation

Open Connection details for a read-only status snapshot and Copy status report. If automatic clipboard access is unavailable, use the selected report and Ctrl+C/Command+C. Focus freezes updates while copying; blur resumes them. Account identifiers/raw logs are excluded, but review the report before sharing. The report does not reconnect MT5, arm/stop trading or verify broker fills. UNKNOWN transport means unverified, not a confirmed disconnect. New retained-chart candidates are structurally/source checked and final publication readiness is rechecked before replacement. See RELEASE_NOTES_v3.9.97.md. No history/journal schema change from v3.9.96; preserve all stopped consistent history and native safety state.


## v3.9.98 stable history review

Use Pause auto-refresh to inspect the saved page without automatic replacements. It does NOT stop paper monitoring or MT5 execution. Manual refresh and filters still read while paused; resume/reload enables automatic refresh again. Paused receipts expire normally, and JSON export requires a recent successful read. Connection details shows this display-refresh state separately. Existing open/hidden records with unsupported timeframes or invalid IDs now produce a review fault, not silent success; never delete journals to clear warnings. No schema migration. See RELEASE_NOTES_v3.9.98.md and preserve all stopped consistent history/native safety state before upgrading.
