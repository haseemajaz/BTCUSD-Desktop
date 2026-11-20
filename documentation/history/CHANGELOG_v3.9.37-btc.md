# v3.9.37-btc

## v3.9.37 — Legacy SQLite boundary and ownership audit

Legacy setup resolution now requires a native positive SQLite-range integer ID, valid counts/metadata and an outcome-consistent return sign. Booleans cannot stand in for prices, scores, returns, tick times or query boundaries. Setup/signal identities and metadata are validated before opening SQLite; derived R:R must remain finite and positive. Numeric strings, supported real/Decimal values, valid zero-return expiry and conservative stop-gap returns remain supported.

Signal deduplication queries use the same canonical direction/timeframe/name written to storage. A SQLite write reservation serializes the check/insert across cooperating connections and processes. Database helpers deterministically close their owned connections; failed operations roll back, cleanup diagnostics preserve the original error, and successful-operation close failure is not silently reported as success. Tick insertion and retention share one sampled timestamp.

**Checks:** 1,147 tests passed, no skips; 36 new methods. SQL/commit/rollback/close failure injection, interrupted-transaction rollback, controlled two-connection reservation and four real concurrent subprocess writers tested. Source and fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.37_LEGACY_PERSISTENCE_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop writers and back up state. Review custom callers using ID aliases, blank/oversized identities, non-text metadata or booleans. No historical row repair, schema migration, new strategy, automatic execution or regenerated DOCX. IDs are not authorization/account isolation. Separate setup lookup/insertion is not one atomic admission; related exports are not one coherent database/file snapshot. Windows/MT5, native recovery, realistic costs/fills, load and holdout/demo validation remain necessary.

