# BTCUSD Desktop — Complete Package, Round 81

Engine version: 3.9.102-btc (unchanged). Round 81 implements
the Round 81 improvement audit's five bundles in the order
aan picked ("All of it, in sequence"): the anchor fix, the
skip-link + guard completion, the backtest-core tranche, the
type scale, and housekeeping. No production behaviour
changes except the skip link's text colour token (Bundle 2);
Bundles 1 and 3 are test-side, Bundle 4 is a value-preserving
CSS tokenization, Bundle 5 removes one redundant CSS rule
and widens a syntax check.

## Bundle 1 — The load-coupled flakes, diagnosed and closed

Three rounds of packaging runs were burned by rotating
failures in the live-history/web-cycle tests (v3_9_21/22/36/
38): green standalone and in plain full runs, failing only
inside long instrumented or contended runs, always with the
cycle reporting a history-stage state instead of the staged
one. The Round 81 audit proved the mechanism: the fixture
module sets `FIXTURE_ANCHOR = pd.Timestamp.now(tz='UTC')`
ONCE at import (test_v3_9_21 line 24); every fixture candle
ends there; the production freshness gates judge the candles
against the wall clock at execution time, so in a 164–342s
run the fixtures are minutes old and correctly judged STALE.
Failure counts scaled with run duration (2 at 145s, 5 at
164s, 13 at 342s), and aging the anchor artificially
reproduces the failures deterministically while re-anchoring
cures them.

Fix: a `fresh_anchor(case)` helper hoisted into
test_v3_9_21 (the pattern test_v3_9_71 already used locally)
re-anchors at setup and restores afterwards; applied to
LiveHistoryTests and WebScannerHistoryTests (v3_9_21),
ExistingWorkerBoundaryTests (v3_9_36) and
LegacyResolutionTests (v3_9_38). test_v3_9_22's module-level
NOW has the same defect and got a sibling `_fresh_now`
helper across its four classes. The deliberate aged-anchor
tests (v3_9_81 patches the anchor inside the test) and
v3_9_71 are untouched. Verified by inversion: with the
anchor pre-aged 10 minutes before the run, the four affected
files pass all 180 tests — the configuration that failed
before. No production code, no assertion changes. This
supersedes Round 80 Bundle 2's framing: the wait budgets
widened there were treating a symptom; the cause was the
fixture clock.

## Bundle 2 — Skip link fixed; the colour guard now scans shared.css

The audit's V1: `.skip-link` in shared.css paired
`color:#051018` with `background:var(--cyan)` — Round 79's
dashboard-button defect exactly, measuring 3.22:1 in light
mode (10.12:1 dark) for a 14px bold keyboard-focus element.
It survived three rounds of guards because the colour guard
scanned the views, shared_layout.css and trade_setup but
not shared.css, where token definitions and component rules
live in one file. The rule now uses `var(--on-accent)`
(5.95:1 light, 9.65:1 dark), fixed at the source and
re-synced into all six views, and ColorLiteralTests scans
shared.css with the :root definition blocks stripped —
definitions legitimately hold hexes; component rules may
not. The strip is sanity-checked by the guard itself.

## Bundle 3 — backtest.py 74% → 96%, floor 85

tests/test_round81_backtest.py (40 tests, ~0.25s) drives the
module's real seams: `scan_all` stubbed at backtest's own
namespace and `filter_confirmed_entries` at its home module
walk the run() loop (valid trades, confidence/NEUTRAL/NaN/
text/geometry rejections, exact-event dedupe, detector
failure aborting the run); every `_simulate` arm directly
(BUY/SELL × gap-through-stop, intrabar stop, target, expiry
marking to last close); all six detect_regime labels with
frames crafted and measured per arm; confluence_score
categories and grades; analyze_results validation;
monte_carlo validation; data_fingerprint; and run_backtest
end-to-end against a fake feed. One assertion was corrected
against the source during the tranche: analyze_results'
`total_trades` counts DECIDED trades by design (line 646),
so the all-expired case expects 0. backtest.py joins
scripts/check_coverage_floors.py at 85 (measured 96%
full-suite); the floors script's own test fixture gained
the new module (a missing entry is itself a violation).

## Bundle 4 — Type scale

Typography was the last unsystematized visual family: 21
distinct font-size values, 7–17 per view. A 16-step scale
(--fs-10 … --fs-36, named by value) now lives in shared.css
and 714 declarations — `font-size` properties and `font:`
shorthands — were converted at the sources and in every
view, then re-synced. Six one-off sizes (17/19/21/23/25/
34px, eight declarations) folded to the nearest step within
2px; all other sizes kept their exact rendered value. Found
during the sweep: a prior --fs-1..--fs-5 ladder sat in the
same token block with zero usages anywhere — defined but
never swept to, which is how the literals accumulated; it
was removed, leaving one scale. Guard: FontSizeTests — no
literal font sizes in view/shared CSS, the guard's scale
set must equal the shared.css definitions, and every step
must be used. Inline style= attributes and JS-set sizes
remain outside the guard's scope, as with the colour guard.

## Bundle 5 — Housekeeping

check_js_syntax.py now parses backtest_shared.js (16
blocks/files) — the oldest shared JS file was the only one
without a syntax guard. Nav CSS: the light-scoped
`:root.light .app-navigation a:hover` rule in shared.css
duplicated the layout source's unscoped rule with the
identical declaration; removed as rendering-neutral (the
remaining shared.css nav rules are genuine light overrides,
and .app-routes lives only in shared_layout.css — measured,
the duplication was this one rule). Radar aria (audit V3):
an element-level pass over static and JS-generated controls
found no named gaps — all six buttons carry text or an
aria-label and every input is labelled; radar's low count
reflects a simpler page, the correction Round 79 recorded.
No change was made rather than inventing work.

## Validation

- Full suite: 3,289 tests OK in-tree (62s) and from a clean
  extraction of the shipped ZIP under coverage (3,289 OK,
  104s; backtest.py 96% on the shipped artifact).
- Bundle 1's verification, run on the shipped extraction:
  the full suite with the fixture anchor pre-aged 10 minutes
  before the run — the configuration that produced 13
  failures at Round 80 — now shows ZERO failures in the
  entire live-history family. Three test_v3_9_18
  process-lock tests failed in that same run under
  contention; they pass standalone (5 tests, 2.4s) and are a
  separate, pre-existing multiprocess timing sensitivity
  (noted since the Round 79 audit), unrelated to the anchor
  defect and untouched by this round's changes.
- Integrity: both SHA-256 manifests verify from the
  extracted tree (root 7 entries, engine 283 files).
- Determinism: two consecutive builder runs produce
  byte-identical ZIPs (722 files; hash in the delivery
  note).
- Gates: ruff clean; pip-audit clean (environment audit);
  JS syntax OK (16 blocks/files); coverage floors pass with
  backtest.py at its new 85 floor (measured 96%).
- Not run (unchanged, user-gated): Playwright/Chromium,
  CI (the repo still has no git remote), Windows/WebView2/
  MT5 native acceptance. Bundle 2's fix is one more reason
  the native light-mode pass earns its keep: the skip-link
  defect was invisible to every automated check until the
  audit measured it.
