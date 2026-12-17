# BTCUSD Desktop — Round 113 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-18
**Baseline:** Round 108 shipped + published package (tag `round108`),
3,712 tests, CI green on Linux + Windows.

Round 113 is the single tooling-currency + display-honesty bundle
(A only) from the Round 113 improvement audit. Round 96
(2026-12-12) had confirmed the feature surface converged with
evidence and shipped nothing; Rounds 97, 98, 99, 101, 104 and 108
each shipped one small bundle, and the surface was declared
converged again after each; Rounds 100, 102, 103, 105, 106, 107,
109, 110, 111 and 112 (2026-12-15/17) confirmed convergence again
with evidence and shipped nothing — Round 109 recording the "Week"
retention-note follow-up (W1) with its fix fully specified, and
explicitly setting the trigger: it should ride along when "a
second genuine finding joins it". That condition is now met: ruff
0.17.8 was released 2026-12-17, the first pinned-dependency drift
in the whole series — every round since 96 had reported "nothing
to bump — the moving dimension is still not moving" — and the
unlock list names exactly this event ("a dependency or platform
event: a pin going stale"). The Round 113 audit is the next cycle
under aan's standing instruction to run the do-it-all prompt after
every prompt: it honoured that in full but scoped tightly to
ground that can justify reopening — baseline re-verified,
dependencies re-checked live, the carried W1 weighed on its own
merits, new adversarial ground probed (four areas none of the
seventeen earlier studies covered), and any genuinely new
candidate held to the post-convergence bar. Two small verified
items, each with a specified fix and a specified test — the same
shape as the A-only bundles Rounds 97, 98, 99, 101, 104 and 108
shipped, and Round 99 in particular paired a CI tooling bump
with a small display fix. Inventing B/C/D around them would have
been churn, so there are none. Safety boundaries are unchanged
throughout: DEMO-only execution, REAL/CONTEST blocked, starts
DISARMED, no engine, safety-gate, freshness-gate, readiness, or
execution-path changes. Webhook per-event selection, audit-log
rotation, CSP enforcement, a real README screenshot, and
Esc-to-cancel in the trade-setup popup remain the owner's choices
and are not built. The MetaTrader5 pin (5.0.4424), pywebview
(5.4), and the Playwright dev pin are deliberately unchanged,
deferred to their existing gates. Apart from this bundle, the
feature surface remains converged until an unlock lands (Windows
native acceptance, Playwright approval, or one of the excluded
decisions above).

## A — Tooling currency + display-honesty completions V

**A1 — ruff 0.17.7 → 0.17.8 (this study's D1).** Ruff 0.17.8 was
released 2026-12-17; the repo pinned 0.17.7 in three places
(`requirements-dev.txt`, both CI jobs, and the local venv), and
`test_tool_pins_bumped_everywhere`
(tests/test_round92_presentation.py) asserts the 0.17.7 pin, so a
bump had to update the test's expected string too. All three pins
are now 0.17.8 and the test asserts `"ruff==0.17.8"` present and
`"ruff==0.17.7"` absent in both files. The 0.17.8 changelog is
preview rule-category reorganisation plus lexer/formatter/parser
bug fixes; none of it touches the gate's selected rules (`E9`,
`F`, `B904`, `B905`, `B007`), and the gate uses an explicit
`--select`, so no new default rule can reach it — but that claim
is verified by running the gate under 0.17.8, not by reading the
changelog, and the gate passes. No rule-select change, no preview
mode, no other tool pin touched (coverage 7.18.0 and pip-audit
2.10.1 are current).

**A2 — Retention note on the "Week" range (carried W1 from Round
109).** The retention note was gated to "All" only, while the API
fields (`retention_truncated`, `retention_oldest_utc`,
`retention_cap`) already exist for every range — and a week of
snapshots can exceed the 10,000 cap, so the retained window would
cover less than 7 days while labelled "Last 7 days" (worst
realistic steady-state gap: 80 minutes of missing coverage out of
7 days, 0.79%). The gating is extended one line each:
dashboard.html (`paperEqRange === 'all'` → include `'week'`) so
the summary and canvas aria-label carry the retention note when
the Week range is truncated, and paper_book.py (`range_name ==
"all"` → include `"week"`) so the CSV header states it. No server
change. No cap change, no repair of discarded snapshots, no
session-range note (unreachable: max 1,440 snapshots in 24h).
Tests: a new test file in the Round 91/93/108 style — the Week
CSV header states the retention when truncated and not otherwise,
and the truncated week series exposes the retention fields; a
node test in the Round 99/101/104/108 style — a truncated week
payload shows the note in the summary and the aria-label, a
non-truncated week payload does not, and the "All" behaviour is
unchanged.

No other behaviour changes. Routes stay at 42.

## Verification

- 3,718 tests (3,712 baseline + 6 new) in-tree and re-verified
  from the shipped ZIP's clean extraction; total coverage 94.21%
  under the CI command, all per-file floors pass.
- Ruff 0.17.8 gate (E9,F,B904,B905,B007), design-token sync, and
  JS syntax gates green.
- ZIP integrity: root (7/7) + engine (331 entries) manifests
  verified from a fresh extraction; generated state (delivery
  log, run history, locks, databases) excluded from the ZIP;
  the ZIP's own hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
