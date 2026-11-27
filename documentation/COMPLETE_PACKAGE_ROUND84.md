# BTCUSD Desktop — Round 84 Complete Package

Engine 3.9.102-btc · Round 84 · supersedes Round 83

Round 84 executed the Round 84 audit's six bundles in the suggested
order (1 → 2 → 3 → 6 → 4 → 5). Two audit corrections were found and
are recorded in Bundle 5.

## Bundle 1 — Dead :root archaeology

Every served view carried pre-sync legacy `:root` blocks (dashboard's
`--bg0:#04060e` at line 8, market_terminal's #23d6a2 palette, …) whose
definitions were all shadowed by the synced shared.css block later in
the cascade. A cascade proof (winners computed with and without the
legacy blocks, both themes) showed **zero winner changes**, and 12
blocks were removed across the five served views.
`tests/test_round84_dead_roots.py` guards it: no `:root` blocks may
exist outside the synced style regions, and every view's cascade
winners must equal shared.css's values in both themes.

## Bundle 2 — server serve() tranche

`tests/test_round84_serve.py` (11 tests): serve()'s validation arms
(bind host/port, signal-flag type, remote-bind token strength, token
ASCII), the happy path with `app.run`/workers patched (no socket is
bound), KeyboardInterrupt as a clean stop, incomplete worker shutdown
raising SystemExit, signal ownership installing **and restoring**
handlers, the main-thread requirement, and scanner_loop's two early
returns.

## Bundle 3 — Mid-tier tranche

`tests/test_round84_midtier.py` (12 tests): analysis_export's
validation arms (`_candles` limits, snapshot builder, `_signal_rows`
geometry/numerics), corrupt-candle rejection in
`validate_export_snapshot`, `desktop_directory()`'s env-driven
candidates incl. the create fallback, and the missing-source export
error; signal_filter's `recalibrate_confidence` wrapper,
`format_signal_report`, `SignalDedup` window/metadata validation,
`SignalFilter.process` control validation, and
`compute_mtf_confluence`'s vote-bias arms.

## Bundle 6 — bootstrap.py tests

`tests/test_round84_bootstrap.py` (9 tests): the embedded
`_VERSION_CHECK` program executed with the real interpreter against
temp requirements files (matching pin passes; drifted/missing pins
fail; `-r` includes followed), and `main()` behind platform +
subprocess fakes (healthy venv launches without install, fresh venv
created after consent, declining cancels, pin drift triggers the
install offer, missing pythonw is a repair error). No real venv is
created and nothing is installed or launched.

## Bundle 4 — Secondary-widget JS literals

Dashboard's equity/Monte-Carlo charts, grade and badge colours,
backtest's chart builders, and workspace's paper-trade canvas now read
the palette: `paletteRgba()` derivations for grid/gradient/bar alphas,
a new `--on-red` token for badge text on red, `orange`/`onRed` added
to `readPalette()`, and the stale per-render `Chart.defaults` stomps
(dark values that overrode the theme in light mode) replaced by the
shared `themeChartDefaults()`. Workspace's canvas — which carried
hand-tuned near-token hexes and ignored the light theme — reads its
tokens via getComputedStyle at draw time.
`tests/test_round84_js_literals.py` guards all converted surfaces;
the only exempt form is the established PALETTE fallback idiom.

## Bundle 5 — market_terminal palette single-source

`themeColor()`'s hand-maintained dark→light dictionary (14 pairs) is
gone. Drawings persist the dark-theme hex as a **data key**;
`THEME_COLOR_TOKENS` maps each key to its `--chart-*` token and
`themeColor()` returns the active theme's computed value. The two
orphan colours gained tokens (`--chart-trigger`, `--chart-pink`);
`chartPalette()` exposes them; drawZones' arguments go through the
palette proxy; the stored-data defaults are named constants
(`DRAW_COLOR`/`FIB_COLOR`). `tests/test_round84_terminal_palette.py`
drives the real `themeColor()` in node with shared.css-fed stubs and
pins its outputs to the old dictionary's exactly, in both themes.
The JS literal guard now covers all five served views.

**Corrections recorded.** (1) Round 83's `--chart-up:#00e096` /
`--chart-down:#ff3355` token definitions were dead on arrival: the
Round 77 terminal block later in each `:root` (#23d6a2 / #ff5c75)
already won the cascade, so the effective values were always the
terminal ones. Round 84 removed the dead duplicates — winners
unchanged, pinned by test. (2) The audit's "41 hexes" for
market_terminal counted the dictionary's keys *and* values; the
presentation half is what was hand-mirrored, and it is the half that
no longer exists.

## Fallout fixes (recorded)

The first full-suite run after the bundles surfaced 11 failures in
older harnesses whose extracted functions gained palette
dependencies; the harnesses now stub `PALETTE` / `paletteRgba` /
`themeChartDefaults`, the workspace contract loads the colour-key
constants, the Round 77 chart-defaults assertion tracks the new
contract, and one unused import was removed. Final in-tree suite:
**3,425 tests OK**.

## Verification

- In-tree full suite: 3,425 tests OK.
- Two consecutive release builds byte-identical; package integrity
  verified from a clean extraction (root + engine manifests).
- Full suite re-run from the clean extraction; coverage floors
  checked with the shipped checker against the extraction's coverage.
- Token sync and JS syntax gates pass; ruff E9,F clean on
  `application/` + `scripts/`.

Not run (unchanged, user-gated): Playwright/Chromium suites, CI (the
repository has no remote), Windows/WebView2/MT5 native acceptance.
