# v3.9.41-btc

Historical signal reads now validate the selected bounded batch before publishing it: finite coherent geometry/R:R, side/direction, metadata and aware nonfuture firing chronology. Invalid selected evidence returns a structured unavailable response; records are not repaired or silently dropped. Query limits use canonical decimal 1–1000, and duplicate limit/timeframe parameters are rejected instead of clamped or ambiguously accepted. The endpoint explicitly labels records historical, not live-entry approval.

Database read failures return JSON/HTTP 503 rather than success-looking 200 or HTML errors. Stats are captured in one cross-table SQL statement and include unknown outcomes; these remain raw row/status counts, not validated performance. Valid but blocked analytics retain their validation message and HTTP 200 with ready=false.

The dashboard now requires HTTP success and explicit ready=true, hides unavailable metrics, clears failed replay caches, suppresses superseded responses and checks clear acknowledgement. Backend messages and stored names in the audited HTML sinks are escaped. Its panel is labelled Stored Setup Analytics: refreshing it is not running a new chronological backtest. Win-rate labels describe buckets, not an inferred EDGE. The separate /backtest launcher is unchanged.

**Checks:** 1,293 tests passed, no skips; 40 new methods. Controlled SQLite/Flask and executed Node functions with DOM/fetch doubles; independent-writer counter race reproduced on the baseline. Source and fresh extraction reran the suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.41_HTTP_READINESS_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop running processes and back up runtime state before replacing code. Existing corrupt history can now block reads; review evidence, do not clear history merely to recover readiness. Only selected signal rows are validated; this is not entire-history, authenticated-fill or profitability certification. No schema migration, new strategy, execution, automatic repair or regenerated DOCX. Native Windows/MT5, real-browser/socket/load, costs/fills and holdout/demo validation remain necessary. Historical read authentication policy is unchanged.

