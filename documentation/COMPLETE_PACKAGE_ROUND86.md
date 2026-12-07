# BTCUSD Desktop — Round 86 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-07
**Baseline:** Round 85 shipped package (ZIP sha256 `1025948d…ff8a9`),
independently re-verified at the Round 86 audit (hash + integrity).

The Round 86 audit was scoped to ground earlier rounds had not
covered — the Python-version promise, text contrast, and the
post-Round-85 tail — and found one real defect. All three bundles
were implemented in sequence.

## Bundle 1 — Python 3.12-only end to end (F1)

The pinned numpy 2.5.5 / scipy 1.18.1 have no CPython 3.11 wheels
(verified against PyPI during the audit: 3.11 caps at numpy 2.4.6 /
scipy 1.17.1), while six surfaces still accepted or promised 3.11.
Now 3.12-only everywhere: RUN_BTCUSD.bat's `py -3.11` fallback is
deleted; bootstrap's gate is exactly (3, 12) and its existing-venv
path first probes the venv's interpreter
(`venv_interpreter_supported`) — a venv built under another version
fails with a clear repair message (delete `.runtime` and rerun; the
no-destructive-cleanup policy stands); the CI matrix is 3.12 only;
pyproject declares `requires-python >=3.12,<3.13` and ruff target
py312; README, START_HERE and the requirements header are corrected
(the header now records why). Guard:
`tests/test_round86_python_floor.py` (8 tests) pins the surface
together and drives the probe both ways. The Round 84 bootstrap
battery passes unchanged (its subprocess fakes answer the probe
with success, as a healthy 3.12 venv would).

## Bundle 2 — Contrast guard + trade_setup rider (V1)

The audit measured all 22 text-token pairs in shared.css passing
WCAG AA in both themes, with the tightest (light `--muted2` on
`--bg`) at 4.61. `tests/test_round86_contrast.py` recomputes the
ratios from the token definitions and asserts ≥4.5 for every pair,
with the tightest pair pinned at ≥4.55 so drift toward the edge is
caught before it breaks AA. Rider: the Round 85 surfaces guard now
also asserts the scrollbar/selection rules in trade_setup.html.

## Bundle 3 — The 87% cluster tranche (T1)

`tests/test_round86_cluster.py` (23 tests), no production changes:
bitcoin_native's mirror arms (weekly-open rejection, squeeze
breakdown, short-liquidation exhaustion, crowded shorts, CME gap
below, ETF outflow — plus their already-covered counterparts'
mirrors where missing); risk_manager's build_plan rejection matrix
(config validation, unreadable state, daily-loss breach, grade /
direction / spread / geometry / RR / cost gates, setup-ATR arms,
broker-spec arms, minimum-lot budget) and format_trade_plan in both
states; view_radar's candidate-row and matrix renderers and main().

## Verification

- **3,499 tests OK** from the shipped ZIP's clean extraction
  (3,465 baseline + 34 new: 8 floor, 3 contrast/rider, 23 cluster).
  ZIP: 745 files, two builds byte-identical (hash in the
  accompanying .sha256 file). Integrity OK from the extraction
  (root 7, engine 301). All coverage floors pass; total coverage
  **96.6%** (from 96.5%).
- Measured moves: bitcoin_native.py 87.0% → **97.4%**,
  risk_manager.py 87.2% → **95.0%**, view_radar.py 87.8% →
  **97.6%** — the sub-90 engine cluster is closed; the remaining
  sub-90 files are the by-design set (server __main__, Tkinter
  GUI, desktop run(), tooling).
- Ruff gates pass; JS syntax gate passes; design-token sync
  unchanged.
- Not run (unchanged, user-gated): Playwright/Chromium, CI (no git
  remote — and its 3.11 job would have failed at install until this
  round), Windows/WebView2/MT5 native acceptance. The bat and
  bootstrap changes are verified statically and by their guard /
  fake-driven tests; their first runtime exercise is the Windows
  smoke.
