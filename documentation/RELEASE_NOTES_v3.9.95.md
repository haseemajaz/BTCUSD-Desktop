# BTCUSD Desktop v3.9.95-btc

Maintenance/recovery and interface-clarity release from verified v3.9.94. No strategy changes, native execution schema migration, live-account override or automatic broker arming.

## Fixed

- Malformed persisted chart packets are no longer retained in memory as though successfully loaded. Cache errors surface independently, and a consistently restored valid display file can recover without a restart.
- No-data/blocked cycles no longer clear an unresolved paper-storage fault.
- Impossible record timelines and sampled outcomes not reaching their target/stop now require review; candidate updates are validated before writing and rollback remains transactional.
- Workspace connection labels expire stale receipts; outcome/return metadata is checked; legacy execution-status polling is bounded and strictly validated.
- Missing-timeframe notes/status no longer describe a different chart; markers use the nearest bar rather than always the next one.

## Visual improvements

Saved-record verification sits alongside trade detail, with an emphasized retained/unverified warning. History cards now cover tablet widths as well as narrow windows. Missing-data panels name the selected timeframe. Existing dark theme, compact health strip, metrics, keyboard focus and native risk/lot popup remain.

## Validation / upgrade

The audit/evidence bundle contains clean-release regression, integrity and synthetic responsive rendering results. New coverage adds 17 Python tests and 46 browser scenarios. Native Windows/WebView2/MT5 acceptance remains unverified, no real orders were placed, and no error-free or profitability guarantee is made.

Stop/back up before upgrading and follow START_HERE.md. Preserve native journals, daily-risk anchors and a stopped consistent paper DB. From v3.9.93/v3.9.94 there is no new schema change. Do not run v3.9.92 against its migrated paper database or delete safety records to clear a fault.
