# v3.9.75-btc

## v3.9.75 — Persistence and alert-consistency repairs

Chart Studio now survives blocked/quota-limited browser storage with a visible not-saved warning, preserves invalid saved JSON rather than deleting it, validates saved drawing anchors, skips unmappable timestamp drawings, and labels alerts paused when no valid live quote exists. No strategy/risk/ledger/execution changes.

**Checks:** 2,249 automated tests, 65 actual-page browser scenarios, 56 new drawing contract assertions; zero final test failures/errors/skips/ResourceWarnings. An old destructive-cleanup static expectation and an import-time freshness fixture were corrected; production expiry rules and stale-rejection assertions remain unchanged. Native Windows/MT5 demo acceptance remains required before enhancements. See `V3.9.75_PERSISTENCE_ALERT_AUDIT.md` and `BUILD_VALIDATION.md`.

If browser saving is blocked, changes remain in memory only and alert firing state may not survive reload. Back up the installation, stop all processes and extract the full ZIP separately. No automatic state migration or live-trading certification.

