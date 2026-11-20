# BTCUSD Desktop v3.9.102 — clearer Chart Studio

## Visual redesign and reproduced repairs
- Chart-first card: drawing tools and OHLC/context status occupy their own rows above the price canvas, instead of covering plotted candles. Larger quote/title hierarchy and grouped timeframe/display controls; consistent surfaces and spacing.
- Feed status, quote qualification and chart-workspace context remain visible at phone widths. Prior mobile rules hid the connection text and change qualification, leaving only a colored dot.
- All canvas labels grow from 9–10px to 14px. A measured gutter fits full six-digit price ticks. Overlay names are shortened with an ellipsis when necessary; full radar names remain in the analysis panel. Price domains and indicator calculations are unchanged.
- Crosshair tooltip stays inside all four plot edges. The prior tooltip extended below the canvas at its lower edge.
- RSI/MACD colors are explicitly defined, rather than assigning missing color-map entries. Light mode now uses darker chart colors and theme-matched navigation. Existing saved theme choice is retained.
- Local alert price/condition and replay position have accessible labels. Timeframe, drawing, zone, sidebar and replay selections expose pressed state without changing behavior. Radar scores remain unbroken beside long strategy names.
- Browser storage warnings occupy a durable normal-flow region instead of a fixed overlay that can sit underneath the navigation. Empty, diagnostic/cached, replay, radar, objects and denied-storage states retain their qualifications.

## Display-only feature improvements
- Descriptive drawing-tool names replace single-letter controls. Export PNG and Theme actions use plain language.
- Expandable Chart controls & data limits guide covers zoom/pan/reset, replay, local persistence, alert limitations and the scope of PNG export. Reading it makes no API request and cannot authorize a trade.
- Research-only guidance remains visible: this chart screen does not send broker orders or stop trading running elsewhere. Existing alert, restore and drawing behavior is retained.

## Validation and limits
2,942 Python tests and 1,062 browser scenarios passed on a clean extraction (117 new Chart Studio checks, 945 prior). Eleven final helper captures individually inspected across desktop, tablet, mobile, light/dark and relevant states. Both manifests, inventory, ZIP CRC, Python 3.11 syntax compatibility, JS syntax and exact permitted presentation-script differences checked.

No changes to publication/freshness gates, alert eligibility, feed validation, replay selection, indicator formulas, execution, sizing, risk limits, storage/recovery or server routes. Host/app/server and other page edits are release-version literals only. Prior tests stay identical except the current workspace-version expectation in browser_v3_9_100.cjs.

Windows/WebView2, OS scaling, touch drawing/zoom, native scrolling/keyboard, and actual MT5 DEMO acceptance require local testing under LOCAL_DEMO_ACCEPTANCE.md. Canvas content is not a keyboard-accessible data table. RSI and MACD retain their existing shared panel; the guide advises reviewing unlike-unit indicators separately. No background notification, profitability, error-free or live-ready certification. No broker orders placed.

Stop the application and back up before upgrading. Preserve consistent history, execution journals and corresponding daily-risk anchors using START_HERE.md and PAPER_AND_RECOVERY.md. No schema migration or automated cleanup.
