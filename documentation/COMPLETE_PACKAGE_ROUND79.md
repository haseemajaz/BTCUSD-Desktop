# BTCUSD Desktop — Complete Package, Round 79

Engine version unchanged: **3.9.102-btc**. Round 79 is the
implementation of the Round 79 improvement audit (baseline
re-verified first: 3,182 tests, TOTAL coverage 85%, ZIP hash
stable and artifact-free, pip-audit clean, zero git remotes).

## Bundle 1 — On-accent fix + inline-style guard

The audit found the defect class Round 78's Bundle 4 could not
see: static inline styles. Two dashboard accent buttons paired
hard-coded near-black text with accent fills that flip dark in
light mode — the /terminal link measured 3.22:1 and the
AI-export button 2.89:1 in light mode (10–12:1 in dark), both
14px text against a 4.5:1 AA bar. A new `--on-accent` token
(dark #10151d, light #ffffff; white on the light fills measures
5.9:1 / 5.4:1) is defined in shared.css, synced into all six
views, and applied to both buttons. The Round 78 literal guard
now also scans static inline styles, with its own (empty)
allowlist.

## Bundle 2 — Cover the strategists

The coverage tail one layer above patterns.py, closed with the
same synthetic-regime recipe:

- `tests/test_round79_strategists.py` (29 tests) fires every
  playbook in both directions (trend pullback, Donchian
  breakout incl. the no-Volume path, range mean reversion with
  its ADX gate and narrow-range rejections, liquidity sweeps,
  breakout retests) with Pattern geometry asserted, and runs
  the MTF decision pipeline end to end — closed-candle
  alignment, empty history, blocking news gate, pass-through
  router, short-HTF degradation, constructor validation.
- Coverage: **playbook_strategies.py 56% → 99%**,
  **mtf_engine.py 55% → 100%**. Their per-file floors rise
  50 → 90 in `scripts/check_coverage_floors.py`.

## Bundle 3 — Suite diet

Round 78's patterns tranche cost ~10s quiet — one of the
suite's slowest files. Regimes shrank 300 → 240 bars and the
scan_all timeframe matrix 6 → 3, with no assertion removed.
File wall time roughly halved under identical load, and
tranche-alone patterns.py coverage **rose 66% → 69%** (shorter
frames exercise more warmup-boundary branches). In the full
suite, patterns.py now measures 73%.

## Bundle 4 — Aria parity

Recon corrected the audit's framing: radar/backtest static
markup was already clean (named buttons, labelled canvases,
scoped headers, live regions) — the aria-count gap is surface
size, not defect density. Two genuine gaps closed: backtest's
progress track now carries `role="progressbar"` with
`aria-valuenow` kept in sync by `updateProgress`, and radar's
scan stamp is a polite `role="status"`. Guarded by
`tests/test_round79_aria.py`.

## Bundle 5 — Border literals + CI parity

The last literal family outside the guard (101 declarations,
40 distinct values) is tokenized: neutral structural greys →
`--bdr`/`--bdr2` by luminance band, the bright blue
focus/active family → `--blue` (focus rings now stay visible
on light backgrounds), near-token chromatics →
`--amber`/`--green`/`--red` — 71 declarations converted at
source in shared_layout.css (re-synced) and in view CSS. Four
muted semantic tints (12 declarations) are allowlisted in the
extended guard with stale-entry checking. CI: the Windows job
now runs the suite under coverage and enforces the aggregate
and per-file floors at parity with Linux, and the workflow
header documents why requirements-file auditing cannot run on
Linux (the Windows-only MetaTrader5 pin).

## Verification — and an honest note on load flakes

**3,217 tests** (3,182 + 35 new). Full-suite coverage: **TOTAL
87%** (was 85%); per-file floors pass, including the two new
90% floors. During packaging, the machine was under heavy
concurrent load from other work (full runs took 104–367s
against a 62s quiet baseline) and the suite's two most
timing-sensitive tests — the v3_9_36 worker-boundary tests and
the v3_9_38 actual-web-cycle test — flaked intermittently with
rotating names. Each was verified passing standalone and in a
combined in-order run with the Round 79 files (114 tests OK);
decisively, Round 79 changed **no production Python code at
all** — the runtime those tests exercise is byte-identical to
the Round 78 tree that packaged green. The one
substantive failure in those runs was real and is fixed: the
Round 77 CI-parity test counted a literal string that Bundle
5's workflow comment initially contained.

## Deliberate non-changes

Engine, safety gates, execution path, CSP (still Report-Only),
and scan-interval defaults are untouched, as in every round.
Still unrun, as before: Playwright/Chromium, CI (no git
remote), and the Windows/WebView2/MT5 native acceptance.

## Found during this round, proposed for the next

Bundle 4's recon surfaced a wider family the audit had not
scoped: light text-colour literals in page-owned CSS (nav
current-page labels, backtest's run button, workspace table
headers, ~70 declarations) that do not flip in light mode.
They are measured and classified in the Round 80 study.
