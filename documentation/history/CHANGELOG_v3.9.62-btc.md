## v3.9.62 — Atomic publication ownership audit

JSON/text publication now tracks ownership of the mkstemp descriptor before fdopen succeeds and of the file handle afterward. Ordinary failures and Python interruptions trigger best-effort closure/unlink; secondary cleanup or note errors do not replace the primary failure. Flush/fsync/close must succeed before replace. Close failure still reports failure, not success.

Legacy SQLite export publication now delegates to this shared strict writer, retaining its cwd-relative path interpretation and manifest-last generation verification. Successful formatting/newline behavior is preserved. Strict JSON validation remains before filesystem changes.

**Checks:** 1,947 tests passed, zero skips/ResourceWarnings in source and fresh extraction; 20 new methods. Seed3962: 100 JSON and 100 text byte comparisons match v3.9.61; 200 concurrent JSON and 200 text publications, 616 reader observations, zero partial/invalid reads; ten verified exports/five backups. Compilation, five frontend bundles, 412-file manifest, ZIP and SHA-256 verified. See `V3.9.62_ATOMIC_PUBLICATION_AUDIT.md`.

**Limits:** cleanup can itself fail; post-replace interruption does not imply rollback. No power-loss/process-kill, multi-file transaction or universal filesystem guarantee. Native Windows/MT5 missing-interval recovery remains a broker-demo gate. No strategy/default risk change, schema migration, broker execution or regenerated DOCX. Stop processes and back up state before upgrading.

