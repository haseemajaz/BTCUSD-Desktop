# BTCUSD Desktop — Round 87 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-08
**Baseline:** Round 86 shipped package (ZIP sha256 `20b3ef76…6d6`),
verified at the Round 87 audit (3,499 tests from extraction).

The Round 87 audit, scoped to the Round 86 surface, found one
escape and one untested branch. Both are fixed in this single
small bundle.

## Acceptance checklist brought under the 3.12 floor (F1)

`documentation/LOCAL_DEMO_ACCEPTANCE.md` — the live Windows
acceptance checklist — still instructed "Python 3.12/3.11" in its
current Installation section, the one surface the Round 86 sweep
missed. The current item now reads 3.12-only, with the reason
recorded inline (the pinned numpy/scipy ship no 3.11 wheels). The
cumulative "continue prior rounds" addenda deeper in the file
describe earlier rounds' acceptance scope and remain as history,
as do the dated COMPLETE_PACKAGE_ROUND*.md notes. The Round 86
floor guard now also asserts the acceptance doc's current section,
so the document cannot drift out of the floor again.

## Bootstrap probe-integration test (T1)

Round 86 unit-tested the venv interpreter probe both ways, but no
test drove `main()` itself into the repair-message branch.
`tests/test_round87_bootstrap_probe.py` reuses the Round 84 fake
harness with the probe programmed to fail: a stale venv now
provably raises the RuntimeError naming `.runtime` and Python
3.12, and the healthy arm still launches (main returns 0).

## Verification

- New tests: 1 guard extension (floor file now 9 tests) + 2
  probe-integration tests; the Round 84 bootstrap battery and the
  full suite re-verified from the shipped ZIP's clean extraction —
  see the delivery figures.
- Not run (unchanged, user-gated): Playwright/Chromium, CI (no git
  remote), Windows/WebView2/MT5 native acceptance — whose
  checklist this round corrected.
