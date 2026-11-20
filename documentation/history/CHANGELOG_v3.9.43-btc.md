# v3.9.43-btc

Feed leases are now released locally before a fallible shutdown, so a failed cleanup cannot let the old feed decrement a newly connected peer on retry. New connection failures roll back their acquired lease and attempt unowned native cleanup; secondary cleanup faults are attached as exception notes without masking the primary error. Derived feed classes share the same base registry/lock, and healthy peers reuse the existing IPC session instead of reinitializing it.

Cooperating public tick/history/account/spec calls are serialized with lifecycle operations. Controlled thread barriers verified that another thread cannot close the last lease during an owned native read. This is not cancellation of hung native calls or a multi-process native ownership protocol.

Generic BTCUSD still discovers known broker aliases. Explicit broker/other instrument requests stay pinned instead of silently becoming a different Bitcoin contract. Symbol resolution requires a native boolean-true selection acknowledgement and a decodable quote; a cached tick after rejected selection is insufficient. Transport connection is not current quote or trade approval.

**Checks:** 1,367 tests passed, no skips; 34 new methods. Fake native MT5 module, failure injection, both subclass release orders, four cooperating owners and thread-barrier reads. Source and fresh extraction reran the suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures; sizing: 2,000 cases, zero invariant failures. See `V3.9.43_MT5_OWNERSHIP_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop all processes/writers and back up runtime state. An explicitly configured alias now remains unavailable if that exact contract is missing; use generic BTCUSD only when alias discovery is intended. Native cleanup failure still means teardown is uncertain, even though local ownership was released. Existing authentication, strategy rules and thresholds are unchanged. No schema migration, automatic repair, broker execution or regenerated DOCX. Native Windows/MT5, the prior broker-gap case, real costs/fills and independent holdout/demo remain validation gates.

