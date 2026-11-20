## v3.9.57 — Routing identity and batch integrity audit

Regime, pattern-family and grade identities must now be text; pattern names must be nonblank text. Arbitrary string-coercion wrappers cannot select routing policy or pass the volatile Grade A gate. Batch routing rejects malformed individual patterns with safe diagnostic labels while preserving valid peers, rather than crashing on absent/invalid names. Malformed container/bucket/label shapes reject with ValueError.

Existing family sets, range breakout exclusions, Grade A volatility rules, case normalization and missing-grade C fallback remain. Mapping proxies, tuples and generators retain supported behavior; iteration/operational failures are not silently skipped.

**Checks:** 1,811 tests passed, zero skips in source and fresh extraction; 32 new methods. Seed3957: 1,500 valid policy comparisons, 300 batch comparisons and 200 malformed-row rejection cases with valid peers retained; zero mismatches. Compilation, five frontend syntax bundles, 392-file manifest, ZIP and external SHA-256 verified. See `V3.9.57_ROUTER_BOUNDARY_AUDIT.md`.

**Upgrade/limits:** stop processes and back up runtime state. Integrations must provide actual text identities and iterable buckets. No strategy thresholds/default risk changes, schema migration, automatic execution or regenerated DOCX. Other SQLite warnings and prior native Windows/MT5 missing-interval recovery remain open; broker-demo acceptance precedes enhancements.

