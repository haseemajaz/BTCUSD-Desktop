# BTCUSD Desktop v3.9.99 — chart-first visual refresh

## Main workspace design
- Chart-first reading order: saved-record counters now sit beside the history section instead of above the market chart. Both trading modes and their safety boundaries remain visible before the chart. Desktop health observations use a compact horizontal arrangement; smaller screens retain independently labelled states.
- Refined slate surfaces, blue navigation/selection accents, consistent spacing, larger tabular quote typography, clear record-state separators and responsive trade detail.
- History gets its own full-width filter/action toolbar. Narrow layouts use predictable control rows and labelled saved-record cards, not horizontal page scrolling. Long setup text wraps. Disabled buttons use readable explicit disabled styling, not whole-control opacity.
- A neutral chevron and selected-row treatment identify the inspected record, not a winning outcome. Outcome colors and text remain separate.

## Display-only review feature
Widen chart gives the market chart the full content width and places the saved detail below it. Restore layout or Escape returns to the normal arrangement; Escape returns keyboard focus to the layout button. At narrow widths the review chart becomes taller instead. The control does not request data, select another record, change timeframe, pause history, arm trading or modify any worker/broker state. It resets on reload and is not stored.

## Chart label fixes
- A matched baseline probe reproduced overlapping start/end timestamps at 320 CSS pixels. Timestamps now use separate rows when they cannot fit side by side.
- Entry/exit marker letters stay inside the plot rather than intruding into the price-axis gutter.
- Long record IDs are omitted from the in-plot level label only when it cannot fit. The complete ID remains in saved detail, history and the chart note.
- Price-axis ticks at 10,000 and above use compact K/M-style notation for readability. Exact quote and saved paper levels remain unchanged in their numeric displays. No candle, trade or price data is altered.

## Scope and acceptance
This release redesigns the main workspace, not the legacy advanced-analysis/research routes or native setup popup. No trading strategy, backend behavior, authorization, risk limits, journal schema or broker-execution change. Only existing host/server version strings change. Execution remains guarded/manual DEMO-only; paper simulation remains automatic.

See V3.9.99_DESKTOP_AUDIT.md and LOCAL_DEMO_ACCEPTANCE.md. Windows/WebView2 rendering, clipboard/download behavior and actual MT5 DEMO execution still require local acceptance. No broker orders were placed. Offline tests do not certify an error-free, profitable or live-ready system. Stop and back up before upgrading; preserve consistent history, native execution journals and matching daily-risk anchors.
