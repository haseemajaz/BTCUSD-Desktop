# v3.9.28-btc — Calendar, public-feed and JSON integrity

- Validate news windows, timestamp offsets and non-empty text metadata; normalize matching filters.
- Validate CSV required/unique headers and exact row widths; support BOM, quoted titles and valid empty calendars.
- Compare calendar durations safely at datetime boundaries; preserve optional missing-calendar behavior.
- Reject duplicate JSON keys recursively and escaped-equivalent names.
- Validate atomic writer serialization before filesystem changes, including key collisions and oversized integers.
- Admit public-provider payloads as strict JSON-owned snapshots; reject invalid explicit bid/ask values.
- Copy nested public snapshot fields rather than returning references to internal data.
- Prevent order-book/median intermediate overflow; report unavailable derived unrepresentable aggregates.
- Publish public caches through unique-temp atomic strict JSON, warning without disrupting healthy polling.
- Bound and validate full cache before adopting STALE records; do not assume UTC for naive public history.
- 47 new tests; 729 passed with no skips on Linux.

Stop writers/back up runtime state before upgrade. Optional calendars/public feeds do not establish complete news coverage or executable broker evidence. No new detector/entry model, automatic execution or regenerated DOCX. See the audit report for deployment limitations.
