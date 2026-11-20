# v3.9.73-btc

- Propagate publication/readiness gates through dashboard, radar and Chart Studio; enforce local expiry and fail-closed missing-resource behavior.
- Pause invalid/stale/replay price alerts; preserve valid saved alerts and filter malformed entries in memory.
- Reject wrong-timeframe fallback and late request completion; recompute indicators after interior candle revisions.
- Preserve RSI zero and valid zero spread; do not fabricate neutral/missing values.
- Validate nested export renderer inputs; return structured 422 schema / 503 I/O errors, retaining 409 availability refusal.
- Reject malformed/non-ASCII API tokens without HTTP 500; validate configuration before starting workers.
- Clear stale/expired selected signals and misleading status; explain history-only rejection.
- Remove inherited orphan automatic sizing hook referencing absent controls and obsolete parameters. Broker-spec advisory sizing API and risk calculation unchanged.

No strategy/risk changes, broker orders, automatic state repair or regenerated DOCX. Native broker-demo acceptance remains mandatory before enhancements. Full scope, tests and limits: V3.9.73_CONSUMER_READINESS_AUDIT.md.
