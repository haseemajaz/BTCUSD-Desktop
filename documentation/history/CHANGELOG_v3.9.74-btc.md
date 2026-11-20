# v3.9.74-btc

## v3.9.74 — Follow-up pre-enhancement repairs

Fixes stale same-ID selected levels and history-click revisions, residual sidebar/session/account displays, inline signal JSON attribute encoding, and excessive JSON nesting error handling. No strategy/risk/execution changes. **2,247 tests and 49 browser scenarios pass offline. Native Windows/MT5 demo acceptance is still required before enhancements.** See `V3.9.74_REVISION_BOUNDARY_AUDIT.md` and `BUILD_VALIDATION.md`.

Upgrade by stopping all processes, backing up data/config/logs, verifying checksums and extracting the complete ZIP separately. No automatic state migration or live-trading approval.


- Canonical current selection refresh and historical click safety.
- Clear sidebar/session/account status on unavailable publication; preserve finite zero accounts.
- Encode full JSON click arguments in all three dashboard card sinks.
- Normalize excessive JSON recursion at decoder/export/atomic serialization boundaries; HTTP JSON 422, no prevalidation writes.
- Ten new Python tests and nine browser scenarios. Existing tests and critical strategy/risk/feed logic unchanged.
