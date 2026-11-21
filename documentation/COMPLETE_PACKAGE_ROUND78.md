# BTCUSD Desktop — Round 78 package notes

Engine **v3.9.102-btc** (unchanged). Round 78 is the audit-driven
follow-up to Round 77: the Round 78 improvement audit re-verified the
Round 77 tree (baseline reproduced exactly: 3,156 tests, all gates
green) and its headline finding was a defect in Round 77's own
headline claim. All six bundles were picked and implemented in
sequence (commits `9637123`, `2fbd286`, `42d975c`, `817af13`,
`c94011e`, `47fce15`, tag `round78`). **3,182 tests pass** (3,156 at
Round 77; +26 new), in the tree and from a clean extraction of this
ZIP; integrity verification passes from the extraction.

## Correction carried by this round

Round 77's notes claimed reproducible ZIP builds. That held for
`build_zip` in isolation but **not for the release pipeline**:
`build_release.py` runs ruff before zipping, `.ruff_cache/` was not
excluded, the shipped Round 77 ZIP contained 14 cache entries, and
consecutive builder runs produced different hashes. The delivered
Round 77 code was unaffected (an entry-level diff proved every
non-cache entry byte-identical), but the claim was wrong and is
corrected here and in Bundle 1's fix.

## Bundle 1 — Make the ZIP honest

- Tool artifacts (`.ruff_cache`, `.pytest_cache`, `.mypy_cache`,
  `htmlcov`, `.tox`, `.nox`, `.coverage*`) are excluded by the
  manifest regenerator, the zipper, **and** the post-build audit,
  which now rejects a finished ZIP containing them. A pipeline-level
  regression test mutates a ruff cache between two full builder runs
  and requires byte-identical ZIPs; packaging for this round ran the
  builder twice and compared hashes (see Validation).
- The browser-suite fixture models the post-Round-77 publication
  gate (`quote_age_seconds` present).
- `/csp-report` only counts bodies carrying a recognised CSP key —
  arbitrary local POSTs no longer inflate the counter.
- The standalone mutation-token comment in `server.py` now names the
  right place (generated in `__main__`, not `serve()`).
- Dev pins: ruff 0.8.4 → 0.17.6, pip-audit 2.7.3 → 2.10.1 (tree
  re-verified clean under both).
- `LOCAL_DEMO_ACCEPTANCE.md` gains the theme-persistence check
  (including the trade-setup popup's WebView2 storage behaviour).

## Bundle 2 — Cover the core

- A deterministic synthetic-regime test tranche drives every
  `patterns.py` detector over five seeded regimes (up/downtrend,
  range, volatile, breakout) and six timeframes: **patterns.py
  coverage 14% → 65%**, suite total **79% → 85%**.
- The tranche caught two real boundary defects, fixed minimally:
  `scan_all` raised `IndexError` on an empty frame (now returns
  `[]`), and `detect_indicators` — the only detector with no length
  guard — raised on a 1-bar frame (now returns `[]` below its hard
  indexing minimum of 2). No behaviour change for any input that
  previously worked.
- Per-file coverage floors are enforced in CI
  (`scripts/check_coverage_floors.py`: patterns ≥ 60, scanner ≥ 60,
  mtf_engine ≥ 50, playbook_strategies ≥ 50, server ≥ 80) so the
  aggregate can no longer dilute a core regression.
- The two 0%-covered diagnostic scripts (`diagnose_mt5_history`,
  `public_data_check`) gained import smoke tests (now 26% / 21%).

## Bundle 3 — Suite speed (profiling-first)

- Profiled before changing anything: in-suite, the worker-ownership
  file is 12.7s — the audit's 34.6s standalone figure was
  load-inflated (the sandbox throttles to 1.5 shared CPUs and
  subprocess-heavy files inflate worst). 40 of its 42 tests run in
  ≤ 0.1s; the cost was two subprocess tests paying a full server
  import each, and the signals test paid it twice.
- The signals test now exercises SIGINT and SIGTERM in one
  subprocess — per-round fresh workers and database, the shared stop
  event cleared between rounds, every per-signal assertion preserved
  (drain, handler restored, committed DB proof). File standalone:
  ~11.9s.
- **Not claimed:** a sub-30s suite. The remaining cost across the
  suite is interpreter/subprocess startup (Node harness files,
  ZIP-building tests) under CPU throttling. Sharing a persistent
  Node process across tests was rejected — the harnesses rely on
  fresh stub state per test.

## Bundle 4 — Light mode, pixel-complete

- The audit's 174 dark-literal structural declarations (backgrounds
  and text colours with luminance < 0.25) in view-owned CSS are
  mapped to design tokens by role: page bands → `--bg`/`--bg1`,
  panel bands → `--panel`/`--bg3`/`--panel2`, semantic tints →
  `--g3`/`--r3`/`--gd3`, dim slate text → `--muted2`, chromatic
  text → `--blue`/`--green`/`--amber`/`--red`. `shared_layout.css`
  was converted at the source and re-synced. Dark-mode shifts are
  band-preserving (nearest token by luminance); the visible change
  is that light mode now reaches these surfaces.
