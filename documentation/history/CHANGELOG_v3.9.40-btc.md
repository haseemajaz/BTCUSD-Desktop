# v3.9.40-btc

## v3.9.40 — Backup, clear and export-snapshot audit

Clear now reserves SQLite's writer before capturing a complete verified backup and keeps the reservation through deletion/commit. Backups contain a standalone SQLite image (all scanner.db schema/data and AUTOINCREMENT state), all signals without the normal 10,000-row cap, retained ticks and readable JSON projections. Source deletion is not started if backup publication, integrity/hash verification or synchronization fails. ID high-water marks are preserved instead of reset, preventing stale old IDs from aliasing new post-clear rows.

Normal exports read setups/signals/counts in one SQLite snapshot and calculate analytics from those captured rows, not a later query. Normal signal truncation remains explicit. A completion manifest links file hashes/counts and snapshot identities; the checked reader returns the exact JSON bytes it verified. Cooperating normal publishers use a process lock. Files still switch independently: mixed/partial publications are rejected by manifest-aware readers, not made atomically available to legacy readers.

**Checks:** 1,253 tests passed, no skips; 30 new methods. Controlled writer/clear interleaving, independent raw SQLite writer blocking, three concurrent subprocess publishers, full-image schema/BLOB/sequence checks, rollback and injected publication/sync failures tested. Source and fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.40_BACKUP_SNAPSHOT_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop writers and back up runtime state. The clear API remains explicitly confirmed and destructive; it now retains increasing IDs and may fail safely if raw data cannot be serialized or backup verification fails. An error after commit may have ambiguous acknowledgement—inspect state/backups before retrying. Windows directory durability, actual restore after crash/power loss, production backup size/latency and native MT5 remain unverified. scanner.db backup is not a full-platform/configuration/audit-ledger disaster-recovery backup. No automatic history repair/restore, schema migration, new strategy, execution or regenerated DOCX.

