# BTCUSD Desktop — Round 101 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-15
**Baseline:** Round 99 shipped + published package (tag `round99`),
3,686 tests, CI green on Linux + Windows.

Round 101 is the single display-honesty bundle (A only) from the
Round 101 improvement audit. Round 96 (2026-12-12) had confirmed
the feature surface converged with evidence and shipped nothing;
Rounds 97, 98 and 99 each shipped one small bundle, and the
surface was declared converged again after each; Round 100
(2026-12-15) confirmed convergence again with evidence and shipped
nothing, recording one verified Low with its fix fully specified
for the next justified bundle. The Round 101 audit is the first
cycle under aan's standing instruction to run the do-it-all prompt
after every prompt: it honoured that in full but scoped tightly
to ground that can justify reopening — baseline re-verified,
dependencies re-checked live (all current), the Round 100 Low
weighed on its own merits, new adversarial ground probed
(empty-set behaviour in four places none of the five earlier
studies covered), and any genuinely new candidate held to the
post-convergence bar. Two verified small findings shared one
theme — "the panel says exactly what it shows" — and together
they are worth shipping; either alone would not have been (the
Round 100 Low on its own was judged too thin for a release
cycle, and this audit agrees with that judgement on its own
terms, exactly as the Round 98 audit bundled its manifest fix
as "not worth a round on its own — only bundled"). Inventing
B/C/D around them would have been churn, so there are none.
Safety boundaries are unchanged throughout: DEMO-only
execution, REAL/CONTEST blocked, starts DISARMED, no engine,
safety-gate, freshness-gate, readiness, or execution-path
changes. Webhook per-event selection, audit-log rotation, CSP
enforcement, a real README screenshot, and Esc-to-cancel in the
trade-setup popup remain the owner's choices and are not built.
The MetaTrader5 pin (5.0.4424), pywebview (5.4), and the
Playwright dev pin are deliberately unchanged, deferred to
their existing gates. Apart from this bundle, the feature
surface remains converged until an unlock lands (Windows
native acceptance, Playwright approval, or one of the excluded
decisions above).

## A — Display-honesty completions II

**A1 — Refresh the replay cache when the research widget is
re-shown (Round 100 R1, carried).** The Round 99 gate inside
`loadReplayStats` holds — 0 fetches while the research widget
is hidden — but re-showing the widget did not refresh the
replay cache, so setups rendered with replay stats as stale
as the hidden duration, for up to 2 minutes after re-show
(and if research was hidden at page load, the cache was empty
until the first tick after re-show). `resumeDashboardWidget`
now calls `loadReplayStats()` when `key==='research'` — one
line. The gate checks visibility, and at resume time the
widget is visible again, so the fetch proceeds; the cache is
cleared at the start of the fetch and refilled on success, so
re-show briefly clears then refreshes rather than serving
stale data. The existing `btLoadResults()` / `fetchRender()`
calls in the same function stay — they serve other panels.
No change to the 2-minute cadence, no change to the gate, no
change to the 1s header timers. Tests: a node test in the
Round 99 style — hidden, no fetch and the cache never
touched; re-show, one fetch and the cache filled; re-show on
the backtest tab, the same refresh plus `btLoadResults`.

**A2 — Surface the sample-adequacy verdict in the backtest
view.** The event backtester computes a sample-adequacy
verdict for every run — `adequate_sample` (bool, trades ≥
`minimum_sample_size`, default minimum 30) and
`minimum_sample_size` — and it flows through the whole
chain: `summarize()` returns both fields,
`/api/backtest/results` returns the report dict verbatim,
and `summarize_run` stores `adequate_sample` in the run
history. But the backtest view never rendered either field
(zero hits anywhere in `backtest.html`): at a small nonzero
sample the view showed the win rate with no adequacy marker
at all, so a 3-trade run at 100% win rate displayed exactly
like a 300-trade run at 100%, except for the trade count in
the status line. The summary line now appends an adequacy
fragment when the report carries a boolean
`adequate_sample` and a safe-integer `minimum_sample_size`
— " · Sample: inadequate (3 of minimum 30 trades)" or
" · Sample: adequate (N ≥ 30 trades)" — via a new
`btStatusLine` helper (which `loadResults` now uses) and a
`btAdequacyFragment` helper. Nothing is rendered when the
fields are absent (legacy reports lack them; the validator
treats them as optional). At zero trades the view is careful
as before — cards read "N/A" and the line says "no
performance evidence" — with the inadequacy fragment
appended. No change to the adequacy semantics, the minimum
(30), or any metric; no adequacy badge on the history table
or compare view. Tests: a static check that the summary
branch references both fields, plus a node test of the
status-line helper — small sample inadequate, adequate
sample, zero trades still showing "no performance evidence",
legacy report with no adequacy fragment. The
`loadResults` node-test harness in
`test_v3_9_42_backtest_lifecycle.py` (shared by the
drain-ownership tests) now also extracts the two new
helpers, so the existing lifecycle tests keep running the
real summary line.

No other behaviour changes. Routes stay at 42.

## Verification

- 3,691 tests (3,686 baseline + 5 new) in-tree under coverage
  and re-verified from the shipped ZIP's clean extraction;
  total coverage 94.2% under the CI command, all per-file
  floors pass (server 90.1% local, alert_visibility 95.4%,
  journal_insights 97.3%, paper_book 97.9%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green.
- ZIP integrity: root (7/7) + engine (328 entries) manifests
  verified from a fresh extraction; generated state (delivery
  log, run history, locks, databases) excluded from the ZIP;
  the ZIP's own hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
