# BTCUSD Desktop — Round 85 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-06
**Baseline:** Round 84 shipped package (ZIP sha256 `bc4faa84…1258`),
independently re-verified at the Round 85 audit (hash + integrity).

Round 85 is a tail round by design: the audit found the large
surfaces closed (colour literals guarded in CSS, style attributes
and scripts across all views; every engine module 86–100%) and
proposed five small bundles. All five were implemented in sequence.

## Bundle 1 — Shared scrollbars + selection + snapshot typography (V1)

`::selection` existed nowhere and scrollbar styling lived only as
dashboard-local panel rules; the other views scrolled with
OS-default bars against the dark UI. shared.css now carries
token-driven page scrollbar colour, webkit thumb/track, and a
`::selection` accent pair, synced into every view; dashboard's
ID-selector panel rules (2px panels, the hidden #sbar bar) still win
on specificity and are untouched. market_terminal's canvas and PNG
snapshot moved from bare Arial to the `--font-ui` stack (18 font
strings; the snapshot layout measures text dynamically, so widths
adapt). Guard: `tests/test_round85_surfaces.py` (4 tests).

## Bundle 2 — SingleInstance real-lock tests + desktop_app slice (T1)

desktop_app.py's safety core was only ever exercised through stubs.
`tests/test_round85_desktop_app.py` (12 tests) now drives the real
fcntl SingleInstance lock (acquire → contention raises → release →
re-acquire; stale file content does not block), SetupAPI's
single-use arm semantics (exact payload key set, invalid limits
rejected, cancel-before-commit stops trading, preview after close
rejected), SetupControl supersede/closing, and expose_setup with a
fake window. The run() webview orchestration stays GUI-bound and
untested by design.

## Bundle 3 — Small-tool sweep (T3)

`tests/test_round85_small_tools.py` (8 tests): the coverage-floors
checker's own main() (usage → 2, violations → 1, pass → 0, against
temp coverage JSON); logutil's handler edges (missing stdout is a
no-op, stream errors are swallowed); public_data_check's main with
a canned snapshot; diagnose_mt5_history's missing-MT5 exit (code 2)
and its happy path with a fake MT5 feed module (payload written,
disconnect in finally).

## Bundle 4 — Bugbear mechanical tranche (T4)

All 20 B904/B905/B007 sites resolved: pairwise idioms replace
offset zips (calibration ×2, ma_rsi ×2); `strict=True` added only
where lengths are provably equal — context_csv and news_gate
validate row width immediately before, gui_dashboard's three column
lists are literal 8/8/8, and the three test sites were verified
against their fixtures (one by executing it: exactly 7 items);
unused loop variables renamed; four deliberate replacement raises
gain `from None`. The gates widen deliberately (per the pyproject
comment): `E9,F,B904,B905,B007` in pyproject, the builder's
check_ruff, and both CI jobs — the historical
`ruff check --select E9,F` prefix is preserved in the CI lines, so
the Round 77 string assertion still holds. One documented exception:
scanner.py's alert loop keeps its `tf` target under a noqa, because
two AST-extraction tests (v3_9_20/v3_9_35) pin the loop's target
text — renaming it broke both, which is how the exception was found.
B023 (55 loop-closure sites, sampled benign) was deliberately not
adopted.

## Bundle 5 — Scanner second tranche (T2)

`tests/test_round85_scanner.py` (16 tests) extends the Round 80 AST
harness's successful cycle through the post-scan pipeline Round 80
drove only with an empty signal map: status printers, watchlist /
candle-matrix / zone-event audit rows, the health-snapshot arm, the
dashboard update, publication expiry (quote validated at entry, aged
out at publication), the loop's KeyboardInterrupt / ValueError /
generic-exception arms, and the full alert pipeline — vote block,
grade-C skip, shutdown break, empty reserve slot, drift quarantine,
news block, portfolio block, admission block, and one happy
publication that fires the alert. The probe pattern had to satisfy
the real lifecycle gates (CONFIRMED_MARKET policy, closed-candle
timestamp, ≤0.20R gap, ≥1.8 live RR from the executable price) —
each rejection the gates returned during development is a gate
working as designed.

## Verification

- **3,465 tests OK** in-tree and from the shipped ZIP's clean
  extraction (3,425 baseline + 40 new: 4 surfaces, 12 desktop_app,
  8 small tools, 16 scanner). ZIP: 741 files, two builds
  byte-identical (hash in the accompanying .sha256 file). Integrity
  OK from the extraction (root 7, engine 298). All coverage floors
  pass; total coverage **96.5%** (from 96.2%).
- Measured moves: scanner.py 87.9% → **97.5%** (well past the
  audit's ~91–92% estimate — the alert pipeline was most of the
  residue); check_coverage_floors.py 59.4% → 96.9%; logutil.py →
  100%; public_data_check.py → 100%; diagnose_mt5_history.py
  25.9% → 92.6%; desktop_app.py 70.8% → 72.7% (below the audit's
  ~78–80% estimate — the GUI-bound run() body weighs more than the
  testable slice; reported as measured).
- Fallout caught by the extraction run: the diagnose missing-MT5
  test passed standalone but failed in the full suite, because
  test_mt5_feed_safety installs a stub MetaTrader5 in sys.modules
  that lets mt5_feed import. The test now forces the mt5_feed
  import failure via sys.modules and is hermetic in any order;
  the package was rebuilt after the fix.
- Ruff gates (builder + widened selection) pass; JS syntax gate
  passes; design-token sync re-run.
- Not run (unchanged, user-gated): Playwright/Chromium, CI (no git
  remote), Windows/WebView2/MT5 native acceptance.
