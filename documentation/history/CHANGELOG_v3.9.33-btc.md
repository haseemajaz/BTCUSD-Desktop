# v3.9.33-btc

## v3.9.33 — Optional public-feed runtime audit

Fixed restart after stop (including stop-before-first-start) with serialized lifecycle ownership. A still-alive stopping worker is not revived or duplicated; shutdown remains a bounded request, not request cancellation.

Public snapshots validate aware UTC timestamps, finite positive freshness controls, core quote payloads and diagnostic metadata. Missing successful timestamps cannot remain ONLINE. Corrupt per-source records become JSON-safe unavailable diagnostics without hiding healthy peers. Valid cached data remains visible but not fresh; legitimate provider numeric strings remain supported.

Provider names require text. Intervals/timeouts require finite positive real controls; intervals must have supported timedelta precision/range. Poll failure counters saturate consistently with the diagnostic contract.

**Checks:** 972 tests passed with no skips; 43 new methods. Full suite rerun from fresh extraction. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.33_PUBLIC_RUNTIME_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop writers and back up runtime state. Use native numeric provider controls and one lifecycle owner; restart only after an old worker exits. Public-feed status is diagnostic, not authentic market data or broker sizing/fill evidence. Windows/MT5, live endpoints, load/storage, realistic broker costs and holdout/demo remain unverified. No automatic execution, new detector or regenerated DOCX.

