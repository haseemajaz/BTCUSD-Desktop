# BTCUSD Desktop — Round 98 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-14
**Baseline:** Round 97 shipped + published package (tag `round97`),
3,677 tests, CI green on Linux + Windows.

Round 98 is the single artifact-honesty bundle (A only) from the
Round 98 improvement audit. Round 96 (2026-12-12) had confirmed
the feature surface converged with evidence and shipped nothing;
Round 97 shipped one small display-honesty bundle and the surface
was declared converged again. The Round 98 audit honoured aan's
explicit re-request with a tightly scoped re-study: baseline
re-verified, dependencies re-checked live (all current), new
adversarial ground probed — including the packaging wart Round 97
had flagged and left open, the Round 97 surface itself, and areas
neither earlier study covered — and any genuinely new candidate
held to the post-convergence bar. Three verified small findings
shared one theme — "the shipped artifact says exactly what it
is" — and each is a real gap a user or a verifier could notice,
so they ship as one small bundle; inventing B/C/D around them
would have been churn, so there are none. Safety boundaries are
unchanged throughout: DEMO-only execution, REAL/CONTEST blocked,
starts DISARMED, no engine, safety-gate, freshness-gate,
readiness, or execution-path changes. Webhook per-event
selection, audit-log rotation, CSP enforcement, a real README
screenshot, and Esc-to-cancel in the trade-setup popup remain
the owner's choices and are not built. The MetaTrader5 pin
(5.0.4424), pywebview (5.4), and the Playwright dev pin are
deliberately unchanged, deferred to their existing gates. Apart
from this bundle, the feature surface remains converged until
an unlock lands (Windows native acceptance, Playwright
approval, or one of the excluded decisions above).

## A — Artifact-honesty completions

**A1 — Engine manifest excludes generated state.** The Round 97
ZIP shipped an engine `MANIFEST_SHA256.txt` with 327 entries,
including `backtest_run_history.json` and
`backtest_run_history.json.lock` — generated state the builder
deliberately excludes from the ZIP — so an engine-manifest check
from a fresh extraction failed on the first missing entry
(root manifest still passed 7/7). Root cause: the manifest
regenerator hashed every file under `application/engine/` except
its own exclusion lists, but never applied the
`GENERATED_NAMES` / `GENERATED_SUFFIXES` exclusion the ZIP
builder uses. `regenerate_engine_manifest()` now skips anything
the shared `_is_generated_state` predicate flags, so the two
exclusion sets can never disagree again. The manifest drops from
327 to 326 entries — the two generated entries leave, and the new
Round 98 test file joins — and `verify_manifest(ENGINE)` passes from a
fresh extraction as well as in-tree. No change to what ships in
the ZIP, to the root manifest, or to the bundle contract
(generated state stays importable/restorable as before). Tests:
a builder test regenerates a manifest over a synthetic engine
tree holding generated state and asserts none of it is listed,
plus a test that the manifest and ZIP exclusions agree through
the shared predicate; the fresh-extraction verification now
checks the engine manifest too.

**A2 — Dashboard alert log DOM trimmed with its array.** `addLog`
in `dashboard.html` capped the in-memory array at 80 rows and
deduped on (name, timeframe) — but the cap and the dedupe
applied to the array only. The DOM node created per call was
never removed: a node probe showed 100 distinct signals leaving
80 array rows but 100 DOM rows, and re-firing the 10 evicted
pairs growing the DOM to 110 rows with the same signals shown
twice. After inserting the new row, `addLog` now drops trailing
rows while the log holds more than 80 children — the same bound
the array enforces — so array, dedupe, and DOM agree again and
an evicted pair cannot duplicate. No change to the 80 cap, the
dedupe key, or the `G.pSK` re-fire gating; no "Clear log"
button. Tests: the audit's node probe is now a unit test (100
distinct → 80 DOM rows; re-fire of evicted pairs → no growth;
re-fire of a pair still in the array → no-op), plus a static
check that the trim uses the same bound; JS syntax gate green.

**A3 — Sampling bound corrected to 1,001.** Round 97 (audit,
package doc, and the dashboard comment) stated the equity chart
samples to ≤1,005 points. The real bound is ≤1,001:
`_sample_equity(rows, cap=1000)` keeps at most {first, last, max
equity, min equity, min drawdown} (≤5) plus at most 2 points per
bucket, with `buckets = (1000-4)//2 = 498` — so at most
5 + 2×498 = 1,001 points, however large the series (verified
with the real function: 1,000 → 1,000 unsampled; 1,001 → 668;
2,000 → 800; 10,000 → 957; 100,000 → 999). Impact is docs-only:
the live caption uses the actual `sampled_points` /
`total_points` values, so what the user sees was always honest.
The dashboard comment now says 1,001, the 2,000-snapshot test
pins `assertLessEqual(..., 1001)`, and this doc carries the
corrected bound. No behaviour change.

Display and artifact state only. Routes stay at 42.

## Verification

- 3,683 tests (3,677 baseline + 6 new) in-tree under coverage
  and re-verified from the shipped ZIP's clean extraction;
  total coverage 94.2% under the CI command, all per-file
  floors pass (server 90.1% local, alert_visibility 95.4%,
  journal_insights 97.3%, paper_book 97.9%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green.
- ZIP integrity: root (7/7) + engine (326 entries) manifests
  verified from a fresh extraction; generated state (delivery
  log, run history, locks, databases) excluded from the ZIP;
  the ZIP's own hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
