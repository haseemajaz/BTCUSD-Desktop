# v3.9.31-btc — Snapshot, audit and integrity boundaries

- Hash and parse the same captured snapshot CSV bytes; compute writer digest from owned serialization.
- Lock cooperating snapshot readers/writers across CSV/manifest pair operations.
- Validate strict schema/metadata/counts/endpoints and verified manifest/data quality agreement.
- Reject boolean/non-real OHLC quality and nonfinite/negative optional snapshot volume.
- Require an actual verify boolean; explicit False retains data-quality validation.
- Own strict audit payload serialization before hashing, including nested numeric key canonicalization.
- Reject oversized numbers/key collisions and invalid rule versions before appending.
- Preserve valid unterminated tails with an append separator; validate chained envelope metadata/aware timestamps.
- Check an existing writer's known head during verify/load as well as append; retain valid legacy prefixes.
- Reject empty release manifests and return structured read/decode failure diagnostics.
- Use read-only SQLite quick_check connections and explicitly close them.
- 42 new methods; 879 tests passed, no skips on Linux.

No new detector, automatic execution or regenerated DOCX. Stop writers/back up state. Snapshot pair publication is not crash-atomic; audit hashes are not durable authenticated provenance. Do not remove stable lock files or rehash historic logs simply to make them pass. Native deployment and holdout/demo/broker validation remain gates.
