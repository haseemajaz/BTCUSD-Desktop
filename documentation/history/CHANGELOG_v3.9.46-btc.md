# v3.9.46-btc

Forward reports now reject mixed decision rule-version labels and admission/decision version mismatches instead of pooling different validation cohorts. A single label is reported explicitly; it is not proof that configuration stayed unchanged.

Supplied CSV trade/signal IDs must match an explicit allowed audited admission. Recognized optional fills/slippage and opened/closed timestamps are validated instead of ignored: positive finite fill pairs, finite signed slippage and aware chronology bounded by decision/admission/report time. Nonzero numeric text that would underflow to float zero is rejected. Minimal legacy event_hash,pnl_r files and legitimate zero-R outcomes remain supported.

Reports now identify whether the optional outcome file was present and count which metadata/admission evidence was supplied. Those fields remain user-supplied evidence, not authenticated broker fills or recalculated net cash. The example no longer presents zero-price placeholders as actual fills.

**Checks:** 1,459 tests passed, no skips; 32 new methods. Real hash-verified temporary audit chains and synthetic CSVs, including legacy, signed slippage, offsets and source-preservation controls. Source and fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures; shared sizing: 2,000 cases, zero invariant failures. See `V3.9.46_DEMO_OUTCOMES_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop processes and back up runtime state. Mixed-version reports now require a reviewed fixed-version validation window; preserve original chains rather than editing/chopping them to pass. Blank optional metadata remains unknown, not verified. Supplied IDs without an explicit audited admission are rejected. No schema migration, history repair, strategy threshold change, broker execution or regenerated DOCX. Native Windows/MT5, the broker-gap case, actual net costs/fills and holdout/demo remain gates.

