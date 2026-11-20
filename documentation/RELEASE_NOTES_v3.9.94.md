# BTCUSD Desktop v3.9.94-btc

Maintenance and workspace-clarity release based on verified v3.9.93. No strategy enhancement, native execution schema change, live-account override, automatic broker arming or typed challenge was added.

## Fixed

- Established paper history can no longer silently disappear into a newly created empty database during an in-process poll. Initialization is shared safely per data path; failed initialization can retry.
- Recheck quote/publication freshness after waiting for the paper write transaction; evaluate signal expiry against the refreshed clock.
- Reject malformed records, impossible levels, non-finite/inconsistent R and damaged quote order without partial journal/cursor updates or automatic repair.
- Validate history/chart/status payloads before committing UI state, retain last good values on error, reject string flags masquerading as booleans and expire native execution-status badges.

## Visual improvements

Independent service-health indicators, compact metrics, clearer outcome badges and unknown-result language, stronger selected-record/focus states, consistent UTC labels, and labelled mobile history cards. Cached charts stay visible but reference-only. Actual workspace HTML was rendered/inspected at 1440, 900 and 390px plus recovery/error/empty states with conspicuously synthetic fixtures.

## Validation and limits

See V3.9.94_DESKTOP_AUDIT.md and the matching evidence archive for results and reproduction details. New coverage adds 15 Python tests and 48 browser scenarios. Clean-package validation targets the entire suite, not just the new tests. No native Windows/WebView2/MT5 execution or real-money orders are validated here. Paper R is sampled and not profitability evidence. No software can be promised error-free.

Use START_HERE.md before upgrading. Preserve .runtime/trading, matching demo-risk anchors and the stopped consistent paper database. From v3.9.93 no new schema change; older paper migration/rollback restrictions remain applicable.
