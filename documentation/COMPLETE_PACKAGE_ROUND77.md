# BTCUSD Desktop — Round 77 package notes

Engine **v3.9.102-btc** (unchanged). Round 77 is the audit-driven
follow-up to Round 76: the Round 77 improvement audit re-verified the
Round 76 tree and found that several of Round 76's own changes carried
defects. All six bundles were picked and implemented in sequence
(commits `b23e8aa`, `f8acee0`, `f9f6426`, `612c6f4`, `a85d4d4`,
`e92abad`, tag `round77`). **3,156 tests pass** (3,108 at Round 76;
+48 new), in the tree and from a clean extraction of this ZIP;
integrity verification (engine + application manifests) passes from
the extraction, whose status reports build=Round77.

## Bundle 1 — Corrections pack

- **Server start-up crash fixed (audit A1).** Round 76's print→log
  conversion used the logger 9 lines before defining it inside the
  database-import guard: with a broken DB layer, `import server`
  raised NameError and the app did not start instead of degrading.
  The logger now precedes the guard; a subprocess regression test
  pins the degraded path (`DB_AVAILABLE=False`).
- **Ruff is gated in the release builder** (was CI-only, and CI has
  never run — the repo has no remote). The tree is E9,F-clean.
- **State bundles hardened.** Import now rejects path-traversal
  arcnames (`trading/demo-risk-../../../x.json` previously escaped
  the state dir); DEMO risk anchors are collected from the engine
  data dir where `auto_trader.py` actually writes them (Round 76
  globbed the runtime dir and silently omitted them; legacy
  `trading/` arcnames still import). Verify gates the FORMAT version,
  duplicate/unlisted entries, and size/ratio caps before reading
  payloads. The docstring states plainly: integrity is not
  authenticity — anyone can rebuild a self-consistent bundle.
- **Support-bundle scrubber extended**: emails, `account=`/`login=`
  forms, Windows home paths and usernames, multi-word server names,
  equity/margin figures, and IP addresses are now redacted; each
  pattern is test-pinned.
- Builder README/START_HERE round gates fail closed; `*.zip` bundles
  and `backtest_results.json` are generated state and never ship.
- Dashboard Chart.js defaults moved to token values (`#b3c2d2` /
  `#5b7a99` after Bundle 5); the old pair measured 2.18:1.
- **Correction to the audit (A10):** `btClear`/`runMiniBacktest` were
  reported dead; they are exercised by Node harness tests and were
  kept. Only `_dbPill`/`btExportJSON` were actually removed.

## Bundle 2 — Trust, finished

- **Bundles are reachable by users**: `python -m state_bundle
  export|verify|import`, `python -m support_bundle DEST.zip`, and a
  desktop **Backup & Support** menu (Back up state… / Save support
  bundle…) with dialog feedback. START_HERE's upgrade procedure is
  rewritten around export → verify → import. Import writes with
  O_EXCL and reports partial imports explicitly instead of silently
  overwriting.
- **CSP reporting exists now**: `POST /csp-report` collects
  report-only violations; the policy carries `report-uri
  /csp-report`; count + last 5 appear in `/api/system/status`. (CSP
  stays Report-Only this round — enforcement was explicitly out of
  scope.)
- **Standalone trust model closed**: a per-process local mutation
  token is generated in the server's `__main__` only — Origin-less
  mutations must present it; a DNS-rebinding Host guard covers
  `/api/*`; the remote read gate now covers all paths, not just
  `/api/*`. API errors pass through `_public_error()`, which strips
  filesystem paths (15 call sites). The DesktopHost bootstrap code is
  now check-and-set under a lock with a 900 s TTL.

## Bundle 3 — Cycle efficiency

- The paper loop captures a **light publication snapshot**: heavy
  payload keys (candles, radar, candle matrix, fib/SMC/MA-RSI
  research) are replaced with `{}` instead of being deep-copied every
  cycle; `PaperBook.process` reads only scalars (verified against
  `paper_book.py`).
- `atomic_json_write` skips the write+fsync when the on-disk content
  is byte-identical (it reads the actual file — no in-process cache
  to go stale).
- MT5 symbol resolution has a **negative cache** (failed resolution
  cached 5 s per connection generation) — an unavailable symbol no
  longer costs ~1.1 s of sleeps per call.
- Server-loop intelligence export parity with the scanner (real
  `build_intelligence(...)` output and the actual filtered set
  instead of `{}`/`{}`), and the quote-expiry threshold is unified
  on `health_monitor.DEFAULT_MAX_TICK_AGE_SECONDS = 30`.

## Bundle 4 — One Backtest

- **Workspace adopts the shared publication guard** (it was the only
  view not loading `publication_guard.js`, and its inline gate had
  diverged — it never checked `quote_age_seconds` or the ready
  flag). It now loads the shared guard, marks fetches, and its
  `isCurrent()` combines its own rules with `PublicationGuard.gate()`
  — fail-closed. A Node test executes the real `isCurrent` against
  the real guard.
