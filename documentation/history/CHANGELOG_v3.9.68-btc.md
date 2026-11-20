# v3.9.68-btc

- Only selected context contributors affect merged timestamps and source labels.
- Unused newer/empty records no longer refresh older evidence or receive attribution.
- All-empty records return unavailable; genuine zero and None-only fallback retain their existing numeric semantics.
- Validate BitcoinContext-or-None inputs before early returns and deduplicate identical contributing source labels.
- Actual mixed-record timestamps remain latest contributing availability, not uniform field freshness; no per-field age engine is added.
- 24 new methods; 2,109 tests pass with zero skips/ResourceWarnings. See V3.9.68_CONTEXT_MERGE_AUDIT.md for evidence and limits.
