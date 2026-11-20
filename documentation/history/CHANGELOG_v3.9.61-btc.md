## v3.9.61 — SQLite cleanup and fixture ownership audit

Legacy SQLite initialization/operation errors now remain primary when secondary rollback/close cleanup raises an interruption or diagnostic note handling fails. Cleanup is still attempted; failures on otherwise successful operations still propagate. This mirrors the existing ledger cleanup precedence rather than reporting false success.

The previously observed SQLite ResourceWarnings were traced to test-created connections: sqlite3.Connection context managers manage transactions but do not close connections. Ten fixture/subprocess contexts now use explicit closure while retaining transaction exit semantics. These fixture fixes are not presented as runtime connection-leak fixes.

**Checks:** 1,927 tests passed, zero skips and zero ResourceWarnings in full source/fresh validation with warnings enabled and final garbage collection; 16 new methods. Allocation-traced implicated modules: 167 tests passed with zero ResourceWarnings after correction. Stress: 100 legacy database cycles, 1,126 tracked connections each closed exactly once, ten exports including five backups; zero resource warnings. Compilation, five frontend bundles, 408-file manifest, ZIP and SHA-256 verified. See `V3.9.61_SQLITE_CLEANUP_AUDIT.md`.

**Limits:** warning-free checked tests are not universal leak certification. Native Windows/MT5 missing-interval recovery still requires broker-demo validation before enhancements. No schema migration, default strategy/risk change, broker execution or regenerated DOCX. Stop processes and back up state/configuration before upgrade.