- **Honest scope note (audit C1):** the audit's "~150 near-identical
  dashboard/backtest lines" are parallel implementations with
  different names *and* contracts (dashboard `btFR` throws on
  non-finite input; backtest `fR` does not). Only the byte-identical
  code was deduplicated — `btEscape` and the pointwise median now
  live once in `backtest_shared.js`, served at `/backtest-shared.js`.
  A full renderer unification means rewriting one page's panel and
  is recommended as its own round; it was not attempted here. All 5
  Node harnesses were re-pointed to page+shared text with assertions
  unchanged.
- **Backtest data fingerprint**: `backtest.data_fingerprint(df_map)`
  (SHA-256 over sorted timeframes' index + OHLC hash bytes) is
  stamped by both the server worker and the legacy writer (which
  shares the results file and stamped nothing); `/api/backtest/
  results` surfaces derived `provenance {engine, data_fingerprint}`
  (null for pre-fingerprint files; `ready` semantics unchanged).
- The never-run browser fixture `tests/browser_v3_9_92.cjs` models a
  workspace gate without `quote_age_seconds` — fixture divergence
  noted, not a contract.

## Bundle 5 — Visual Bundle B

- **One light theme, everywhere.** `shared.css` gains the complete
  `:root.light` token set (the terminal cascade winners, extended to
  every shared token including the new `--chart-*` pair set); the
  terminal's four conflicting `:root.light` blocks are deleted and
  its canvas palette now reads the `--chart-*` tokens through a
  cached computed-style palette invalidated on toggle. One deliberate
  deviation: the light `--shadow` is the soft shadow, not the
  `transparent` value two of the four terminal blocks accidentally
  won with.
- **Every view has the theme toggle** (dashboard, backtest, radar,
  workspace, trade setup): early-apply script (no flash), nav
  button, shared `btcusd_theme` localStorage key. Dashboard/backtest
  palettes became refreshable `readPalette()`; Chart.js defaults
  follow `--muted`/`--bdr`; open charts re-render on toggle.
- `--bdr`/`--line` raised `#40556b` → `#5b7a99` (2.40:1 → 4.13:1 on
  `--bg`, 3.09:1 on `--panel2`). A computed contrast suite pins AA
  text pairs and the 3:1 border floor in both themes. Token-equal
  hex literals in view CSS became `var(--token)` (47 sites); radar
  card surfaces map to `var(--bg1)`. Residual: view-specific literal
  shades (focus outlines, accent tints) remain per-view design debt,
  mostly in radar.
- Backtest strategy table is **sortable** (Strategy/Trades/Win
  Rate/Total R/Avg R; click toggles direction, `aria-sort`,
  `scope="col"` on all 7 headers; order preserved until first
  click). The dashboard toast close is a real `<button>` (was a
  span); the workspace chart canvas gained `tabindex="0"`.
- **Correction to the audit (C8):** the dashboard diagnostics dialog
  already had a Tab trap and focus guard — no change was needed or
  made there.

## Bundle 6 — Platform & verification

- **Dependencies modernised** (full suite green on the new set
  before the pins moved): pandas 2.2.3 → **3.1.1**, numpy 2.1.3 →
  **2.5.5**, scipy 1.14.1 → **1.18.1**, flask-cors 6.0.0 → 6.0.5.
  Notices updated in the same commit; pip-audit clean.
- **Coverage measured at last: 79%** of production statements
  (13,831). `coverage==7.17.4` is a dev dependency; Linux CI runs
  the suite under coverage with a `--fail-under=75` ratchet floor.
- **CI parity**: the Windows job gains the token-sync, JS-syntax,
  ruff and pip-audit gates (auditing the full desktop requirements);
  actions are **SHA-pinned** (checkout v4.2.2, setup-python v5.5.0 —
  SHAs read from the GitHub API); the workflow runs with
  `permissions: contents: read`. CI has still never executed — the
  repo has no git remote; that remains the user's step.
- **Reproducible ZIPs**: sorted entries (already), DOS-epoch
  timestamps, fixed permissions and compression level — two builds
  of the same tree are byte-identical (test-pinned); the builder
  prints the sha256 and writes a `.sha256` sidecar.
- Shared Node harness (`tests/node_harness.py`) now owns function
  extraction and the `node -e` runner for the page suites
  (assertions unchanged).

## Safety boundary (unchanged)

Auto-trading remains **DEMO-only**; REAL and CONTEST accounts are
blocked; the app starts DISARMED. No engine, safety-gate or
execution-path behaviour changed in this round.

## Still not run / not accepted

- Playwright/Chromium browser suites — never run (download approval
  outstanding; not retried).
- CI — written and now parity-complete, but never executed (no git
  remote).
- Windows/WebView2/MT5 native acceptance — the bootstrap exchange,
  WebView policy pins and the new desktop menu especially want the
  native pass in `documentation/LOCAL_DEMO_ACCEPTANCE.md`.

## Deliberate non-changes

- CSP stays Report-Only (enforcement needs a real deploy's data —
  the new collector now gathers it).
- Scan-interval defaults (8 s/10 s) not unified; full backtest
  renderer unification deferred to its own round (see Bundle 4);
  per-view literal-shade polish beyond token-equal values deferred
  (see Bundle 5 residuals).
