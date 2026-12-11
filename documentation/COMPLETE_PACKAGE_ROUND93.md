# BTCUSD Desktop — Round 93 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-11
**Baseline:** Round 92 shipped + published package (tag `round92`),
3,574 tests, CI green on Linux + Windows.

Round 93 is the feature programme (A→B→C→D) from the Round 93
improvement audit, which found no defects above Low in the Round 92
surface; the work makes already-built instruments visible, makes
exports and charts exactly as honest as the numbers behind them,
and adds backtest run comparison. Safety boundaries are unchanged
throughout: DEMO-only execution, REAL/CONTEST blocked, starts
DISARMED, no engine, safety-gate, freshness-gate, readiness, or
execution-path changes. Webhook per-event selection remains the
owner's product choice and is not built. The MetaTrader5 pin
(5.0.4424), pywebview (5.4), and the Playwright dev pin are
deliberately unchanged, deferred to their existing gates.

## A — Alert & webhook visibility + queue hardening

Webhook delivery outcomes now persist to a bounded file under the
data dir (`data/webhook_deliveries.jsonl`, newest 200 entries;
time/kind/outcome/HTTP status only — the URL and any token are
never written). `GET /api/webhook/status` serves the bounded tail
(corrupt lines counted and skipped, never echoed), and
`GET /api/alerts/history` surfaces allowlisted alert decisions
(signal, admission, lifecycle/vote/drift/news/candle-matrix
blocks) from the hash-chained audit log through its verified
loader — capped, newest first, no raw payload dump, corrupt chain
fails closed with 503. A workspace panel shows both. Queue
hardening from the audit probes: a raising logger or record fault
can no longer kill the delivery worker or strand queued items
(flush restarts a dead worker), `close()`'s timeout is a total
budget rather than flush-plus-2s, and post-close semantics are
documented and tested (queued items may still deliver after a
timed-out close returns False; new sends are dropped).

## B — Journal honesty + insights by tag

The journal CSV export now states truncation explicitly (a final
`# TRUNCATED: exported 500 of N matching trades` marker row, like
the text export) instead of silently capping at 500 rows.
`update_journal` has partial-update semantics: `None`/absent means
unchanged, explicit empty clears, and the route and UI are aligned
(the editor still sends both fields). A corrupt stored note/tags
no longer bricks its own editor: the update proceeds when only
the journal fields are corrupt (an unchanged corrupt field resets
to empty), the healing write is re-validated, and any other record
corruption still fails closed; history reads still never
auto-repair. Insights gain a `by_tag` aggregation and workspace
strip (multi-tag trades count under each tag, labelled as such;
also in the text export). The R histogram's first bucket is
relabelled `<-2R` to match its [low, high) semantics (exactly
−2.0R belongs to `-2..-1R`).

## C — Equity fidelity + export

Display sampling of the paper-equity series is now
min/max-preserving: per-bucket equity extremes plus the global
peak, trough, and deepest-drawdown points always survive stride
reduction, so the shaded curve can no longer understate the
max-drawdown figure printed beside it. The dashboard caption
states drawdown is within the selected range (the peak resets at
the window edge). `GET /api/paper/equity?format=csv` exports the
full snapshot series for the selected range — explicit row count
in the file, formula-safe, no silent cap (retention still bounds
the store) — with an Export CSV button on the dashboard. Snapshot
recording is unchanged.

## D — Backtest run history + comparison

Completed runs now record a bounded summary (newest 50) beside the
results file (`backtest_run_history.json`): allowlisted headline
metrics, params, engine name, and data fingerprint — the
provenance already derived at the API boundary; no trade records
or account data. Both the server run path and the legacy CLI
writer record; a history fault never blocks result publication.
`GET /api/backtest/history` serves the summaries newest-first; a
corrupt history file degrades to empty-with-note and never blocks
results. The backtest view gains a run-history table and a two-run
side-by-side delta comparison that flags differing data
fingerprints as not like-for-like. Run execution, validation, and
readiness semantics are unchanged. Routes: 38 → 41.

## Verification

- 3,612 tests (3,574 baseline + 38 new) in-tree under coverage and
  re-verified from the shipped ZIP's clean extraction; total
  coverage 94.1% under the CI command, all per-file floors pass
  (server 90.0% local, alert_visibility 94.0%, backtest_history
  95.4% — both new modules join the floors at 70).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green. The full-suite gate caught two real issues before
  packaging (a scope-count markup guard needed the new tables'
  headers counted; `loadResults` called the new history loader
  unguarded, breaking extracted-function rendering) — fixed and
  re-verified.
- ZIP integrity: root + engine manifests verified; the ZIP's own
  hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
