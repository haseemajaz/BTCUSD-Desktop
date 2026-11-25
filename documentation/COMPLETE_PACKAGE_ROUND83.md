# BTCUSD Desktop — Complete Package, Round 83

Engine version unchanged: **3.9.102-btc**. Auto-trading remains DEMO-only
(REAL/CONTEST blocked) and the app starts DISARMED. No production logic
changed in Bundles 1–3 (tests, gates, floors); Bundle 4 changes only
where dashboard colours come from — dark-theme rendering is unchanged,
and light-theme rendering is corrected where literals had frozen
dark-theme values.

## Bundle 1 — Lint the tooling (commit 42bac94)

Both ruff gates (CI and the release builder's `check_ruff`) ran on
`application/` only, leaving the repo's own tooling unlinted — with two
live F401s in it, in the gate scripts themselves. Removed the unused
`sys` imports from `scripts/check_js_syntax.py` and
`scripts/sync_design_tokens.py`, and widened both gate invocations to
`application/ scripts/`. The builder gate is verifiable here and passes;
the CI half remains unverifiable until the first push (no remote).

## Bundle 2 — Radar tranche (commit 4f4d744)

`trade_radar.py` was the last sub-80 engine module at 69.6%, with 120 of
its 125 missed lines inside `scan_trade_radar`'s setup families.
`tests/test_round83_radar.py` (27 tests) drives every family — base-loop
pullback/breakout/squeeze crafts (probed EMA-distance and width-
percentile frames), the full Fib packet family (confluence, inverse and
stacked FVGs, delivery chain, nested FVGs, time windows, MTF clusters),
SMC blocks/compression/rejections, and the MA/RSI family (ribbon,
divergence, centreline, MACD+ADX, BB/KC squeeze, VWAP, stochastic RSI) —
plus the validation arms. **trade_radar.py 69.6% → 98%** (with the radar
test files alone); it joins the per-file floors at 70.

## Bundle 3 — Server helpers tranche + signal_filter rider (commit 8281377)

`tests/test_round83_server_helpers.py` (13 tests): `_score_conf`
category counting with direction/RR gates and the malformed-signal
swallow; `_save_best_setups_to_db` driven with patched persistence
(grade A/B paths, named-lead preference, balanced/weak skips,
already-fired and save-error containment — no real DB writes);
`/api/position-size` valid/invalid; `/api/db/export` success/failure;
`/api/db/clear` rejection arms only (the deletion path is never invoked
from tests). Rider: `compute_regime` VOLATILE/TRENDING/RANGING arms and
`compute_htf_bias` direction/weight/short-history arms with probed
frames. **server.py floor raised 80 → 85.**

## Bundle 4 — Canvas & chips colour honesty (commit 4b2678d)

The colour guard's third scope gap closed. New tokens in shared.css
(both themes): `--chip-kz/-fib/-htf/-prob` (+ tint backgrounds and an
HTF line colour), `--chart-up/-down`, `--candle-down`, `--chart-line`,
`--glass` — identity colours identical across themes, grid/glass
theme-split. The dashboard's KZ/FIB/HTF/PROB chips now use `.pp`
modifier classes like their siblings; the `#bcontext` line and a
warning banner read tokens instead of inline literals. The canvas
chart's `draw()` reads `readPalette()` for every colour (axis text was
exactly `--muted2`; EMA lines are now `--purple/--blue/--amber`; the
last-price tag is `--Bitcoin` with `--on-accent` text; the backdrop is
`--bg0`, matching its container — it previously painted the dark-theme
near-black in light mode too), with alpha variants derived by the new
`paletteRgba()` helper in theme_shared.js. Guard:
`tests/test_round83_visual_guard.py` bans colour literals in style
attributes across all six views (JS-generated `${...}` attributes are
data-driven and exempt) and inside `draw()`, and exercises
`paletteRgba` through the node harness.

Two audit corrections recorded: the HTF chip's `#f0b429` never matched
`--Bitcoin` (it is its own hue, now `--chip-htf`), and the R82 "chart
fontSize" stretch item does not exist (zero chart-option literals;
canvas font sizes are device pixels and stay literal by design).

## Validation

- Full suite from the shipped ZIP's clean extraction (see the release
  record for the count), integrity OK (root + engine manifests),
  two builds byte-identical.
- Coverage floors all hold, including the new trade_radar 70 and the
  raised server 85.
- Ruff (full rules) clean on `application/` + `scripts/`; the widened
  E9,F gate passes in the builder; token sync and JS syntax gates pass.

## Still not run / user-gated

Playwright/Chromium (never run), CI (no git remote — first push is the
unlock), Windows/WebView2/MT5 native acceptance
(`documentation/LOCAL_DEMO_ACCEPTANCE.md`). The v3_9_18 process-lock
contention sensitivity remains an open observation (R82's budget
widening was hardening, not a diagnosis). Remaining JS colour literals
outside this bundle's scope — secondary dashboard widgets and the
backtest/workspace/market_terminal scripts — are the known visual
frontier for a future round.
