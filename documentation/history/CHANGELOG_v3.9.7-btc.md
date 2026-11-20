# Changelog — v3.9.7-btc

## Corrected

- Public-data providers now require a non-empty unique name, callable poller, and finite positive polling interval.
- Explicit `providers=[]` is respected instead of unexpectedly enabling all default internet providers.
- Provider results require a finite positive reference price; negative prices, non-positive quotes, and crossed bid/ask markets remain offline.
- Order-book imbalance ignores non-finite, zero, negative, and malformed levels and validates the requested depth.
- Naive cached provider timestamps are rejected so stale cache state cannot break status snapshots.
- Public-data timeout must be finite and positive.
- Bitcoin context maximum age must be finite and positive; negative OI/liquidations and invalid CME-gap geometry are discarded.
- Options context maximum age must be finite and positive; invalid IV, IV rank, put/call ratio, front-expiry concentration, and max-pain values are discarded.
- News blackout windows must be finite and non-negative, and event timestamps must be timezone-aware.
- Paper-trade quote validation, stored-geometry checks, open-only updates/closes, post-close event prevention, ledger finite-value contracts, and health timestamp controls were explicitly re-verified in both source and regression coverage.

## Validation

- 205 automated tests passed; one optional Flask route execution test was dependency-skipped.
- Randomized detector stress test: 11,144 outputs, 272 actionable events, zero actionable invariant failures.
- Python compilation, five frontend JavaScript syntax checks, strict JSON, integrity verification, and prohibited execution-call scans passed.

## Scope

Public and manually supplied context remains optional confirmation data. It is never used as the broker execution price and does not establish profitability.
