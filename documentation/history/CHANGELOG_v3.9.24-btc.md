# v3.9.24-btc — Quote, native-feed and decision-state integrity

- Reject midpoint/spread metadata inconsistent with valid bid/ask; tolerate only FP residue.
- Derive standalone risk and web spread from executable quote width; safely derive missing web midpoint.
- Normalize broker price precision before computing midpoint/spread without overflowing bid + ask.
- Reject malformed native numeric fields, unrepresentable epochs and missing/invalid quote precision.
- Use shared validated quote decoding for symbol resolution.
- Reject malformed native history numbers/timeframes and return unavailable for bad epochs.
- Validate sizing specifications from one metadata snapshot; retain loss-value fallback.
- Require actual boolean approvals and finite real ledger signal/plan values.
- Enforce FVG formation/observation/generation chronology and refuse backwards cycles.
- Skip future/nonboolean-inversion observations without using them as absence evidence.
- Deduplicate identical observations; reject conflicting same-cycle zone rows before publication.
- Add 40 tests; 563 pass with no skips on Linux.

No strategy enhancements or automatic execution. Back up state and stop writers before upgrade. See audit report for legacy-state, precision, single-producer and native validation limits.
