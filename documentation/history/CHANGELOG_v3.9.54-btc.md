## v3.9.54 — Historical CSV and ledger initialization audit

Historical OHLC CSV ingestion now uses shared strict quote framing and binds decoded numeric zeros to the original CSV tokens. Nonzero values lost into zero reject, including numeric-inferred custom spread columns and volume. Text annotations, true zero and supported subnormals retain their supported behavior. Verified snapshot reads inherit these checks even with hash verification disabled.

TradeLedger now attempts deterministic close if initialization fails, while preserving the primary error if cleanup also fails. Successful connections remain caller-owned. One identified test-owned connection leak was corrected; other SQLite ResourceWarnings remain and are not certified resolved.

**Checks:** 1,708 tests passed, zero skips in source and fresh extraction; 36 new methods. Seed3954: 300 valid CSV comparisons, 100 snapshot round-trips and 100 underflow rejections; zero mismatches. Compilation, five frontend syntax bundles, 380 manifested files, ZIP and SHA-256 verified. See `V3.9.54_CSV_LEDGER_AUDIT.md`.

**Upgrade/limits:** stop processes and back up runtime state. Investigate invalid CSV evidence rather than inventing zero. No strategy/default risk changes, schema migration, automatic broker execution, missing-bar repair or regenerated DOCX. Native Windows/MT5 and the earlier missing-interval/reconnect case remain unverified; broker-demo acceptance precedes enhancements.

