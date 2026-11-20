# BTCUSD Desktop v3.9.97 — retained charts and connection diagnostics

## Fixes
- A new display-cache candidate must have a matching chart symbol, valid prices/timestamps/timeframes/candle geometry and a still-ready final publication check before replacing the last-good chart. Rejected candidates retain the previous in-memory and on-disk display. A structurally invalid candidate reports a cache warning instead of silently poisoning the next restart.
- Connection observation now distinguishes CONNECTED, DISCONNECTED and UNKNOWN. Startup or an unavailable transport observation says connection unverified, not a confirmed disconnect. Analysis freshness, app availability and saved-history readability remain separate.

## New troubleshooting and visual improvements
- Collapsed-by-default Connection details panel: inspect version, snapshot/quote UTC, receipt ages, app/transport/analysis/history labels, paper-worker state and native execution badge without leaving the workspace.
- Copy status report uses an explicit field allowlist, excluding account identifiers, credentials, raw errors/logs, broker context and filesystem paths. Cache/history faults appear only as generic flags. Review the report before sharing; it still describes app activity and timestamps.
- If clipboard access is denied or unavailable, the report is selected for manual Ctrl+C/Command+C copying. No false success message is shown. Selecting/focusing the report freezes its text so polling does not interrupt copying; blur resumes updates.
- Accessible labelled read-only report, expanded/collapsed semantics, visible focus and 44px controls. The report wraps and auto-fits normal content at desktop/tablet/mobile widths; unusually long content has a bounded scrollable area. Existing chart/history content stays visible and the panel starts closed.

## Boundaries
This is read-only diagnostics, not a reconnect control, execution authorization, broker stop confirmation or authenticated record. It adds no polling endpoint, journal migration, trading strategy change or automatic broker arming. Paper still starts automatically; native execution remains guarded/manual DEMO-only. REAL/CONTEST execution stays blocked. No terminal or broker orders were placed.

The final display-cache check is bounded, not an atomic guarantee against every later state change or manual/external race. Structurally valid data is not proof of correct market prices or authenticated provenance. Unknown connectivity is not proof MT5 disconnected. Native Status/Stop and MT5 remain authoritative for execution.

## Acceptance
See V3.9.97_DESKTOP_AUDIT.md and LOCAL_DEMO_ACCEPTANCE.md. Native Windows Python 3.11/3.12, WebView2 clipboard/download behavior and actual MT5 DEMO execution remain unverified. Offline tests cannot certify an error-free, profitable or live-ready system. Preserve all stopped consistent history, execution journals and daily-risk anchors during upgrades.
