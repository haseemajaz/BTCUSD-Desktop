# BTCUSD Desktop — Round 108 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-16
**Baseline:** Round 104 shipped + published package (tag `round104`),
3,697 tests, CI green on Linux + Windows.

Round 108 is the single display-honesty bundle (A only) from the
Round 108 improvement audit. Round 96 (2026-12-12) had confirmed
the feature surface converged with evidence and shipped nothing;
Rounds 97, 98, 99, 101 and 104 each shipped one small bundle, and
the surface was declared converged again after each; Rounds 100,
102, 103, 105, 106 and 107 (2026-12-15/16) confirmed convergence
again with evidence and shipped nothing — Round 105 recording one
verified Low with its fix fully specified for the next justified
bundle, and explicitly setting the trigger: the Low should ride
along when "a second genuine finding joins it". That condition is
now met. The Round 108 audit is the sixth cycle under aan's
standing instruction to run the do-it-all prompt after every
prompt: it honoured that in full but scoped tightly to ground
that can justify reopening — baseline re-verified, dependencies
re-checked live (all current), the Round 105 Low weighed on its
own merits, new adversarial ground probed (four areas none of the
twelve earlier studies covered), and any genuinely new candidate
held to the post-convergence bar. Two verified Lows, both
display-honesty, both with a specified fix and a specified test —
the same shape as the A-only bundles Rounds 97, 98, 99, 101 and
104 shipped. Inventing B/C/D around them would have been churn,
so there are none. Safety boundaries are unchanged throughout:
DEMO-only execution, REAL/CONTEST blocked, starts DISARMED, no
engine, safety-gate, freshness-gate, readiness, or execution-path
changes. Webhook per-event selection, audit-log rotation, CSP
enforcement, a real README screenshot, and Esc-to-cancel in the
trade-setup popup remain the owner's choices and are not built.
The MetaTrader5 pin (5.0.4424), pywebview (5.4), and the
Playwright dev pin are deliberately unchanged, deferred to their
existing gates. Apart from this bundle, the feature surface
remains converged until an unlock lands (Windows native
acceptance, Playwright approval, or one of the excluded decisions
above).

## A — Display-honesty completions IV

**A1 — Equity "All" range states its retention truncation (Round
105 R1, carried).** After 10,002 snapshots the "All" range
reported 10,000 points under the label "All snapshots", its first
point the third snapshot, `change_r` 9.999R vs the true 10.001R,
with no retention note in the panel summary or the CSV header —
reachable in roughly a day of active running with an open paper
trade. The API now exposes `retention_truncated`,
`retention_oldest_utc` and `retention_cap` on the equity series
(the store is truncated exactly when it sits at the 10,000 cap
and its smallest snapshot id is above 1, meaning rows were
discarded; exactly 10,000 rows recorded from a fresh store still
have min id 1 and nothing missing). The dashboard appends a
retention note to the summary when the "All" range is truncated
— "retention: only the latest 10000 snapshots are retained;
oldest available …" — the same shape as the Round 97 sampling
note, and the note is included in the canvas aria-label too. The
CSV header states the same retention for the "All" range. No cap
change, no repair of discarded snapshots. Tests: a new test file
in the Round 91/93/104 style — 10,000 retained rows with ids
3..10002 read truncated with the oldest stamp exposed and
`change_r` correct for the retained window; the CSV header states
the retention; exactly 10,000 rows from a fresh store and a small
store read not truncated with no note; a node test in the Round
99/101/104 style — the "All" range shows the note in the summary
and the aria-label, the "session" range and a non-truncated
payload do not.

**A2 — Zero-trade reports do not draw an equity curve (Round 108
R2).** The engine cannot generate this shape (the curve is built
from decided trades only) and the event-model path rejects it
server-side, but a legacy zero-trade report with a non-empty
curve passed validation and drew the curve — in the backtest view
beside a summary that says "no performance evidence" and every
metric cell reading N/A, and on the dashboard widget with no
caveat at all, beside win rate "0.0%" and "0 stored WIN/LOSS
outcomes". The drawn curve's x-axis labels its points as outcome
indices when there are zero outcomes. `renderEquity`
(backtest.html) and `btRenderEquity` (dashboard.html) now do not
draw when `total_trades === 0`: the backtest view shows its
existing "No recorded curve points in this report." fallback (and
destroys any previously drawn chart), the dashboard widget
returns early as it already does for an empty curve. No change to
legacy reports with nonzero trades — recorded points plus the
"not recorded or inconsistent" label is the designed compromise
for those — no server change (the event-model path already 503s),
and no change to the dashboard's "0.0%" win-rate display for zero
trades. Tests: node tests in the Round 99/101/104 style — a
legacy zero-trade payload with a 3-point curve draws 0 charts in
both views (backtest fallback shown, previous chart destroyed);
a normal 3-trade report still draws 1 chart in both views; a
genuine zero-trade report with an empty curve is unchanged; a
payload without `total_trades` (the Round 80 harness shape)
still draws, since the gate is strictly `=== 0`.

No other behaviour changes. Routes stay at 42.

## Verification

- 3,712 tests (3,697 baseline + 15 new) in-tree under coverage
  and re-verified from the shipped ZIP's clean extraction;
  total coverage 94.19% under the CI command, all per-file
  floors pass (server 90.1% local, alert_visibility 95.4%,
  journal_insights 97.3%, paper_book 97.9%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green.
- ZIP integrity: root (7/7) + engine (330 entries) manifests
  verified from a fresh extraction; generated state (delivery
  log, run history, locks, databases) excluded from the ZIP;
  the ZIP's own hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
