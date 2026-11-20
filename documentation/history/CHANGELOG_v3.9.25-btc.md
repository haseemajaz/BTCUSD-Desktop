# v3.9.25-btc — Paper-ledger integrity and risk recovery

- Isolate invalid paper records as ERROR while continuing healthy monitoring; storage errors propagate.
- Reject missing excursions and malformed/reversed latest check chronology.
- Ignore stale observations instead of quarantining an otherwise valid later-opened trade.
- Reject boolean/string monitoring and closing numbers.
- Share persisted geometry/chronology/outcome/exit-R/excursion validation across checker, ledger and portfolio.
- Validate expiry evidence even though legacy summary metrics remain WIN/LOSS-only.
- Reject future completed summary timestamps; aggregate the exact validated trade-row snapshot.
- Refuse disappearance, rollback or same-day replacement of an in-process known daily anchor.
- Preserve known anchor through invalid reads; advance only after successful persistence.
- Validate exact daily keys and optional update chronology; retain valid legacy files without update metadata.
- Keep rejected plans strict-JSON-safe with labelled nonfinite placeholders.
- Reject zero-underflow risk percentage and boolean/nonreal ATR controls.
- Add 40 tests; 603 pass with no skips on Linux.

No strategy enhancements or automatic execution. Stop writers and back up state before upgrade. Existing incomplete/corrupt paper evidence requires reconciliation, not fabrication or automatic reset. See audit report for native, account/cash and persistence limits.
