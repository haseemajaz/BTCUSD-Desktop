# BTCUSD Desktop — Round 75 package notes (Steps 0–1)

**Engine version:** unchanged, **3.9.102-btc** (single source:
`application/engine/_version.py`). Round 75 is the follow-up programme from
`BTCUSD-Desktop-Round75-Improvement-Audit.md`; this package completes
**Step 0 (land & patch)** and **Step 1 (cheap server wins)**. Steps 2–5
(logging, One Engine, state/storage, polish) and Visual Bundles A/B remain
for later rounds.

## First: Round 74 is landed

- Round 74 was committed and tagged **`round74`** in git (its package doc
  previously claimed the tag before it existed — now true).
- The Round 74 release ZIP was built by `scripts/build_release.py`
  (manifest regenerated at 255 entries and verified) and its suite re-run
  from a clean extraction (see Validation for one load-sensitive flake).

## Step 0 — land & patch

- **Security pin bump:** Flask 3.0.3 → **3.1.3** and flask-cors 5.0.0 →
  **6.0.0** (pip-audit flagged 4 known vulnerabilities in the Round 74
  pins). Full suite verified green under the new pins before shipping.
- **Bootstrap version check:** `application/bootstrap.py` previously
  accepted an existing `.runtime/venv` if its packages merely *imported*,
  so pin bumps never reached installed users. It now also compares every
  installed distribution against the pinned requirements (following `-r`
  includes) and reinstalls — with the same consent prompt — on drift.
- **Lint cleanup:** ruff F401/F541 classes cleaned across the tree
  (129 autofixes + 3 intentional patterns annotated: the `backtest`
  availability probe in `server.py` and one test-fixture re-export).
  Remaining ruff debt is 32 F841 + 1 F402, deliberately deferred to
  Step 2's human review (in trading code an "unused" local can be a
  deliberate side effect). One autofix initially removed a re-exported
  fixture name (`observe`); restored with a `noqa` note — the full suite
  is the arbiter and it is green.
- **CI made stricter:** the pip-audit step no longer ends in `|| true`
  (vulnerabilities now fail the build), and the Linux job also runs the
  design-token sync check and `ruff check --select E9,F401,F541`.
  `.gitignore` now covers `dist/` and `*.zip`.
- CI itself has still never run — the repo has no remote yet. Creating
  the remote and watching one green run remains an explicit open item.

## Step 1 — cheap server wins

- **Page-byte caching:** pages and vendor scripts (up to ~230 KB) were
  re-read from disk on every request. `server._read_text_cached` now
  caches decoded text keyed by (mtime, size) for the workspace, dashboard,
  backtest, radar and terminal pages, the publication guard and the
  vendored Chart.js — edits still invalidate naturally, and error
  semantics (404/503 bodies) are unchanged.
- **CSP report-only:** HTML responses now carry a
  `Content-Security-Policy-Report-Only` header (`default-src 'self'`,
  `object-src 'none'`, …). Report-only records violations without
  breaking the inline-heavy pages; enforcement is a later step.
- **Standalone GET auth:** API reads were open to any client able to
  reach a non-loopback bind. GET/HEAD `/api/*` from a non-loopback remote
  now requires the API token and fails closed (401) when none is
  configured. Loopback — the desktop app and a local browser — is
  completely unaffected, and pages are not gated.
- **`public_data` executor reuse:** the hub created and destroyed a
  `ThreadPoolExecutor` on every refresh cycle. It now owns one lazily
  created pool, reused across cycles and shut down by `stop()`.
- **Dead code removed:** `application/engine/dashboard.py` (384 lines,
  a parallel HTML renderer) had **no production or test importer** and
  was deleted. It remains recoverable from the `round74` git tag.
- **HTML version stamping:** `market_terminal.html` CSS comments cited
  "v3.9.103", a version that never shipped — corrected to v3.9.102, and
  `scripts/build_release.py` now fails the build if shipped HTML
  references any version newer than the release. The builder's ZIP label
  is a `--label` argument (default `Round75`) instead of a hardcoded
  "Round74".

## Validation

- New regression file `tests/test_round75_step0_step1.py`: **15 tests**,
  all passing (pins, bootstrap check accept/reject, CI gates, gitignore,
  lint gate, page cache serve/invalidate/missing, CSP header, remote-401
  vs loopback, executor reuse, dead-module absence, HTML version check,
  builder label).
- **Full suite: 3,062 tests passed, 0 failures** in the working tree
  under the new pinned set (3,047 Round 74 + 15 new).
- Bootstrap version check verified directly: a venv on the old pins is
  rejected (reinstall), a venv on the new pins is accepted.
- Known flake, recorded honestly: in two full-suite runs from the Round
  74 clean extraction, exactly one timing-sensitive web-cycle test
  (`test_v3_9_38_legacy_resolution`) failed while the sandbox was under
  heavy parallel load; the same file passes standalone in both trees and
  the full suite passes in-tree. Treat as load-sensitive, not a package
  defect; re-run on an idle machine if it ever appears locally.
- Not run (unchanged from Round 74): the Playwright/browser suite and
  Windows/WebView2/MT5 acceptance — still the local
  `LOCAL_DEMO_ACCEPTANCE.md` step on the user's machine.

## Safety posture

Unchanged: DEMO-only auto-trading (REAL/CONTEST blocked), starts
DISARMED, publication/freshness gates untouched. No strategy, indicator,
risk or execution code was modified in Steps 0–1; the server changes are
serving-layer only (caching, headers, read auth, executor lifecycle).
