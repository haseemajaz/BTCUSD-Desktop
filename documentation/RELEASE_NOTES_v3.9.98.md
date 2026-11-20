# BTCUSD Desktop v3.9.98 — stable history review

## Fixes
- Saved paper records must have a supported timeframe and a positive, exactly representable browser integer ID (up to 2^53−1). Invalid metadata on an off-page or filtered-out record now makes history unavailable instead of contributing to verified global counters. No records are repaired, reclassified or deleted.
- The paper worker rejects invalid metadata on an existing open record before outcome updates; the quote/outcome transaction rolls back. This concerns local simulation only, not native broker execution.
- History verification age now starts when the request starts, including network/database wait, rather than restarting at response completion. The existing 15-second verification limit is unchanged.
- Unchanged history polls preserve the actual focused View button. If rows change, focus is restored to the same trade when present; if removed, focus goes to the history region, never silently to another trade.

## New review control
Pause auto-refresh freezes automatic history reads for easier inspection. Resume re-enables them. Manual Refresh history and explicit outcome filters still work while paused. Automatic reads already in flight when pause/resume changes are discarded before replacing the review page; stale errors from those reads are also discarded. An in-flight request can remain busy until its normal timeout; pausing does not abort the backend read.

The pause control affects only this window's saved-history refresh. It does NOT pause the paper worker, charts, MT5 execution or any broker position. It is not persisted across reloads/restarts. The visible notice states that scope; paused receipts age normally to unverified, disabling JSON export until a new valid explicit read. The connection report separately shows history auto-refresh state. Responsive controls wrap with a visible review notice, accessible pressed state and keyboard focus.

## Boundaries and acceptance
No trading strategy/ranking, native order sending, automatic arming, risk limits, journal schema, reconciliation or REAL-account enablement change. Native execution remains guarded/manual DEMO-only; paper starts automatically. Preserve stopped consistent history, native execution journals and daily-risk anchors during upgrades.

See V3.9.98_DESKTOP_AUDIT.md for evidence. Native Windows Python 3.11/3.12, WebView2 clipboard/download behavior and actual MT5 DEMO execution remain unverified. No terminal orders were placed. Offline tests do not establish absence of all bugs, profitability or live readiness.
