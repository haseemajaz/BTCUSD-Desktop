# v3.9.20-btc — Recovery and publication maintenance

- Reserve alert deduplication keys during gating; commit only after publication.
- Make optional sound/toast failures nonfatal and remove double signal logging.
- Return IDs only for new paper rows; canonicalize aware signal timestamps to UTC while preserving existing UTC hashes; validate explicit plan identity.
- Preserve native executable entry precision and original setup anchors.
- Refresh account snapshots before sizing; reject nonfinite snapshots and active-process account switches.
- Recheck sampled-quote freshness and confirmation deadline inside SQLite admission.
- Apply common reconnect handling to repeated feed failures; measure cycles monotonically.
- Reject exponent overflow and non-object/oversized JSON with shared strict readers.
- Separate current backtest state from saved previous results; recover from thread-launch failures and correct pending-result UI handling.
- 389 automated tests pass, no skips; 40 new regression methods.

See V3.9.20_RECOVERY_PUBLICATION_AUDIT.md for exact scope and unverified deployment gates. No strategies, automatic execution, native Windows/MT5 certification, durable alert outbox, persisted account namespace migration, or new DOCX handbook were added.
