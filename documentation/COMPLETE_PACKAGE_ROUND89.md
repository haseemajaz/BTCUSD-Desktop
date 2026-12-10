# BTCUSD Desktop — Round 89 Complete Package

**Engine version:** 3.9.102-btc (unchanged) · **Date:** 2026-12-10
**Baseline:** Round 87 shipped package (ZIP sha256 `da9bfea8…fc96`),
verified at the Round 89 audit.

The Round 89 audit — scoped to dependency freshness, the one
dimension that changes without code landing — found every pin
current except pandas, one patch behind. This round is that bump,
done by the project's own convention.

## pandas 3.1.1 → 3.1.2

The pin in `application/engine/requirements.txt` moves to the
latest patch release. Two agreement points moved with it: the
Round 77 platform test's pin assertion, and
`THIRD-PARTY-NOTICES.md` — the notices-agreement guard caught the
third copy during the first full-suite run on the new pin, which
is exactly what it exists for. Bootstrap's pin-drift check carries
the bump to existing installs on next launch (the private venv is
offered a reinstall when installed versions differ from the pins).

Deliberately not bumped: pywebview (5.4 pinned, 6.2.1 latest).
The shell is verified only by the Windows native pass, which has
not run yet; evaluating the major version is queued behind that
acceptance, as its own scoped change.

## Verification

- Full suite on pandas 3.1.2 in-tree, and re-verified from the
  shipped ZIP's clean extraction — see the delivery figures.
- Not run (unchanged, user-gated): Playwright/Chromium, CI (no git
  remote), Windows/WebView2/MT5 native acceptance.
