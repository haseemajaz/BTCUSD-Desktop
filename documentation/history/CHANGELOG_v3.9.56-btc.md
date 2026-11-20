## v3.9.56 — Ledger CLI ownership and output audit

Ledger inspection now closes its connection on query/iteration/serialization failure and interruption without masking the primary error if close also fails. Successful reads close before stdout, so broken output cannot leak the ledger and failed close cannot produce an apparently successful payload.

All four command outputs use strict JSON serialization and shared reader validation before printing. Non-finite numerics, duplicate encoded keys and integers outside the shared finite range reject. Row limits must be 1-1000 before database acquisition, matching existing signal endpoint limits; default 20 and the recent-candles/matches query scope remain. Summary/open retain their existing listing semantics.

**Checks:** 1,779 tests passed, zero skips in source and fresh extraction; 36 new methods. Seed3956: 200 valid real-ledger output pairs, 100 non-finite rejections with close checks; zero mismatches. Compilation, five frontend syntax bundles, 388-file manifest, ZIP and external SHA-256 verified. See `V3.9.56_LEDGER_CLI_AUDIT.md`.

**Upgrade/limits:** stop processes and back up runtime state. CLI limits outside the supported range now fail with argparse exit 2. JSON validity is not record-domain validation or provenance. Other SQLite warnings and the prior native Windows/MT5 missing-interval case remain open. No strategy/risk changes, schema migration, new features, automatic execution or regenerated DOCX; broker-demo acceptance precedes enhancements.

