# BTCUSD Desktop v3.9.101 — readable Research reports

## Visual improvements and reproduced fixes
- A calmer Research header, saved-report status panel, coverage callout, summary hierarchy and consistent slate surfaces, spacing and typography.
- The strategy table is contained in a named, keyboard-focusable horizontal scroll region. Previously its right-hand columns extended beyond the narrow page, where global overflow hiding made them inaccessible. No columns or values are removed.
- Long recorded regime labels and strategy tags wrap inside their cards instead of overflowing.
- Chart ticks grow from 9px to 14px, with clearer tick/grid colors and more visible bootstrap sample paths. Existing chart forms, data, medians, scales and metric computations are unchanged. Canvas fallback fits even when the optional chart library is absent, and empty/unavailable charts show explicit guidance instead of an unexplained blank plot.
- Responsive summary, chart, confluence and recorded-context groups fit desktop through 320 CSS pixels. Error, running, empty and chart-unavailable states retain readable explanations. Idle “click Run” instructions are hidden while a worker owns the run.

## Display-only review features
- Report section links jump to summary, sample paths, strategy table, scanner context and recorded regime. They do not start a run or change data.
- An expandable reading guide explains sample coverage, risk-normalized R, bootstrap limitations and the separation between historical results and current scanner context.
- Headings describe historical samples rather than implying proof of future performance. The strategy chart is correctly labelled as the first 10 listed, not a newly ranked top 10. Full strategy names remain in the table.

## Boundaries and verification
2,942 Python tests and 945 browser scenarios passed against a clean release extraction, including 70 new Research checks. Ten final synthetic previews were individually inspected; loaded-chart previews use the actual existing Chart.js 4.4.1 renderer, not a drawn substitute. The external dependency is unchanged and is not bundled into the application.

No strategy, backtest calculations, runner ownership, publication guards, order execution, sizing, daily risk, storage or recovery behavior changes. Host/app/server and other screen labels change version literals only. Prior tests remain identical except the one existing workspace-version expectation is updated to this release; its assertion is not removed or relaxed. No orders were placed.

Windows/WebView2, OS scaling and actual MT5 DEMO acceptance remain required. Follow LOCAL_DEMO_ACCEPTANCE.md. Stop and back up before upgrading; preserve consistent history, execution journals and matching daily-risk anchors under START_HERE.md / PAPER_AND_RECOVERY.md. No schema migration. No error-free, profitability or real-money-readiness certification.
