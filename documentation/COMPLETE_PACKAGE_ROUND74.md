# Round 74 — Foundations + One Look

This package builds on Round 73 (v3.9.102-btc) and changes **no trading
logic**: no strategy, indicator, publication/freshness gate, sizing,
risk limit, execution or storage behaviour is modified. The engine
version stays **3.9.102-btc**. What changes is the scaffolding around
the engine and the presentation layer — the two workstreams picked from
the Round 74 improvement audit.

## Foundations

- **Git.** The project now lives in a git repository. The delivered
  Round 73 state is the baseline commit, tagged `v3.9.102-r73-baseline`;
  this round is tagged `round74`. The `.gitignore` moved from
  `application/engine/` to the root (and also covers `.runtime/`).
  Local commit identity is a placeholder (`aan <aan@localhost>`) — set
  your own with `git config user.name/user.email`.
- **Single version source.** New `application/engine/_version.py` is the
  only place the version is defined. `server.py` (`APP_VERSION`),
  `desktop_host.py` (health endpoint), `desktop_app.py` (window title),
  `analysis_export.py` (`platform_version`), `audit_log.py` (default
  `rule_version`) and `scanner.py` (banner) all import it. This fixes
  real drift: exports, audit logs and the scanner banner previously
  stamped **3.9.76** while the app reported 3.9.102. Note: audit events
  written after this round carry `rule_version`
  `super-agent-3.9.102-btc`; older chained logs keep their original
  version and still verify (the version is data, not a constant check).
  `pyproject.toml` mirrors the version and `scripts/build_release.py`
  fails if the two ever disagree.
- **Pinned dependencies.** `requirements.txt` /
  `requirements-desktop.txt` now use exact `==` pins (previously open
  `>=` floors installed whatever PyPI served on first run):
  MetaTrader5 5.0.4424, pandas 2.2.3, numpy 2.1.3, scipy 1.14.1,
  Flask 3.0.3, flask-cors 5.0.0, win10toast 0.9, pywebview 5.4.
  Every pin was verified to exist on PyPI (MetaTrader5 as a win_amd64
  CPython 3.12 wheel). **Upgrade note:** an existing `.runtime/venv`
  keeps its previously installed versions — delete `.runtime/venv`
  while the app is stopped to adopt the pins on next launch.
  `requirements-dev.txt` (project root, development only) now declares
  what was previously undeclared: Playwright (browser tests),
  pip-audit, ruff.
- **Root documents.** `README.md` (run/develop/safety overview),
  `LICENSE` (proprietary, all rights reserved — a safe default added
  because the project shipped with no licence; replace it before wider
  distribution if you intend different terms) and
  `THIRD-PARTY-NOTICES.md` (component/licence inventory, seeded from the
  bundled Chart.js licence). `pyproject.toml` carries project metadata
  and a conservative ruff config (syntax/undefined-names only).
- **CI.** `.github/workflows/ci.yml`: Linux job (pinned deps, full
  unittest suite, pip-audit) and a **Windows job on Python 3.11 + 3.12**
  installing the full pinned desktop requirements — the first automated
  exercise of the actual target platform. CI cannot be validated from
  the build environment; check the first run on GitHub.
- **Scripted release.** `scripts/build_release.py` reads the version
  from `_version.py`, checks `pyproject.toml` agrees, regenerates
  `application/engine/MANIFEST_SHA256.txt`, verifies it with the
  project's own `integrity_check.verify_manifest`, and builds the
  package ZIP (excluding `.git`, `__pycache__`, `.runtime`, `dist`).

## One Look (visual)

