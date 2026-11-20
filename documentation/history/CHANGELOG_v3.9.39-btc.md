# v3.9.39-btc

## v3.9.39 — Legacy analytics integrity audit

Legacy analytics now validate all captured pending/resolved rows before publishing metrics. Unknown/ERROR states, corrupt expiry, incomplete terminal evidence, incoherent price/R:R/return geometry, malformed metadata and naive/reversed/future chronology block readiness for review. Source rows remain unchanged. Aware offset timestamps are normalized to UTC; scalar/text firing times must agree.

Equity and recent records use recorded resolution time, with setup-ID ordering for ties, rather than firing order. Resolution time is not broker fill time. Finite sums, compensated running totals and overflow guards prevent ready non-finite totals, profit factor or drawdown. WIN/LOSS-only statistics, zero-return expiry exclusion and null profit factor when no losses remain unchanged. Explicit legacy rounding tolerance permits older target/gap R precision; this is not exact-fill certification.

**Checks:** 1,223 tests passed, no skips; 36 new methods. Controlled SQLite and Flask test-client validation, chronology, historical rounding and finite-aggregate boundaries tested. Source and fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.39_LEGACY_ANALYTICS_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade impact:** existing reports can become blocked if old rows lack valid resolution times, geometry or metadata, or contain ERROR outcomes. Back up and reconcile evidence; do not reset history just to recover a ready label. No automatic history repair, schema migration, new strategy, automatic execution or regenerated DOCX. Reporting validates supplied records, not authenticated fills, net cash or profitability. Windows/MT5, actual costs/fills, load and holdout/demo remain unverified.

