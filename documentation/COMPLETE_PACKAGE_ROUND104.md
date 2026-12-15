# BTCUSD Desktop — Round 104 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-15
**Baseline:** Round 101 shipped + published package (tag `round101`),
3,691 tests, CI green on Linux + Windows.

Round 104 is the single display-honesty bundle (A only) from the
Round 104 improvement audit. Round 96 (2026-12-12) had confirmed
the feature surface converged with evidence and shipped nothing;
Rounds 97, 98, 99 and 101 each shipped one small bundle, and the
surface was declared converged again after each; Rounds 100, 102
and 103 (2026-12-15) confirmed convergence again with evidence
and shipped nothing — Round 103 recording one verified Low with
its fix fully specified for the next justified bundle, and
explicitly setting the trigger: the Low should ride along "or the
recorded R1 Low is joined by a second finding in a future study".
That condition is now met. The Round 104 audit is the fourth cycle
under aan's standing instruction to run the do-it-all prompt
after every prompt: it honoured that in full but scoped tightly
to ground that can justify reopening — baseline re-verified,
dependencies re-checked live (all current), the Round 103 Low
weighed on its own merits, new adversarial ground probed (four
areas none of the eight earlier studies covered), and any
genuinely new candidate held to the post-convergence bar. Two
verified Lows now sit in the same panel, the paper-equity curve,
both display-honesty, both with a specified fix and a specified
test — the same shape as the A-only bundles Rounds 97, 98, 99
and 101 shipped. Inventing B/C/D around them would have been
churn, so there are none. Safety boundaries are unchanged
throughout: DEMO-only execution, REAL/CONTEST blocked, starts
DISARMED, no engine, safety-gate, freshness-gate, readiness, or
execution-path changes. Webhook per-event selection, audit-log
rotation, CSP enforcement, a real README screenshot, and
Esc-to-cancel in the trade-setup popup remain the owner's
choices and are not built. The MetaTrader5 pin (5.0.4424),
pywebview (5.4), and the Playwright dev pin are deliberately
unchanged, deferred to their existing gates. Apart from this
bundle, the feature surface remains converged until an unlock
lands (Windows native acceptance, Playwright approval, or one of
the excluded decisions above).

## A — Display-honesty completions III

**A1 — Equity panel clears the stale curve on failure (Round 103
R1, carried).** On a 503 (or an invalid payload) the equity
panel's summary said "Paper equity unavailable" while the
previous curve stayed drawn and its aria-label still described
the old data — the one panel whose error arm neither cleared
stale visuals nor labelled retained data as retained (every
other panel either clears stale visuals or explicitly labels
retained data; a 503 outage leaves a permanently stale curve,
since every 60s poll fails the same way). The `catch` of
`paperEqLoad` now destroys `paperEqChart` (set to `null`) and
resets the canvas aria-label to state the panel is unavailable
— the same shape as `btLoadResults`, which destroys charts
before fetching. No change to the 60s cadence, the visibility
gate, or the summary wording on success. Tests: a static check
that the catch destroys the chart and resets the label, plus a
node test in the Round 99/101 style — OK load draws 1 chart;
503 poll leaves 0 charts, summary "unavailable", canvas label
reset.

**A2 — Equity series time-ordered (Round 104 R2).**
`PaperBook._equity_rows` read the snapshots with
`ORDER BY id ASC`, and the dashboard plots them in array order
on a category x-axis — nothing anywhere sorted by time. In
normal operation stamps are monotonic, so id order *is* time
order. But a hand-edited database or clock skew at record time
(the same clock-skew class Round 97 already acknowledged for
journal markers) breaks that assumption, and the series then
lies silently: probed live with four snapshots inserted in id
order 12:00 (1.0R), 10:00 (0.0R), 12:00 (1.5R, duplicate stamp),
13:00 (0.5R), the curve zigzagged backwards in time,
`change_r` was **−0.50R** (last minus first by id) where
time-ordered it is **+0.50R**, and `max_drawdown_r` was
**−1.00R** — a phantom drawdown from the 1.0 → 0.0 step, which
is not a drawdown at all, it is a time-travel artefact. The
fix is one line: `ORDER BY observed_utc ASC, id ASC` in
`_equity_rows` (the `id` tiebreak keeps duplicate stamps
deterministic). No JS change is needed: the chart, the summary
figures, `latest`, `change_r`, drawdown and the CSV all flow
from that one ordering. Duplicate stamps are kept twice and sit
adjacent once ordered — harmless, and dropping one would
silently discard a recorded snapshot. No dedupe, no
repair/validation of hand-edited rows (fail-closed validation
already covers corrupt records), no cadence-cap interval or
retention change. Tests: a new test file in the Round 91/93
style — out-of-order insert reads time-ordered with `change_r`
+0.50, `max_drawdown_r` 0.0 and `latest` the 13:00 row; the
audit's exact probe values confirm the sign flip is fixed;
duplicate stamps adjacent and both kept; CSV rows time-ordered.

No other behaviour changes. Routes stay at 42.

## Verification

- 3,697 tests (3,691 baseline + 6 new) in-tree under coverage
  and re-verified from the shipped ZIP's clean extraction;
  total coverage 94.2% under the CI command, all per-file
  floors pass (server 90.1% local, alert_visibility 95.4%,
  journal_insights 97.3%, paper_book 97.9%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green.
- ZIP integrity: root (7/7) + engine (329 entries) manifests
  verified from a fresh extraction; generated state (delivery
  log, run history, locks, databases) excluded from the ZIP;
  the ZIP's own hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
