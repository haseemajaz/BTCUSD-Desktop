# Round 70 — offline research charts and clearer assumptions

This full package builds on Round 69 and remains based on v3.9.102-btc. It does not represent a new trading-engine version.

## Changes

- Bundles Chart.js 4.4.1, the same version previously requested from a CDN, with its MIT license. The fixed local route is used by the Research page and the dashboard's stored-analytics charts. The Research page uses system fonts instead of fetching Google Fonts. The app as a whole is not an offline application: first-time Python dependency setup requires internet, and market data still requires a working MT5 connection.
- Research reports now show recorded sample, spread, slippage, commission, entry timing, same-bar policy and history assumptions. Missing or unsupported metadata is labeled as such, not reconstructed from today's defaults. The separate FVG model's different denominators, zero-R placeholders, costs and ordering are explained in a disclosure.
- Newly generated FVG research reports add resolved and formed-zone denominators, no-touch and expired counts, and metric definitions. The calculations and trade logic are unchanged. Existing saved reports are not rewritten.
- The dashboard identifies stored modeled results accurately and reports a missing chart library while keeping validated numeric results visible. A failed chart render remains subject to the existing fail-closed behavior.

## Validation and limitations

Synthetic-only checks passed: 3,022 Python regression tests; 140 browser checks at 320, 390, 650, 1024 and 1440 px with real bundled Chart.js and simulated asset failure; 12 dashboard checks for local and missing library; and 41 existing optional-evidence browser cases (the existing test fixture was adjusted to intercept the new local asset). The fixed local asset route was checked for normal, missing-file and path-traversal cases. Browser checks used Chromium in Linux with synthetic data, not a broker feed.

Native Windows, WebView2, actual MT5 connectivity and real demo orders were **not tested**. These checks are not proof of trading safety or profitability. Real and contest accounts remain blocked. Stopping new entries does not close existing positions; an in-flight submission can still complete. Independently verify MT5 and complete `LOCAL_DEMO_ACCEPTANCE.md` on a separate demo account before relying on demo execution. No order execution, sizing, risk or safety gates were intentionally changed.

## Local library provenance

`application/engine/vendor/chart-4.4.1.umd.js` is Chart.js 4.4.1 from the project's previously used cdnjs URL, `https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js`. SHA-256: `74401d738dd3e03ee5dfb3b6841210fe2c4ead8a960c4011ca4ba0b78a9fd8f3`. License: `application/engine/vendor/CHARTJS-LICENSE.txt`. The included hashes check accidental changes, not independent security certification.

For installation and upgrading, read `START_HERE.md` and `COMPLETE_PACKAGE_MERGED.md`. Extract to a new writable folder, keep backups, and do not copy live state over a running installation. Test scripts are in `support/round70`.
