# BTCUSD Desktop — Complete Package, Round 80

Engine version unchanged: **3.9.102-btc**. Round 80 is the
implementation of the Round 80 improvement audit (baseline
re-verified first from the shipped Round 79 extraction: 3,217
tests green, integrity OK, pip-audit clean, zero git remotes).
The user picked "All of it, in sequence".

## Bundle 1 — Light text finished

The audit's headline was the light-mode defect class Round 79's
on-accent fix only began: a classifier paired every hex `color:`
declaration in page CSS with its effective background and found
72 declarations under 3:1 in light mode; 13 were rescued by
shared.css `:root.light` overrides, ~59 were genuinely broken
at 1.0–1.7:1 — the `.app-routes` current-page label in four
views (the override family covered `.app-navigation`, not
`.app-routes`), dashboard's diag/chart/right-panel chrome,
backtest's run button and back-link, radar's filter/empty/
primary states, workspace's table headers and brandmark, the
terminal's active chips, the plain link colour #99c8ff (1.59:1
on the page background), and the dashboard tint pairs.

91 declarations were tokenized by role at source (including
shared_layout.css, re-synced): primary near-whites → `--text`,
secondary → `--muted`/`--muted2` by luminance band, links and
bright blues → `--blue`, tints → `--amber`/`--green`, and text
on chromatic accent fills → `--on-accent` (which also retired
the dark guard's `#000` allowlist entry). The only remaining
hex in any `color:` declaration is `#082536` on the
trade-setup arm button, whose bright-cyan fill is fixed in both
themes by design. The literal guard gained `ColorLiteralTests`
with stale-entry checking, so this family cannot regress
silently.

## Bundle 2 — Steady suite

Round 79's packaging evidence: across five full runs on a
contended machine, failures rotated through two test files
while everything else stayed green.

- `test_v3_9_36_web_workers`: the demonstrably load-coupled
  WAIT budgets were widened — subprocess timeouts 15/30s → 60s
  (the import-boundary test had ERRORed on a 15s interpreter
  startup budget under load), outcome joins/waits 1–2s → 10s.
  No assertion changed; the budgets that are themselves the
  subject under test (`stop(0)` drain semantics, the
  mocked-clock join budgets) are untouched.
- `test_v3_9_38`'s web-cycle test was investigated and
  deliberately NOT changed: it passes 3/3 under synthetic
  4-way CPU load and its cycle is driven synchronously with
  the heavy stages stubbed, so no test-side budget explains
  its full-suite flakes. It flaked again during this round's
  coverage-instrumented runs (together with the v3_9_36
  detector-failure cycle test), never in a plain run; the
  failure shape — the cycle reporting a history-stage state
  instead of the expected later stage — is recorded here as
  an open observation. Intra-suite contention and a
  minute-boundary race in the freshness fixtures are the
  remaining hypotheses; no fix is claimed.

## Bundle 3 — Cover the scanner

scanner.py was the last core module under 75% (64%, 202 of 554
statements missed): the standalone scanner's own loop is a
different loop from the server's, and the suite barely drove
it. `tests/test_round80_scanner.py` (22 tests) drives the
AST-isolated BTCUSDScanner (the v3_9_22 harness pattern,
collaborators stubbed at the module-global seam): the loop's
tick-failure entry branches, one full successful cycle
(history refresh, detector pass, publication qualification,
export snapshot, tail sleep), `_record_latest_candle` and its
guards, `_fetch_htf_data`, the history-notice audit write,
`_handle_scan_failure`'s persist-failure / dash-failure /
tenth-failure-reconnect paths, `_start_runtime`'s stop guards
and dashboard branch, `_connect_with_retry`'s stop-during-wait
return, `_refresh_account`'s invalid snapshot, the
final-entry-check timestamp rejection, and the CLI surface
(`parse_args` exec'd from its AST — scanner.py cannot be
imported without MetaTrader5 — plus the `__main__` config
block run against a stub scanner).

Full-suite coverage: **scanner.py 64% → 88%** (67 missed;
remaining: the per-pattern alert/trade block and the periodic
status counters). Its per-file floor rises 60 → 70. No core
module now sits under 70%.

## Bundle 4 — Theme core

Six divergent toggleTheme bodies (159–549 chars) and two
readPalette bodies unified: new `theme_shared.js`, served at
`/theme-shared.js` (route + no-store exemption mirroring
`/backtest-shared.js`), holds the one persisted toggle, the
union palette read, and the Chart.defaults refresh the
dashboard and backtest duplicated verbatim. Each served view
loads the core and registers only its refresh tail via
`window.__onThemeToggle`. trade_setup keeps its local toggle
by design (standalone document, own token block, raw HTML to
WebView2). The Round 76 palette assertions re-pointed to the
shared file; `tests/test_round80_theme_core.py` (6 tests)
guards the structure; the JS syntax check now parses the new
file. The route was verified live through the Flask test
client (200, no-store).

## Validation

- **3,247 tests pass from a clean extraction of the shipped
  ZIP** (126s), and the package integrity check verifies from
  the extraction (root manifest 7 entries, engine manifest
  282 files, both OK). The in-tree plain run was also fully
  green (3,241 before Bundles 3–4's tests landed).
- The coverage-instrumented runs remain the flaky environment
  (Bundle 2's open observation): the final instrumented run
  (164s) showed the two known load-coupled cycle tests, one
  real lint defect in a new test file (unused import — fixed),
  and two artifacts of packaging label edits landing mid-run;
  every one is green in the plain and extraction runs and on
  standalone re-run.
- Coverage (full suite): scanner.py 88%, server.py 85%,
  patterns.py 72%; per-file floors pass, including scanner's
  new 70.
- Release built twice with byte-identical output; the full
  suite and the package integrity check were re-run from a
  clean extraction of the shipped ZIP.

## Still open (unchanged)

Playwright/Chromium browser suites have never run (no fresh
approval); CI has never run (the repository still has no git
remote — a user action); Windows/WebView2/MT5 native
acceptance remains the user's local step
(`documentation/LOCAL_DEMO_ACCEPTANCE.md`). Bundle 1's fixes
make the native light-mode pass more valuable: the defects it
fixed were invisible to every automated check until the audit
measured them. Deliberate non-changes stand: CSP stays
Report-Only, scan-interval defaults are not unified, and the
engine, safety gates and execution path are untouched —
auto-trading remains DEMO-only and the app starts DISARMED.
