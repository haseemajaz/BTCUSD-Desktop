# BTCUSD Desktop v3.9.96 — history review and integrity

## Fixes
- History reads now logically validate every paper record contributing to the global counters and aggregate R, not only visible/selected rows. A malformed off-page or filtered-out record makes the read unavailable; no record is silently repaired, deleted or reclassified.
- The health strip no longer says “Read verified” after a history receipt has expired (15 seconds). Retained detail and health now agree. This describes saved-record readability, never current market freshness or broker execution.

## New review features
- Outcome filter: All outcomes, Open, Wins, Losses and Inconclusive. Filtering and paging happen in the same SQLite read transaction as the global counters. Counters stay global; pagination shows the matching count. Changing filter resets to page one and clears the old selection only after success. A failed/malformed response retains the old rows and filter, explicitly unverified.
- “Save page · JSON” downloads the currently displayed, successfully read page (up to 20 rows). It includes UTC export time, filter, cursor, global counts and a simulation-model warning. It is disabled for empty, busy, failed or expired history. Broker identity/context and raw event objects are excluded using a field allowlist; the file still contains trade details and should be shared thoughtfully.
- This export is NOT the full history, a SQLite backup, a broker statement, a signed record, an import/restore file or profitability evidence. The native WebView2 download path still needs local acceptance; Chromium behavior alone cannot prove that host integration.
- Responsive labelled history toolbar; filter, refresh and save controls wrap on narrow screens. Existing labelled cards, selection state, retained charts and native-window flow remain.

## Unchanged boundaries
No trading strategy, signal ranking, broker execution, automatic arming, real-account enablement, journal schema or reconciliation changes. Paper runs automatically; native DEMO execution remains explicitly started through its existing guarded menu. REAL/CONTEST execution stays blocked. No terminal/broker orders were placed.

## Validation and limitations
Release validation results are recorded in V3.9.96_DESKTOP_AUDIT.md and the evidence bundle. Full-history validation is linear in record count; the local 10,000-row synthetic probe took under 7 seconds, not a production speed guarantee. Very large/slow journals may make polling time out and correctly show retained/unverified records. No automatic compaction or deletion is added.
Native Windows Python 3.11/3.12, WebView2 rendering/downloads and actual MT5 DEMO execution remain unverified. Offline tests cannot certify an error-free or profitable system. Preserve safety state and complete LOCAL_DEMO_ACCEPTANCE.md before relying on native execution.
