# v3.9.67-btc

- Public OI history records schema v2 and per-provider components from one evaluated snapshot.
- Approximate 24h change requires matching provider cohorts, reconciled quantities and baseline lag no greater than ten minutes.
- Conflicting same-instant evidence or invalid latest eligible records fail unavailable without older backfill; future observations are not used.
- Aggregate-only legacy rows are retained but cannot establish comparability. Expect roughly 24h new-history warm-up.
- Current OI/funding remain available. Default strategy/risk thresholds and broker execution are unchanged.
- 28 new methods; 2,085 tests pass with zero skips/ResourceWarnings. See V3.9.67_PUBLIC_HISTORY_AUDIT.md.
