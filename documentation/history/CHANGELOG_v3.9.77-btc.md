# v3.9.77-btc

## v3.9.77 — Backtest report publication repairs

Rejects explicit unavailable/malformed report readiness, revalidates results against accepted-run generation and state transitions, and returns structured JSON for nested report failures. Legacy reports without a readiness flag remain compatible; valid zero metrics and all trading/risk calculations are unchanged.

**Checks:** 2,296 tests (22 new methods), 94 actual-page browser scenarios, no final failures/errors/skips/captured warnings. All 114 previous test files unchanged. See `V3.9.77_REPORT_PUBLICATION_AUDIT.md` and `BUILD_VALIDATION.md`.

Native Windows/MT5 demo acceptance remains required before enhancements. Request-local checks are not a filesystem transaction or authentication of saved reports. Back up, stop processes and extract the full ZIP separately; no automatic runtime-data migration or start retry is performed.

