# BTCUSD Desktop — Round 99 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-15
**Baseline:** Round 98 shipped + published package (tag `round98`),
3,683 tests, CI green on Linux + Windows.

Round 99 is the single claims-match-reality bundle (A only) from
the Round 99 improvement audit. Round 96 (2026-12-12) had
confirmed the feature surface converged with evidence and shipped
nothing; Round 97 shipped one small display-honesty bundle and
Round 98 one small artifact-honesty bundle, and the surface was
declared converged again after each. The Round 99 audit honoured
aan's explicit re-request with a tightly scoped re-study: baseline
re-verified, dependencies re-checked live (all current), new
adversarial ground probed — including the Round 98 surface
itself and areas none of the three earlier studies covered — and
any genuinely new candidate held to the post-convergence bar.
Two verified small findings shared one theme — "the repo's claims
match its behaviour" — and each is a real gap a user or a verifier
could notice, so they ship as one small bundle; inventing B/C/D
around them would have been churn, so there are none. Safety
boundaries are unchanged throughout: DEMO-only execution,
REAL/CONTEST blocked, starts DISARMED, no engine, safety-gate,
freshness-gate, readiness, or execution-path changes. Webhook
per-event selection, audit-log rotation, CSP enforcement, a real
README screenshot, and Esc-to-cancel in the trade-setup popup
remain the owner's choices and are not built. The MetaTrader5 pin
(5.0.4424), pywebview (5.4), and the Playwright dev pin are
deliberately unchanged, deferred to their existing gates. Apart
from this bundle, the feature surface remains converged until
an unlock lands (Windows native acceptance, Playwright
approval, or one of the excluded decisions above).

## A — Claims-match-reality hygiene

**A1 — CI actions moved to the current Node 24 majors.** The
workflow pinned `actions/checkout` v4.2.2 and
`actions/setup-python` v5.5.0, both of which run on node20.
GitHub removed Node 20 from hosted runners on 23 September
2026, so those two actions — the checkout and the Python
install every CI run depends on — were force-run on Node 24,
a runtime their maintainers did not test that release
against ("may not work as expected"). The same warning was
observed the same day in the sibling TradingNinjaPro project's
runs, which bumped all six of its Node 20 actions to Node 24
majors in its v62 cycle. Both actions are now pinned to the
current Node 24 majors, keeping the repo's SHA-pin
convention: checkout v7.0.1
(`3d3c42e5aac5ba805825da76410c181273ba90b1`) and setup-python
v7.1.0 (`6d4fd22b20465ccc0f7354476588e8df7c9ca0e0`), in both
jobs (four `uses:` lines total), with the workflow header
comment recording the Node 24 move. No structural change to
the workflow, no change to any step, Python version, or gate.
The Round 77 pin test now asserts the new SHAs (and that no
unpinned `@v7` tag form is used), and a new test asserts the
two SHAs appear in both jobs with no `node20` reference
remaining. Verification is CI itself: the bumped workflow
must go green on both jobs for the push and the tag — the
tag run is the proof — exactly as the sibling project's v62
cycle verified its identical bump. No Dependabot config was
added: the repo's convention is deliberate SHA-pinned manual
review, and the per-round freshness check already catches
drift, as this audit did.

**A2 — Replay-stats poll gated on the research widget.** Round
95's claim, restated in `dashboard.html` itself, is that
"hidden panels stop their polls and resume on show". Auditing
every dashboard timer showed the 2-minute replay-stats poll
was the one ungated poll: `setInterval(loadReplayStats,
120000)` fired unconditionally, fetching `/api/db/backtest`
every 2 minutes even with every panel hidden — exactly what
the claim says does not happen. `loadReplayStats` now
returns early unless `dashboardWidgetVisible('research')`,
the precise gate, since the cache it fills exists only to
serve setup rendering in the research widget. No change to
the 2-minute cadence when visible, no change to the 1s header
timers (killzone clock and expiry — header timers that
null-guard or act only on expiry, intended and harmless).
Tests: a static check that the function references the gate,
plus a node probe of the extracted function — hidden, no
fetch and the cache never touched; visible, one fetch and
the cache filled; JS syntax gate green.

No other behaviour changes. Routes stay at 42.

## Verification

- 3,686 tests (3,683 baseline + 3 new) in-tree under coverage
  and re-verified from the shipped ZIP's clean extraction;
  total coverage 94.2% under the CI command, all per-file
  floors pass (server 90.1% local, alert_visibility 95.4%,
  journal_insights 97.3%, paper_book 97.9%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green.
- ZIP integrity: root (7/7) + engine (327 entries) manifests
  verified from a fresh extraction; generated state (delivery
  log, run history, locks, databases) excluded from the ZIP;
  the ZIP's own hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
