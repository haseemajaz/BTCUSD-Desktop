# v3.9.45-btc

Ledger write helpers now reserve/commit their own standalone transaction or use a unique savepoint inside a caller-owned transaction. They no longer commit or roll back the caller's whole batch prematurely. Paper admission also rolls back on fatal interruptions, preserving the original failure and reporting rollback trouble as exception notes.

Admission requires exact agreement between current pattern, approved plan and stored signal prices. One captured UTC opening time controls the session label and opening timestamp; it cannot precede signal data time or the recorded signal creation time. Invalid/naive recorded creation chronology blocks admission. Existing signal IDs/first-observation deduplication, current-plan approval, risk thresholds and portfolio limits remain unchanged.

**Checks:** 1,427 tests passed, no skips; 32 new methods. Temporary SQLite, trigger failures, independent-reader visibility, nested rollback/commit and injected before-commit/savepoint/rollback faults. Source and fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures; shared sizing: 2,000 cases, zero invariant failures. See `V3.9.45_ADMISSION_TRANSACTIONS_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop processes and back up runtime state. External batch callers now explicitly own final commit/rollback; mismatched stored geometry or recording chronology requires review, not rewriting history to make admission pass. Savepoints cannot guarantee recovery from SQLite full-transaction aborts, failed rollback or errors after a durable commit. Price/time linkage is not authenticated fills, complete signal-context validation or a replacement for freshness/closed-candle/portfolio gates. No schema migration, automatic repair, strategy enhancement, broker execution or regenerated DOCX. Windows/MT5, the broker-gap case, real costs/fills and holdout/demo remain required.

