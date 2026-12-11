# BTCUSD Desktop — Round 94 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-11
**Baseline:** Round 93 shipped + published package (tag `round93`),
3,612 tests, CI green on Linux + Windows.

Round 94 is the feature programme (A→B→C→D) from the Round 94
improvement audit, which found no defects above Low in the Round 93
surface; the work closes the seams Round 93 opened — backup
covering the new stores, the alert panel being both cheap and
fresh, history loading with the same bounds discipline as
everything else — plus the deferred polish (filter persistence,
shortcut help) and finishing the insights strip. Safety boundaries
are unchanged throughout: DEMO-only execution, REAL/CONTEST
blocked, starts DISARMED, no engine, safety-gate, freshness-gate,
readiness, or execution-path changes. Webhook per-event selection
and audit-log rotation remain the owner's choices and are not
built. The MetaTrader5 pin (5.0.4424), pywebview (5.4), and the
Playwright dev pin are deliberately unchanged, deferred to their
existing gates.

## A — Backup completeness + visibility freshness

The state bundle and support bundle now cover the Round 93 stores:
`data/webhook_deliveries.jsonl` and `backtest_run_history.json`
(engine dir) join the state bundle's artifacts, and the support
bundle inventories both (names/sizes only — contents never
included, so no new scrubbing surface; the delivery log contains
no URL by construction). The change is additive: older bundles
without the new entries still verify and import cleanly, tested
both ways. `/api/alerts/history` no longer re-verifies the whole
hash chain per request: `AuditLogger.load_verified` caches the
verified snapshot keyed on file identity (size, mtime, inode, and
the SHA-256 of the exact bytes), so an unchanged file serves the
snapshot while any change re-verifies fully and corruption still
fails closed with 503 — read through the owned handle, preserving
the Round 64 ownership contract (only absence at open is an empty
history). The workspace alert/webhook panel joins the 5s poll
cadence (visibility-aware, non-overlapping). Delivery-log append
cap enforcement is tail-bounded instead of re-reading the whole
file; a tampered oversized log self-heals to the cap.

## B — Filter persistence + shortcut-help parity

Per-view filters persist in localStorage with validated restore
(unknown values drop to defaults, never break rendering): dashboard
setup pills + paper-equity range, radar timeframe/side/grade
selects, workspace journal filters + outcome (setup/tag restore
survives option population; unknown setups/tags drop when the
option lists arrive). A storage-unavailable warning mirrors the
terminal's pattern, and each view has a reset/clear affordance
(radar's existing clear also clears the saved filters). A shared
shortcut-help dialog (`?` key + visible Keys button, following the
terminal guide's conventions) lands on dashboard, workspace, radar,
and backtest, listing each view's actual bindings — verified
against the handlers, so radar/backtest honestly claim only
`?`/Tab/Esc. Display state only; no filter semantics change.

## C — Journal insights completion + visibility export

`by_timeframe` insights (computed since Round 91, never shown) now
render in the workspace strip and the text export. A new
`by_session` aggregation groups trades by killzone window from
`opened_utc` — Asian 00–02, London 07–09, New York 12–14 UTC,
mirroring `signal_filter.KILLZONES` and the session clock, with an
explicit "Outside windows (UTC)" bucket; windows never overlap, so
a trade lands in at most one. Aggregates stay server-side over the
full filtered set. Alert history and webhook status gain CSV
export (`?format=csv` on the existing routes): the same allowlisted
fields the panel shows, explicit row counts in the file,
formula-safe cells, workspace Save buttons.

## D — Backtest history robustness + export/prune

History loading is size-bounded (1 MiB cap checked before reading;
an oversized file degrades to empty with an accurate note naming
its size) and validates only the newest 50 entries, reporting
older overflow accurately instead of re-validating junk. Boolean
metrics are rejected by the allowlist (only `adequate_sample` is
legitimately boolean). Identical same-second runs now get unique
`run_id`s via an explicit `-2`/`-3` suffix instead of silently
sharing a content digest (no deduping of real runs). The backtest
view gains history export (CSV/JSON of the stored summaries,
explicit counts) and a clear-history action behind the existing
mutation guard with explicit confirmation in both the UI and the
request body. Run execution, validation, and readiness semantics
are unchanged. Routes: 41 → 42.

## Verification

- 3,642 tests (3,612 baseline + 30 new) in-tree under coverage and
  re-verified from the shipped ZIP's clean extraction; total
  coverage 94.2% under the CI command, all per-file floors pass
  (server 90.0% local, alert_visibility 95.5%, backtest_history
  93.7%, journal_insights 97.1%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green. The full-suite gate caught the audit verification
  cache bypassing the owned-handle read contract (four Round 64
  ownership tests) — fixed to read through the owned handle and
  re-verified.
- ZIP integrity: root + engine manifests verified; generated state
  (delivery log, run history, locks) excluded from the ZIP; the
  ZIP's own hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
