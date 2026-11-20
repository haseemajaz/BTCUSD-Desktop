## v3.9.64 — Audit IO and lock-owner lifetime audit

Audit history is considered absent only when opening it raises FileNotFoundError; post-open read/close errors propagate instead of masquerading as an empty history. Read, tail-inspection and append IO now close with primary-error preservation. Unexpected/incomplete append counts reject before reporting a candidate hash; partial history is not truncated or repaired.

Per-path in-process locks now use weak registry references. Live owners retain strong locks and same-path sharing; unused distinct paths no longer retain locks forever. Stable companion process lock files remain unchanged. The full-history parsing/hash algorithm is not redesigned.

**Checks:** 1,998 tests passed, zero skips/ResourceWarnings in source and fresh extraction; 25 new methods. 100 fixed-time/version byte-and-hash comparisons match v3.9.63; eight threaded writers produce a verified 160-entry chain; 1,000 unused path-lock instances are released while a live owner's lock remains. Compilation, five frontend bundles, 420-file manifest, ZIP and SHA-256 verified. See `V3.9.64_AUDIT_OWNERSHIP_REPORT.md`.

**Limits:** fault-injected read/short-write evidence is not a measured broker failure incidence. A failed flush/fsync/close may leave a complete record; errors do not imply rollback. No automatic history repair, log rotation, authenticity guarantee, native Windows/MT5 certification or profitability claim. Stop processes/back up state before upgrading; broker-demo acceptance precedes enhancements. No regenerated DOCX.

