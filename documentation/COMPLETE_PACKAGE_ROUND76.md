# BTCUSD Desktop — Round 76 package notes

Engine version unchanged: **3.9.102-btc** (single source:
`application/engine/_version.py`). Round 76 implements the full programme
from `BTCUSD-Desktop-Round76-Improvement-Audit.md`, in the order picked:
corrections pack → Trust & Recovery → Round 75 Steps 2–3 → Visual
Bundle A plus the dashboard JS fixes. Four commits on top of Round 75
(`fcd170a`, `43e4908`, `b7e6ca8`, and this package commit), tagged
`round76`.

## Corrections pack

- THIRD-PARTY-NOTICES.md now matches the pins (Flask 3.1.3, flask-cors
  6.0.0); `scripts/build_release.py` **fails the build** if the notices
  drift from the pins again, or if the README's package round disagrees
  with the release label.
- New runtime build stamp (`application/engine/_build.py`, written by
  the builder): the round is visible in `/api/system/status` ("build")
  and in the desktop window title, not only in the ZIP filename.
- PublicDataHub stop/pool race fixed: after `stop()`, `_pool()` returns
  None instead of resurrecting (and leaking) an executor;
  `refresh_once()` keeps its always-returns-a-snapshot contract.
- `integrity_check.run_all()` now also verifies the paper DB
  (`paper-auto.sqlite3`) and the DEMO execution journal.
- `mt5_feed` no longer prints account login/server/balance (logs are
  persistent and shared for diagnosis); the connect line reports mode
  and currency only. `session.log` rotates (2 backups) instead of being
  truncated on every launch, so crash evidence survives a relaunch.
- New JS syntax gate: `scripts/check_js_syntax.py` parses every inline
  script block with `node --check`; wired into CI.
- `validate_filter.py` retired (stale, unimported, misleading; in git
  history if ever needed).

## Trust & Recovery

- `state_bundle.py`: one verified ZIP for all persistent state —
  scanner.db, super_agent.db, paper-auto.sqlite3, audit_events.jsonl,
  the DEMO execution journal and the demo-risk anchors. SQLite stores
  are captured via the backup API; verification re-hashes every entry
  and quick-checks every store; **import refuses to overwrite** any
  existing state file (fresh-install restore vehicle, not a merge).
- `support_bundle.py`: redacted diagnostics ZIP (versions, build,
  integrity results, state inventory, scrubbed logs). No databases,
  journals or credentials are ever included.
- The release manifest now covers the application layer too: a
  repo-root `MANIFEST_SHA256.txt` hashes the launcher, desktop shell,
  host, auto-trader, trade-setup popup and runner; integrity_check
  verifies it when present. `build_zip()` excludes generated state and
  **audits the finished ZIP** for it — a build from a worked-in tree can
  no longer ship the builder's own databases/logs/packets.
- DesktopHost token exchange: the launch URL carries a **single-use
  bootstrap code**, exchanged for a distinct session secret cookie; the
  internal health-check secret is a third value, and neither the code
  nor the health secret works as a cookie.
- WebView policy pinned explicitly (downloads off, remote debugging
  off, external links to the system browser). `ALLOW_FILE_URLS` is
  deliberately left at its default pending a native Windows pass — the
  trade-setup popup's local-asset behaviour can't be validated off
  Windows.

## Step 2 — logging & observability

- `logutil.get_logger`: bare-message logging whose handler resolves
  `sys.stdout` at emit time, so test capture and the desktop session.log
  keep working byte-identically. server.py and mt5_feed.py prints
  converted. **scanner.py prints deliberately kept**: BTCUSDScanner is
  exec'd in isolation by test harnesses whose namespace guarantees
  builtins (print) but no module logger — the same self-containment
  constraint as `_version`.
- Silent broad-except sites in server.py now count into a
  swallowed-exceptions tally surfaced in `/api/system/status`.
- The scan cycle records stage timings in state diag (`stage_ms`:
  fetch / analysis_write / aggregate_publish), and an effective-config
  snapshot (bind, port, data dir, symbol, interval, token/origin as
  booleans only) is logged at startup and included in system status.
- Ruff is now fully clean under E9,F (the 33 deferred F841/F402
  findings were individually reviewed: dead assignments removed, one
  timestamp-validation assignment kept as `_fired`, the server F402
  loop variable renamed). The CI gate was widened to match.

## Step 3 — One Engine

- New `scan_cycle.scan_timeframes` owns the per-timeframe detector pass
  (scan_all + playbooks + caller extras) and the partition step; both
  loops call it. Each loop passes its **own** module-level detector
  bindings (existing test patchability preserved) and its own error
  policy: the server stays strict (a detector failure aborts the cycle
  with a ValueError naming the timeframe), the standalone scanner keeps
  propagate + min-bars + its bitcoin-native/Asian-study extras.
- Scanner startup parity, bounded: the one known-transient connect
  failure ("terminal metadata is unavailable") is retried 2/4/8s;
  every other connect exception still propagates unchanged so the
  startup-error/cleanup contract (and its tests) holds.
- Deliberate non-changes: the scan-interval defaults (server 8s /
  scanner 10s, the latter user-configurable) were left alone — the
  shared core did not require unifying them; the terminal's canvas
  palette (a self-consistent dual-theme Proxy with light-mode mapping)
  was left alone in Bundle A — forcing it onto the shared tokens
  without a browser to verify would risk its light theme.

## Visual Bundle A + JS fixes

- `shared.css` gained the skip-link styles and a `forced-colors`
  block; skip links added to dashboard, terminal, radar, backtest and
  the trade-setup popup (workspace already had one). Dashboard columns
  gained real (visually hidden) h2 headings, the connection status is
  `aria-live`, backtest gained a `<main>` landmark, and the workspace
  top bar is sticky.
- The 8,409-char `desktop-comfort-layout` block, previously pasted
  into three views, has a single source: `shared_layout.css`, synced
  by the same script (into only the three views that use it).
- Dashboard canvas now scales by `devicePixelRatio` (sharp at Windows
  125–200% scaling) and reads its colours from the design tokens via a
  PALETTE mirror; backtest Chart.js colours likewise. (Extracted-function
  test harnesses get a `typeof PALETTE` guard with the token value as
  fallback.)
- Dashboard list rendering is diffed by markup (setListHTML), ending
  the 3s rebuild that dropped clicks/focus; dashboard gained the
  `esc()` escaping the radar already had, applied at the signal/setup
  interpolation sites.
- Native `alert()` removed from the dashboard and radar export flows
  (button state + title carry the result), and the dashboard shows an
  in-page keyboard hint.

## Verification

- 3,108 unittest tests pass in-tree (3,062 at Round 75 + 46 new across
  the four Round 76 test modules), and the full suite passes again from
  a clean extraction of this ZIP.
- pip-audit clean; ruff E9,F clean; JS syntax gate clean; token/layout
  sync clean.
- Still not run (unchanged from previous rounds): Playwright/Chromium
  browser suites (download approval outstanding — not retried), CI
  (no git remote), Windows/WebView2/MT5 native acceptance — see
  `documentation/LOCAL_DEMO_ACCEPTANCE.md`. The bootstrap token
  exchange and WebView settings pins especially want a native pass.