- **Shared design tokens.** New `application/engine/shared.css` is the
  single source of truth for palette, typography, radii and type scale,
  using the values the later visual rounds had already converged on
  (bg `#0e141c`, panel `#17222e`, text `#edf2f8`, muted `#b3c2d2`,
  blue `#8ac0ff`, green `#88ddba`, red `#ff939c`, amber `#ffca79`),
  defined under **every alias** the views use (`--bg0`/`--bg`,
  `--bdr`/`--line`, `--white`/`--text`, `--font-ui`/`--fu`,
  `--font-mono`/`--fm`, …). Because pages are served as single files
  (and `trade_setup.html` is handed to WebView2 as raw HTML), the tokens
  are inlined into each view by `scripts/sync_design_tokens.py` as a
  marked `<style id="shared-design-tokens">` block placed last in
  `<head>`, so the unified tokens win over each view's historical
  `:root` overrides without deleting view-specific CSS. Edit
  `shared.css` and re-run the sync — never edit a copy. Chart Studio's
  light theme (`:root.light`, higher specificity) still wins in light
  mode. Side benefits: backtest numbers get a real monospace stack
  again (its override had silently set `--fm` to a sans font), and
  dashboard's neon originals (`#00e096`/`#ff3355`, muted `#3d5070`) are
  superseded by the house palette.
- **trade_setup.html joins the system.** Its nine most-used hex colours
  (74 occurrences) now reference the shared variables
  (`var(--text)`, `var(--panel)`, `var(--bdr)`, …) with identical values.
- **Dashboard parity (Advanced analysis).** Added the missing
  `<meta name="viewport">` (also added to Research/backtest), a visually
  hidden `<h1>`, `role="main"` on the main grid, and `role="img"` +
  `aria-label` on all three canvases. Canvas text now meets the house
  standard Chart Studio set in v3.9.102: price-axis, EMA and time labels
  go from 7–8 px to **11 px** in the canonical mono stack, label colours
  move from `#3d5070`/`#5a7090` to the readable `#9aa9bc`, EMA/last-price
  colours use the canonical accents, and Chart.js axis ticks go from
  8 px to 11 px.
- **Naming.** Window titles now follow one pattern — `BTCUSD · Trading
  workspace`, `BTCUSD · Advanced analysis` (was "Research Command
  Center"), `BTCUSD · Opportunity Radar`, `BTCUSD · Research` (was
  "Backtest & Analytics"). Chart Studio's title is unchanged because a
  contract test pins the `BTCUSD CHART STUDIO` brand string.

## Tests changed

- **Added** `application/engine/tests/test_round74_foundations.py`
  (14 tests, feature-named): version agreement across server/audit
  log/HTML labels/pyproject, no stale `3.9.76` literals in shipped code,
  requirements are pinned, every view carries the exact shared tokens,
  trade_setup uses variables, dashboard viewport/heading/landmark,
  labelled canvases, no sub-11 px canvas text in dashboard.
- **One existing assertion updated** (documented here, as in prior
  rounds): `test_desktop_v3988.py::test_root_has_exactly_one_runner`
  previously asserted the package root contains *only* `RUN_BTCUSD.bat`.
  Round 74 deliberately adds root documentation files, so the assertion
  now checks its actual invariant — exactly one `.bat` runner at root.
  No assertion was removed or weakened elsewhere.
- One implementation note: the scanner banner resolves the version with
  a **local import** inside `_start_runtime`, because existing tests
  exec the `BTCUSDScanner` class AST without module globals.

## Validation (Linux build environment)

- Full Python suite: **3,047 tests passed, 0 failures** (3,033 baseline
  + 14 new) — run **twice**: once in the audit environment and once in a
  clean venv installed with exactly the new pinned dependency set.
- Clean-extraction check: the built ZIP was extracted fresh and the
  suite re-run there (see below — final numbers in the delivery note).
- JS syntax: all 27 `.cjs`/guard files pass `node --check`.
- Design-token sync check passes; token block present exactly once in
  each of the 6 HTML files; viewport now present in all 6.
- Engine manifest regenerated by `build_release.py` and verified with
  the project's own `verify_manifest`.
- **Not** re-run: the Playwright browser suite (no Chromium in the
  build environment; token/dashboard changes are presentational and
  covered by the new Python contract tests, but the browser suite
  should be run on the target machine). Windows/WebView2/real MT5
  remain untested, as in every prior round — complete
  `LOCAL_DEMO_ACCEPTANCE.md` before relying on demo execution.

## Upgrade

Same rules as Round 73: stop new entries, close the old app, back up
the complete installation (paper database, `.runtime/trading/`,
`demo-risk-*.json`) and extract this package to a **new** folder. To
adopt the pinned dependencies, do not carry over an old
`.runtime/venv`. No schema migration. Never delete safety state to
bypass a warning.
