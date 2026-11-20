# v3.9.52-btc

## v3.9.52 — Context/news wire-integrity audit

Optional context and news CSVs now share strict Excel-dialect framing with typed ValueError failures. Unterminated quotes or text after closing quotes cannot silently become fields or swallow later calendar rows. Valid quoted commas, escaped quotes, multiline annotations, BOM and named extra columns remain supported.

Optional metric parsing retains real/Decimal scalars and numeric text but treats nonzero-to-zero underflow, booleans and arbitrary float-coercion wrappers as unavailable evidence, not zero. No older CSV metric is backfilled. Shared strict JSON decoding now rejects nonzero numeric tokens that underflow to zero while preserving actual zero/signed-zero tokens and supported subnormals. Positive news windows that collapse to zero duration are rejected; explicit zero windows still block only at the exact event.

**Checks:** 1,643 tests passed with zero skips in source and fresh extraction; 32 new methods. Seed3952 checks: 1,000 valid JSON fixtures, 100 underflow rejections, and 200 paired cases each for context selection, optional numbers and news decisions; zero mismatches. Compilation, five frontend syntax bundles, 372-file manifest, ZIP and SHA-256 checks passed. See `V3.9.52_CONTEXT_WIRE_INTEGRITY_AUDIT.md`.

**Upgrade:** stop processes and back up runtime state. Correct malformed CSV framing and investigate unrepresentable evidence instead of replacing it with invented zero. Missing/stale optional feeds retain existing behavior; invalid structure is rejected. No thresholds/default windows, schema migration, automatic data repair, broker execution or regenerated DOCX. Native Windows/MT5 and the prior missing-interval/reconnect case remain unverified.

