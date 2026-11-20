## v3.9.63 — Process-lock ownership audit

Process locks now preserve the first acquisition/body/unlock failure through secondary unlock, handle-close or diagnostic-note faults. Closure is attempted even after release failure. If the body succeeds, an unlock/close failure still propagates. Failed acquisition never enters the body or calls explicit unlock; the owned handle is closed best effort.

Stable companion lock paths, append/binary mode, POSIX whole-file flock and Windows first-byte initialization/byte-range locking remain. Windows logic is fault-tested with a mocked backend, not certified on native Windows.

**Checks:** 1,973 tests passed, zero skips/ResourceWarnings in source and fresh extraction; 26 new methods. Real Linux spawn stress: four processes, 100 serialized updates/unique IDs, 20 body-error recoveries and a verified 100-entry audit chain; stable lock inode and final reacquisition. Compilation, five frontend bundles, 416-file manifest, ZIP and SHA-256 verified. See `V3.9.63_PROCESS_LOCK_AUDIT.md`.

**Limits:** cleanup can genuinely fail; a lock-exit error does not undo committed body work. No universal lock-lifetime, native Windows, process-kill/power-loss or noncooperating-writer guarantee. MT5 missing-interval recovery remains a broker-demo gate. No default strategy/risk change, schema migration, broker execution or regenerated DOCX. Stop processes and back up state before upgrading.

