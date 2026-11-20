# v3.9.81-btc

## v3.9.81 — Recorded regime integration and metadata

Joins saved regime observations with supplemental recommendations instead of replacing them. Preserves recorded labels/ADX, empty-map and legacy compatibility, supported aliases and genuine zeros. Conflicting facts fail closed. Both report sections now say recorded context rather than current market advice, preserve complete decimal-containing descriptions, and reject malformed known regime text/raw strategy lists.

**Checks:** 2,396 tests (34 new methods), 249 actual-page browser scenarios; no final failures/errors/skips/captured warnings. 125 prior test/support files are unchanged; one fixture refreshes synthetic timestamps, preserving all test-method ASTs/assertions. Trading, regime detection, database, simulation and sizing calculations are unchanged. See `V3.9.81_RECORDED_REGIME_AUDIT.md`.

Native Windows/MT5/BTCUSDm demo acceptance remains required before enhancements. Stop processes, back up and extract the full ZIP separately. No automatic runtime-data migration or global bug-free/live-trading certification.

