# Round 71 — radar and research integrity

This complete package builds on Round 70 and remains based on v3.9.102-btc. It is not a new trading-engine version. See `START_HERE.md` and `COMPLETE_PACKAGE_MERGED.md` for installation and upgrade guidance.

## Changes

- The opportunity radar validates candidate direction, timeframe, price geometry and supported optional fields before displaying the list. If a candidate packet is malformed or unavailable, the list and dependent counts are unverified rather than partially presented as valid. Text-derived candidate and structure values are safely rendered. Missing optional values are shown as unavailable rather than invented as zero; legitimate zero values remain visible. This is targeted input handling, not a complete security audit.
- Research charts identify combined simulated cumulative R as a modeled result, not a shared-capital portfolio or account equity. The chart uses outcome index and unsmoothed, non-animated lines. Newly generated reports record the total and truncation status of the curve and retained trade records. Older reports are not rewritten; missing or inconsistent coverage metadata is shown as unknown.
- Reports without recorded pattern-type metrics show an explicit empty state, rather than a chart suggesting data exists. No historical categories have been reconstructed. Empty sample metrics are shown as N/A where a statistic cannot be established, and charts have explicit empty or unavailable states. These are display and additive metadata changes; trading and simulation calculations were not intentionally altered.

## Validation and limitations

Synthetic-only tests in Linux included 3,024 Python regression tests, 110 radar browser checks, 115 research browser checks and 140 existing offline-research browser checks at multiple screen widths, plus 12 existing dashboard checks and 41 older browser compatibility cases. Screenshots were reviewed for desktop and narrow layouts. Chart.js remains bundled locally, but the entire application is not offline: first-time dependency installation needs internet and market data needs MT5.

Windows, WebView2, live MT5 connectivity and actual demo orders were **not tested**. These checks are not proof of trading safety, security or profitability. Real and contest accounts remain blocked. Stopping new entries does not close existing positions; an in-flight submission can still complete. Independently verify MT5 and complete `LOCAL_DEMO_ACCEPTANCE.md` on a separate demo account before relying on demo execution. No order execution, sizing, risk or safety gates were intentionally changed.

Test scripts and synthetic fixtures are described in `support/round71/README.md`. The included hashes detect accidental changes, not independent security certification. Extract the complete ZIP to a new writable folder and keep backups; never copy live state into a running installation.
