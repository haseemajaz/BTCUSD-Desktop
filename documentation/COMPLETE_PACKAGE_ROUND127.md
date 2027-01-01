# BTCUSD Desktop — Round 127 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-31
**Baseline:** Round 113 shipped + published package (tag `round113`),
3,718 tests, CI green on Linux + Windows.

Round 127 is the dependency-currency bundle (A) from the Round 127
improvement audit, with the eighteen carried Infos riding along (B).
Round 96 (2026-12-12) had confirmed the feature surface converged
with evidence and shipped nothing; Rounds 97, 98, 99, 101, 104, 108
and 113 each shipped one small bundle, and the surface was declared
converged again after each; Rounds 100, 102, 103, 105, 106, 107, 109,
110, 111, 112, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124,
125 and 126 (2026-12-15/26) confirmed convergence again with
evidence and shipped nothing — each recording its findings as Infos
with specified fixes, riding along in the next justified bundle.
That condition is now met, and met strongly: three pins went stale
in the five days since Round 126, one of them a security release —
flask-cors 6.1.0 naming CVE-2026-160572 — alongside numpy 2.6.0 and
coverage 7.18.1. The unlock list names exactly this event ("a
dependency or platform event: a pin going stale with a security
fix"), the same shape as Round 113 A1 (a single ruff patch bump),
only stronger. The Round 127 audit is the next cycle under aan's
standing instruction to run the do-it-all prompt after every
prompt: it honoured that in full but scoped tightly to ground that
can justify reopening — baseline re-verified, dependencies
re-checked live, the carried Infos weighed on their own merits,
new adversarial ground probed (six areas none of the thirty-one
earlier studies covered), and any genuinely new candidate held to
the post-convergence bar. The new ground held except for one new
Info (Round 127 P2m, the IPv6-loopback webhook spelling), which
rides along in Bundle B. Safety boundaries are unchanged
throughout: DEMO-only execution, REAL/CONTEST blocked, starts
DISARMED, no engine, safety-gate, freshness-gate, readiness, or
execution-path changes. Webhook per-event selection, audit-log
rotation, CSP enforcement, a real README screenshot, and
Esc-to-cancel in the trade-setup popup remain the owner's choices
and are not built. The MetaTrader5 pin (5.0.4424), pywebview
(5.4), and the Playwright dev pin are deliberately unchanged,
deferred to their existing gates. Apart from these two bundles,
the feature surface remains converged until an unlock lands
(Windows native acceptance, Playwright approval, or one of the
excluded decisions above).

## A — Dependency currency

**A1 — numpy 2.5.5 → 2.6.0.** Released 2026-12-28. Admissibility
was checked, not assumed: `requires_python >=3.12` fits the
repo's exact 3.12 floor; the cp312 `win_amd64` wheel exists;
pandas 3.1.2 declares `numpy>=2.0.2` and scipy 1.18.1 declares
`numpy<2.8,>=2.0.0`, so 2.6.0 sits inside both ranges; a grep
over the whole engine tree (code and tests) finds no use of
anything 2.6.0 removes or deprecates (no `np.dot` / `.dot(`
with multi-dimensional operands, no `linalg.qr` `'full'` /
`'economic'` modes, no `isfortran`, `np.insert`, `np.require`,
`lapack_lite`, `mypy_plugin`). The 2.6.0 behaviour changes that
could bite indirectly (`numpy.insert` out-of-bounds now raising
`IndexError` consistently; `concatenate` / `choose` raising
`OverflowError` for out-of-range Python ints) run through
pandas/scipy internals, which is exactly what the full gate
under the new pin exercises. Pin updated in
`application/engine/requirements.txt` (and the local venv).

**A2 — flask-cors 6.0.5 → 6.1.0 (security release,
CVE-2026-160572).** Released 2026-12-29. The release notes name
the fixes: whole-origin regex matching now requires a full match
against the entire `Origin` header (`re.Pattern.fullmatch`)
instead of a prefix match, so unanchored regexes such as
`r"https?://example\.com"` no longer also accept look-alike
suffix domains (`https://example.com.evil.test`); mixed
compiled/string resource-regex specificity sorting; stop
double-decoding `request.path` during resource matching; fail
closed on dot-segment path-traversal mismatches (completing
CVE-2020-25032); warn on wildcard origins with credentials.
No config change: the app passes a literal origin string,
unaffected per the migration note. **Honest exposure
statement:** this is a security fix in a pinned dependency,
not a live vulnerability in the shipped app. CORS is only
enabled when the `BTCUSD_CORS_ORIGIN` env var is set, and it is
passed as a single literal string (`CORS(app,
origins=[cors_origin])`, `server.py:139-142`) — a literal
origin, unaffected by the CVE. The hole would only bite if an
operator put a regex in that env var, which nothing documents.
One caveat, stated openly: a local `pip-audit` run against the
pinned versions reports "No known vulnerabilities found" —
the CVE advisory had not yet propagated to the OSV database
pip-audit queries when the audit ran, so the upstream release
notes (read live) are the evidence, not the audit tool. CI's
pip-audit step will say the same until the advisory lands.
Pin updated in `application/engine/requirements.txt` (and the
local venv).

**A3 — coverage 7.18.0 → 7.18.1.** Released 2026-12-27, patch
release, dev/CI only. Pin updated in `requirements-dev.txt`,
both CI jobs, and the two pin-enforcement assertions
(`tests/test_round77_platform.py:41`,
`tests/test_round92_presentation.py:60`). The Round 113 ruff
pin test is the model for updating them. No behaviour change
the engine can observe; the bump keeps the dev pin current the
same way Round 113's ruff bump did.

## B — The carried Infos ride along

Eighteen Infos now ride alone; sixteen have a specified fix,
each with a regression test in the new
`tests/test_round127_bundles_ab.py` (35 tests). Two have no fix
proposed and are left exactly as recorded (Round 117 P2, the
doubled history-load prefix — honest text; Round 123 P2f, the
whitespace-joined timeframe entry — splitting would change
`_text` semantics globally). In fix-site order:

**B1 — Out-of-range history metrics clamp (Round 114 P2,
widened by Round 125 P2k — one fix covers both Infos).**
`_clean_stored` in `backtest_history.py` now clamps
out-of-range metrics to `None` at load: counts
(`total_trades`, `wins`, `losses`) must be non-negative
integers, `win_rate` in [0, 1], `profit_factor` and
`average_holding_bars` non-negative. `max_drawdown_r` is NOT
clamped: drawdown is `equity_r − peak`, so a negative value
is the convention. `total_r` / `avg_win_r` / `avg_loss_r` /
`expectancy_r` carry no range (legitimately negative), and
`adequate_sample` is already boolean-gated by `summarize_run`.
Previously a hand-edited history file's `win_rate: 1.5`,
`wins: 5.5`, `profit_factor: -1` or `average_holding_bars: -3`
loaded verbatim.

**B2 — Equity empty-points aria-label reset (Round 115 P2).**
The empty branch in `paperEqLoad` (`dashboard.html`) destroys
the chart and returns, but returned before resetting the
canvas aria-label, so it still described the previous draw.
One-line reset in the empty branch, the same shape as the
catch below, plus a node test.

**B3 — Bps rejection reason precision (Round 119 P2).** The
actual spread in the rejection reason is now shown with four
decimals (`:.4f`): a 15.002 bps spread was rejected as
"Spread 15.00 bps exceeds maximum 15.00 bps",
self-contradictory on its face. The cap itself is unchanged
(`risk_manager.py`).

**B4 — CRLF journal notes normalised (Round 120 P2).**
`validate_note` now normalises `\r\n` → `\n` before the
control-character check, so a CRLF multi-line note is
accepted where the LF version is. A lone CR is still refused
(fail-closed).

**B5 — DEL and C1 refused in journal notes (Round 122 P2a,
extended Rounds 123/124).** The control-character check in
`validate_note` missed DEL (`0x7f`) and the C1 range
`0x80–0x9f`; it now refuses them, plus boundary tests.

**B6 — Minimal shape per radar arm (Round 122 P2b, widened
Round 123, confirmed live for fib in Round 124).** A
gate-passing packet with no fields left the radar stamp
"Updated …" with a green dot while its cells read
"Unavailable" / "WAIT": freshness (`PublicationGuard.packet`)
is not schema validation. New `radarArmComplete` in
`radar.html` requires a minimal shape per arm (matrix: a
`coverage_pct` in range; smc/ma/fib: a non-empty `timeframes`
object), and the `all` computation requires it alongside
freshness.

**B7 — `alignment_pct` range check, matrix line (Round 122
P2c).** `pctInRange` guards `alignment_pct` to 0–100 in the
coverage line, the same way `coverage_pct` was already
guarded: `-5` rendered "-5% aligned".

**B8 — `alignment_pct` range check, smc/ma bias lines
(Round 123 P2d).** The same `pctInRange` guard in
`renderSMC`'s smcBias line and `renderMomentum`'s momBias
line: smc −5 rendered "BULLISH · -5%", ma 150 rendered
"BULLISH · 150%".

**B9 — Non-enum smc trend / ma bias validation (Round 123
P2e).** New `enumLabel` in `radar.html` validates a rendered
packet field against the values the engine emits, falling
back to the neutral value: a non-enum smc trend (`structure:
{trend: 5}` → "M5 · 5 | No fresh break") now falls back to
"WAIT", a non-enum mtf bias to "WAIT", a non-enum per-frame
ma bias to "NEUTRAL". **Deviation from the audit spec,
documented:** the audit's "BULLISH/BEARISH/WAIT" enum is
narrower than the engine's real enums — smc trends also
include TRANSITION and INSUFFICIENT, mtf biases include
MIXED. A literal check would mislabel genuine engine output
as WAIT, so validation uses the engine's own enums
(smc trend: BULLISH/BEARISH/TRANSITION/INSUFFICIENT/WAIT;
mtf bias: BULLISH/BEARISH/MIXED/WAIT; ma per-frame bias:
BULLISH/BEARISH/NEUTRAL), with tests proving TRANSITION and
INSUFFICIENT still render.

**B10 — Non-list `requested_timeframes` dropped (Round 124
P2g).** `_clean_stored` now drops a non-list
`requested_timeframes` to `None` at load; only a list is a
params value. Previously `"M5"` stayed a `str`, `5` an `int`,
`True` a `bool`, while a dict dropped to `None`.

**B11 — Control characters refused in tag parts (Round 124
P2h).** `normalize_tags` now refuses a tag part containing
any control character (`ord(ch) < 0x20`, `== 0x7f`, or
`0x80 <= ord(ch) <= 0x9f`) before the whitespace collapse,
which would otherwise turn it into a space (`"a\x85b"` →
`"a b"` while `"a\x7fb"` was refused by the regex — the same
character class handled inconsistently inside one function).

**B12 — Non-object FVG skipped (Round 124 P2i).**
`renderZones` skips a non-object `nearest_actionable_fvg`:
`"boom"` rendered "M15 · undefined FVG · undefined".

**B13 — FVG type validated (Round 124 P2j).** `renderZones`
validates the FVG type against the BULLISH/BEARISH enum:
`type: 5` rendered "M15 · 5 FVG · tapped"; a non-enum type
now renders a plain "FVG".

**B14 — Malformed opened stamps excluded from date-filtered
views (Round 125 P2l).** `filter_trades` now excludes a
trade from a date-filtered view when its opened stamp does
not parse as a `YYYY-MM-DD` date: `"garbage"` passed a
date_from-only filter lexicographically but failed a
date_to filter. Without a date filter the trade is kept,
stamp as-is.

**B15 — Webhook loopback by address, not spelling (Round 127
P2m, new).** `validate_webhook_url` now uses
`_is_loopback_host`, which checks the parsed host with
`ipaddress` instead of only the string allowlist
(`LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}`):
the expanded IPv6 loopback `[0:0:0:0:0:0:0:1]` and the
IPv4-mapped form `[::ffff:127.0.0.1]` were refused for plain
http while `[::1]` was accepted. **Deviation from the audit
spec, documented:** the audit's specified fix
(`ipaddress.ip_address(hostname).is_loopback`) does NOT
accept the IPv4-mapped form — verified live,
`::ffff:127.0.0.1`.is_loopback is False. The implementation
also checks the mapped IPv4 address's `is_loopback`, so both
the expanded and mapped forms are accepted, with tests.

No other behaviour changes. Routes stay at 42.

## Verification

- 3,753 tests (3,718 baseline + 35 new) in-tree and re-verified
  from the shipped ZIP's clean extraction; total coverage 94.24%
  under the CI command, all per-file floors pass.
- Gate catches, fixed and re-verified: two pin-assertion tests
  still asserted the old pins (`test_vulnerable_pins_are_gone`
  asserted `flask-cors==6.0.5`; `test_requirements_header_names_the_reason`
  asserted `numpy==2.5.5`) — both updated to the Round 127 pins
  and passing; `test_pure_confluence_survives_explicitly_missing_native_dependency`
  timed out on its 20s subprocess budget under load (same flake as
  Round 124, load average ~6, suite 1,666s) and passes on isolated
  re-run. One extra fix found by the builder's own gate:
  `THIRD-PARTY-NOTICES.md` still listed flask-cors 6.0.5 and NumPy
  2.5.5 — updated to 6.1.0 and 2.6.0 in the same commit.
- Ruff 0.17.8 gate (E9,F,B904,B905,B007), design-token sync,
  and JS syntax gates green.
- ZIP integrity: root (7/7) + engine (332 entries) manifests
  verified from a fresh extraction; generated state (delivery
  log, run history, locks, databases) excluded from the ZIP;
  the ZIP's own hash is in its `.sha256` sidecar, not cited here.
- Not run (unchanged, user-gated): Playwright/Chromium,
  Windows/WebView2/MT5 native acceptance.
