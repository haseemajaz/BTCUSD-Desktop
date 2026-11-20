## v3.9.55 — Snapshot publication and scanner construction ownership audit

Snapshot writers now preflight exact serialized CSV through reader structure, represented quality and volume checks before touching publication paths. Empty/reserved time headers and inferred nonzero-to-zero loss cannot replace a usable snapshot pair. Publication/read metadata consistency uses the same helper. Existing two-file crash windows still require verified readers; this is not an atomic-pair redesign.

Partial scanner construction now attempts cleanup of successfully acquired public/feed/ledger resources, preserves primary errors and attempts restoration of signal handlers installed before a later registration failure. Successful ownership and owner-side runtime shutdown remain unchanged. Other SQLite ResourceWarnings remain open.

**Checks:** 1,743 tests passed, zero skips in source and fresh extraction; 35 new methods. Seed3955: 200 valid snapshot comparisons and 100 rejected publications with previous pairs preserved; zero mismatches. Compilation, five frontend syntax bundles, 384-file manifest, ZIP and external SHA-256 verified. See `V3.9.55_SNAPSHOT_SCANNER_AUDIT.md`.

**Upgrade/limits:** stop processes and back up runtime state. No strategy/default risk changes, schema migration, missing-bar repair, automatic broker execution or regenerated DOCX. Native Windows/MT5 and the previous missing-interval/reconnect scenario remain unverified; broker-demo acceptance precedes enhancements.

