# v3.9.35-btc

## v3.9.35 — Paper-check boundaries and console-owner shutdown audit

Paper-check APIs reject SQLite ID aliases such as True, 1.0 and "1", requiring native positive integer targets in SQLite range. Typed metadata and aware UTC evaluation boundaries reject malformed inputs before queries/writes. Monitoring persistence derives the MFE/MAE lower bound implied by the supplied price, preserves prior/caller extrema and rolls back non-finite derived returns.

Paper expiry requires a representable positive duration and is revalidated before each public check. Valid exact-boundary and zero-return expiry remain supported; no historical records are automatically repaired.

The console signal callback only requests stop. Owner cleanup runs after transaction/startup/loop frames unwind, attempts resources independently and reports degraded status without masking original exceptions. Startup stop requests, new candidate iteration and the final admission callback respect the stop flag. This is cooperative, not hard cancellation or atomic stop/admission. The separate Flask daemon/web-server lifecycle is unchanged.

**Checks:** 1,069 tests passed, no skips; 53 new methods. Two-connection ledger updates, transaction commit/rollback and real Linux SIGINT/SIGTERM in isolated class/SQLite harnesses tested. Fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.35_LEDGER_SHUTDOWN_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop writers/back up state; review custom IDs/metadata/expiry and historical extrema from trusted evidence. Console and web shutdown need separate Windows/MT5 demo validation. Native calls may delay cooperative stopping, and an already active operation may finish. Broker fills/costs, full web/GUI lifecycle, load and holdout/demo remain unverified. No new strategy, automatic execution, schema migration or regenerated DOCX.

