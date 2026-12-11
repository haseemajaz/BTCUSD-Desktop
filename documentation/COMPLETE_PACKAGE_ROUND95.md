# BTCUSD Desktop — Round 95 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-12
**Baseline:** Round 94 shipped + published package (tag `round94`),
3,642 tests, CI green on Linux + Windows.

Round 95 is the feature programme (A→B→C→D) from the Round 95
improvement audit, which found no defects above cosmetic Low in
the Round 94 surface and recommended this as the final polish
round before declaring the feature surface converged: restore
honesty, journal streaks, alert filtering, radar presets,
dashboard panel visibility, and the long-deferred equity-curve
journal markers. Safety boundaries are unchanged throughout:
DEMO-only execution, REAL/CONTEST blocked, starts DISARMED, no
engine, safety-gate, freshness-gate, readiness, or
execution-path changes. Webhook per-event selection, audit-log
rotation, CSP enforcement, a real README screenshot, and
Esc-to-cancel in the trade-setup popup remain the owner's
choices and are not built. The MetaTrader5 pin (5.0.4424),
pywebview (5.4), and the Playwright dev pin are deliberately
unchanged, deferred to their existing gates. After this round
the feature surface should be declared converged until an
unlock lands (Windows native acceptance, Playwright approval,
or one of the excluded decisions above).

## A — Restore honesty

A persisted journal setup/tag that no longer exists is dropped
as soon as the option lists populate and the journal reloads
immediately — no empty first paint that only self-corrected on
the next poll while the select read "All". A persisted reversed
date range is validated as a pair on restore and dropped,
instead of 400ing on every poll until filters were cleared.
The dashboard equity poll no longer writes view prefs: only a
user range change persists, so a storage-unavailable browser
no longer shows the storage warning unprompted. State-bundle
verification derives each entry's kind from the artifact table
instead of trusting the manifest (which travels with the
payload): a `scanner.db` relabelled `"file"` still gets its
SQLite quick_check, unknown entry names fail verification, and
a garbage SQLite payload now fails the check cleanly instead
of raising out of verify. Display/verify state only.

## B — Journal streaks + alert-history filtering

`summarize` gains current and longest win/loss streaks: decided
trades only, chronological by opened stamp then id, with OPEN
and INCONCLUSIVE breaking nothing and counting for nothing —
the rule is stated in the workspace insights strip and the
text export, and an undecided journal says so honestly instead
of showing a fake streak. `/api/alerts/history` accepts
optional `event_type`, `side`, and `timeframe` filters over
allowlisted values only (validated server-side, duplicates and
unknown values are 400, a corrupt chain stays 503), composing
with `limit` and `format=csv`; filtering applies before the
limit so the limit counts matches, and the CSV header states
the active filters. The workspace panel gains event/side
selects persisted via the Round 94 prefs helpers with
validated restore, and its CSV export carries the same filter.

## C — Radar presets + dashboard panel visibility

The radar gains named filter presets (save/apply/delete, up to
12, stored in this browser only) on top of the persisted single
filter set: every restored preset is validated (name length,
timeframe/side/grade allowlists, case-insensitive dedupe), a
manual filter change deselects the preset, clearing filters
keeps presets, and the storage-warning pattern is shared. The
dashboard gains panel visibility toggles (Signals, Chart,
Account, Paper equity, Readiness, Research) persisted in the
same validated prefs object with a Reset panels affordance.
Hidden panels stop their polls — paper equity, the backtest
tab, and the main state poll when every main panel is hidden —
and resume with an immediate load when shown again. Display
state only.

## D — Equity-curve journal-event markers

Paper-trade open/close markers render on the paper-equity
curve, built server-side from the same validated records the
journal uses and range-scoped like the snapshots. Markers are
capped at 120: denser ranges cluster into counted buckets
(opens/closes/wins/losses/inconclusive preserved in the
counts) instead of dropping silently. Rendering is
token-coloured (open/close-win/close-loss/inconclusive/cluster)
via a Chart.js plugin that interpolates each marker's time
onto the sampled series; the summary line and the canvas
aria-label state the marker count, and a range with snapshots
but no events — or events but no snapshots — says so honestly.
Markers never alter the series, sampling, or drawdown maths,
and the equity CSV export is unchanged. Routes stay at 42
(the alert filters and markers ride existing routes).

## Verification

- 3,670 tests (3,642 baseline + 28 new) in-tree under coverage
  and re-verified from the shipped ZIP's clean extraction;
  total coverage 94.2% under the CI command, all per-file
  floors pass (server 90.1% local, alert_visibility 95.4%,
  journal_insights 97.3%, paper_book 97.9%).
- Ruff (E9,F,B904,B905,B007), design-token sync, and JS syntax
  gates green. The Bundle A tests caught a garbage SQLite
  payload raising `DatabaseError` out of bundle verification
  instead of failing the quick_check — fixed to fail closed
  and re-verified.
- ZIP integrity: root + engine manifests verified; generated
  state (delivery log, run history, locks, databases) excluded
  from the ZIP; the ZIP's own hash is in its `.sha256`
  sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
