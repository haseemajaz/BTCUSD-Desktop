# BTCUSD Desktop — Round 92 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-11
**Baseline:** Round 91 shipped + published package (tag `round91`),
3,536 tests, CI green on Linux + Windows.

Round 92 is the feature programme (A→B→C→D) from the Round 92
improvement audit, which found no defects above Low in the Round 91
surface. Safety boundaries are unchanged throughout: DEMO-only
execution, REAL/CONTEST blocked, starts DISARMED, no engine,
safety-gate, freshness-gate, or execution-path changes. The
MetaTrader5 pin (5.0.4424) and pywebview (5.4) are deliberately
unchanged, deferred to the Windows native acceptance pass.

## A — Webhook operability

Delivery now runs on a bounded FIFO worker queue
(`WebhookAlerter.send_async`), so a slow or hanging endpoint can no
longer block the scanner's alert path for the 5-second timeout;
ordering and dedupe semantics match synchronous delivery, and the
cooldown is still consumed only on a 2xx. A bounded delivery log
(time, kind, outcome, HTTP status — never the URL) backs
`status()`. Payload notes are capped at 500 characters.
`scanner.py --webhook-test` sends one test payload through the same
validation path (exit 0 delivered, 1 delivery failed, 2
missing/invalid URL; the URL is never printed). All Round 91
validation semantics are preserved: https required (http
loopback-only), credential-bearing URLs rejected at load and
delivery, redirects refused.

## B — Journal depth

Paper trades gain `journal_note` and `journal_tags` columns
(additive, serialized migration; length/charset-capped,
normalised). The workspace detail panel edits the selected trade's
note/tags inline (`POST /api/paper/journal`; bad input 400, unknown
trade 404, corrupt store 503 — the existing mutation guard
applies). A validated tag filter composes with search/setup/
timeframe/date filters, and insights aggregates remain correct over
the tag-filtered set. CSV export joins the plain-text export
(allowlisted fields, spreadsheet formula-injection neutralised).
Date filters are captioned "(UTC)".

## C — R analytics

The paper-equity series now carries the running peak and drawdown
per snapshot (computed server-side over every snapshot in range,
before display stride-sampling), plus max and current drawdown
figures. The dashboard shades the peak-to-equity drawdown band and
reports both figures; the rolling-24-hour range is labelled "24h"
honestly (the API value stays `session` for compatibility). The
journal insights strip adds a decided-trade R-distribution
histogram with honest empty/sparse states.

## D — Presentation + pins

A session/killzone clock in the dashboard header (UTC clock plus
active/next window across Asian 00–02, London 07–09, New York
12–14 UTC, mirroring `signal_filter.KILLZONES`; the state function
is unit-tested under Node). The README gains a generated preview
illustration in the app palette, labelled as an illustration, not
a screenshot. CI tool pins bumped: ruff 0.17.6 → 0.17.7, coverage
7.17.4 → 7.18.0 (both CI jobs, requirements-dev, pin assertions);
the full gate was re-run under the new versions.

## Verification

- 3,574 tests (3,536 baseline + 38 new) in-tree under coverage and
  re-verified from the shipped ZIP's clean extraction; total
  coverage 94.1% under the CI command, all per-file floors pass
  (webhook_alerts 94%, journal_insights 97%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green under ruff 0.17.7. The full-suite gate caught one
  real issues before packaging (scanner cleanup assumed a webhook
  attribute the AST-exec test doubles lack; the new journal route
  consumed the Windows server.py coverage-floor margin, 84.9% vs
  the 85% floor, restored with error-arm tests rather than a lower
  floor) — fixed and re-verified. Coverage-floor violations now
  emit GitHub `::error::` annotations.
- ZIP integrity: root + engine manifests verified; the ZIP's own
  hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
