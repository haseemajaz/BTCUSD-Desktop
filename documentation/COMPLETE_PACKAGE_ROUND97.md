# BTCUSD Desktop — Round 97 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-14
**Baseline:** Round 95 shipped + published package (tag `round95`),
3,670 tests, CI green on Linux + Windows.

Round 97 is the single display-honesty bundle (A only) from the
Round 97 improvement audit. The Round 96 study (2026-12-12) had
confirmed the feature surface converged with evidence, and the
Round 97 audit honoured aan's explicit re-request with a tightly
scoped re-study: baseline re-verified, dependencies re-checked
live (all current), new adversarial ground probed, and the one
cosmetic Low Round 96 left open weighed and reproduced. Three
verified cosmetic Lows shared one theme — "the panel says
exactly what it shows" — and each is a real gap a user could
notice, so they ship as one small bundle; inventing B/C/D
around them would have been churn, so there are none. Safety
boundaries are unchanged throughout: DEMO-only execution,
REAL/CONTEST blocked, starts DISARMED, no engine, safety-gate,
freshness-gate, readiness, or execution-path changes. Webhook
per-event selection, audit-log rotation, CSP enforcement, a real
README screenshot, and Esc-to-cancel in the trade-setup popup
remain the owner's choices and are not built. The MetaTrader5
pin (5.0.4424), pywebview (5.4), and the Playwright dev pin are
deliberately unchanged, deferred to their existing gates. Apart
from this bundle, the feature surface remains converged until
an unlock lands (Windows native acceptance, Playwright
approval, or one of the excluded decisions above).

## A — Display-honesty completions

**A1 — Alert-history timeframe filter in the workspace.** The
workspace "Alerts & webhook delivery" tools exposed only two of
the three server filters: event type and side selects existed,
while the `timeframe` filter `/api/alerts/history` already
supported (allowlisted, composable with limit and CSV) had no
UI control, so it was unreachable from the panel and the CSV
export (which reuses `alertHistoryQuery`) could never state it.
A Timeframe select now sits beside Event/Side (All + M1/M5/
M15/M30/H1/H4/D1/W1, matching `ALERT_TIMEFRAMES`), wired into
`alertHistoryQuery` (panel, Refresh, and the alerts-CSV link
all gain it), `persistAlertFilters` / `restoreAlertFilters`
with the same allowlist restore as the other two, and the
change listeners. No server change. A node probe runs the
extracted query builder against a stubbed `$`: all three
filters compose, empty values are omitted, and the select's
options are asserted to match the server allowlist exactly.

**A2 — Future-dated journal markers labelled.** A
self-consistent future-dated record (opened 1h ago, closed ==
last quote == 2h in the future — clock skew at record time, or
a careful hand-edit) rendered on the equity curve clamped to
the chart's right edge with no label: the count was honest,
the position implied "now", and the API carried no field the
UI could use to say so. `_journal_markers` now counts events
with `time_utc > now` and `equity_series` returns the count as
`markers_future` (0 when none); clustering arithmetic is
unchanged — future events stay in their buckets and in
`markers_total`. `paperEqMarkerNote` appends ", N future-dated"
when the count is positive, surfacing in the summary line and
the chart aria-label. The canvas clamp stays as-is: position
unchanged, now explained. Rejecting future records would still
be the wrong fix (a corrected clock would brick history), and
an inconsistent future close still fails validation and 503s
the equity read — the deliberate fail-closed philosophy,
unchanged. Tests carry the audit's live probe as a unit test,
plus a 0-count case and a clustered case where a future event
lands in a cluster bucket (sums exact).

**A3 — Equity sampling stated in the caption.** The equity CSV
export carries the full series with the row count stated, and
the drawdown figures beside the chart are computed over the
full series — but the chart samples to ≤1,005 points, and the
dashboard never read the `sampled_points` / `total_points`
the API already returned. `paperEqLoad` now appends "(chart
sampled: X of Y snapshots; full series in the CSV export)" to
the summary text and the chart aria-label whenever the chart
is sampled. No server change; the 2,000-snapshot sampling test
already pins the numbers server-side.

Display state only. Routes stay at 42.

## Verification

- 3,677 tests (3,670 baseline + 7 new) in-tree under coverage
  and re-verified from the shipped ZIP's clean extraction;
  total coverage 94.2% under the CI command, all per-file
  floors pass (server 90.1% local, alert_visibility 95.4%,
  journal_insights 97.3%, paper_book 97.9%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green.
- ZIP integrity: root + engine manifests verified; generated
  state (delivery log, run history, locks, databases) excluded
  from the ZIP; the ZIP's own hash is in its `.sha256`
  sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