- Three literals are allowlisted with reasons, pinned by a test
  that also fails if an entry goes stale: `#000` text on
  theme-invariant accent fills, radar's `#1676df` primary-button
  brand gradient, `#082536` text on the arm button's bright-cyan
  fill. Remaining dark structural literals: 174 → 12, all
  allowlisted.

## Bundle 5 — Breakpoint consolidation

- 33 distinct `@media` widths snapped to the canonical scale
  documented in `shared_layout.css` (360, 480, 560, 650, 720, 760,
  800, 900, 980, 1050, 1200, 1279, 1390, 1600; 18 distinct values
  remain including scale+1 min-width partners, whose complementary
  pairing is preserved). Every snap moves a switch point by at most
  60px. A guard test fails on any off-scale width.
- No screenshots exist for this app; verification is the scale
  guard plus the full suite. The layout risk is bounded by the
  ≤ 60px rule and stated here rather than hidden.

## Bundle 6 — One Backtest, finished

Resolved by contract, in `backtest_shared.js` (loaded by both pages
before their main scripts):

- **Regime** (identical logic, different ids/classes): unified as
  `btRenderRegimeInto(data, recommendations, ui)`; each page keeps
  its name as a wrapper passing its container id and class map.
  Rendered output is byte-identical per page.
- **Monte Carlo** (identical validation, byte-identical note):
  `btMcMetadataValid` + `btMcEvidence` shared; page chart tails and
  fallback handling stay (they genuinely differ).
- **Summary stats**: `btValidateSummary` is the union of both
  pages' checks — safe because the stored summary has a single
  producer (`backtest.py`) that always emits `avg_loss_r` and
  `generated`. DOM writes stay per page (different field sets).
- **Equity**: `btEquityValues` (the dashboard's strict validator)
  now serves both pages; the backtest page gains the strict
  contract — a malformed stored curve throws instead of charting
  NaN points.
- **Formatters**: strict `btFR` (throws on non-finite) and `btCol`
  live in shared; the backtest page's loose `fR`/`col` are one-line
  aliases, so the non-strict formatter is gone.
- **Not unified, verified different contracts:** the strategies
  tables (WR-band verdict list vs sortable table with
  sample-size/avg_r badges) and the equity/MC chart constructions.
- All five Node harnesses re-pointed with assertions unchanged
  (helper/name lists extended to the shared functions; the v3_9_80
  summary fixture gained the two producer-guaranteed fields).

## Deliberate non-changes

- CSP stays Report-Only (enforcement needs the native pass).
- Scan-interval defaults are not unified across surfaces.
- Engine, safety gates (DEMO-only, publication, freshness) and the
  execution path are untouched. The app still starts DISARMED;
  REAL/CONTEST accounts remain blocked.

## Validation

- 3,182 unit tests pass in the tree and from a clean extraction of
  the shipped ZIP; integrity `run_all` passes from the extraction.
- Two consecutive full `build_release.py` runs produce
  **byte-identical** ZIPs (sha256 compared) — the Bundle 1 fix makes
  this the honest packaging check, and it is now the packaging
  gate for this round.
- Coverage: TOTAL 85%, patterns.py 65%, per-file floors pass.
- JS syntax gate (14 blocks/files), ruff E9,F gate, token-sync and
  breakpoint-scale guards all pass.
- Still not run: Playwright/Chromium browser suites (never run —
  the Chromium download approval has never been granted), CI (the
  repo still has no git remote), and Windows/WebView2/MT5 native
  acceptance, which remains the local checklist in
  `documentation/LOCAL_DEMO_ACCEPTANCE.md`.
