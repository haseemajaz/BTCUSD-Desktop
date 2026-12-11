# BTCUSD Desktop — Round 91 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-11
**Baseline:** Round 89 shipped + published package (tag `round89`),
3,502 tests, CI green on Linux + Windows.

Round 90 closed the maintenance cycle at zero findings; Round 91 is
the feature programme (A→B→C→D) from the verified-first feature
study. Safety boundaries are unchanged throughout: DEMO-only
execution, REAL/CONTEST blocked, starts DISARMED, no engine,
safety-gate, freshness-gate, or execution-path changes.

## A — Journal review + insights

The workspace paper history gains search, setup, timeframe, and
opened-date filters. Aggregates are computed server-side over the
full filtered set (not the displayed page): count, decided, win
rate, total/average R, average win/loss, and a by-setup strip, plus
a plain-text journal export (allowlisted fields, capped at 500
trades with a truncation note). Pure helpers live in
`journal_insights.py`; paper returns remain R-only — there is no
money P&L in the paper book by design.

## B — Webhook alert channel (opt-in)

`webhook_alerts.py`: off until `alert_webhook_url` /
`--webhook-url` is configured. https required (plain http only for
loopback testing); credential-bearing URLs rejected at load and
again at delivery, with no URL ever logged (token-in-path URLs
deliver); redirects refused, never followed; throttled through the
existing `AlertDeduplicator`, cooldown consumed only on a 2xx.
Payload is the alert's existing fields plus a Discord-compatible
`content` line. Outbound notification only.

## C — Paper-equity (R) curve

Equity snapshots (realised R + open mark) record into the paper
store on account change: 60-second cadence cap with a change
override, 10,000-row retention, additive migration for existing
stores. `/api/paper/equity?range=session|week|all` (37 routes now)
feeds a palette-driven dashboard curve with range pills, labelled
as simulated R, not account equity.

## D — GitHub polish

CI/release/licence/Python badges, `CONTRIBUTING.md`, issue and PR
templates, and a 1280×640 social preview
(`documentation/social-preview.png`) on the app palette. Stale
"proprietary" wording in `pyproject.toml` and the
`THIRD-PARTY-NOTICES.md` header corrected to Apache-2.0 /
Copyright 2026 Haseem Ajaz (the MetaTrader5 row keeps
"proprietary" — that describes MetaQuotes' own terms).

## Verification

- 3,536 tests (3,502 baseline + 34 new) in-tree under coverage and
  re-verified from the shipped ZIP's clean extraction; total
  coverage 94.1% under the CI command, all per-file floors pass
  (webhook_alerts 93%, journal_insights 98%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green. The full-suite gate caught three real issues before
  packaging (an unused import, a WAL snapshot-ordering regression,
  and a 400-vs-503 distinction) — all fixed and re-verified.
- ZIP integrity: root + engine manifests verified; the ZIP's own
  hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
