# Round 73 — Chart Studio data integrity

This complete package builds on Round 72 and remains based on v3.9.102-btc. It is not a new trading-engine version. Read `START_HERE.md` and `COMPLETE_PACKAGE_MERGED.md` before installing or upgrading.

## Changes

- Chart Studio's RSI 14 is unavailable for the first 14 closes instead of displaying a fabricated neutral 50. From the 15th close, Wilder smoothing retains the prior calculation. A true flat initialized series can still show 50. The chart leaves missing values as gaps, and inspected-candle messaging explains the warm-up.
- Chart Studio's UTC-day weighted-price overlay uses feed volume. A zero accumulated denominator produces an unavailable value, not a substituted close. UTC offsets are normalized to UTC; paths break across UTC-day boundaries. The overlay is unavailable on daily and weekly candles. The chart and its research PNG export explicitly say that loaded-session coverage is unverified and may be partial, and that feed volume is not exchange-traded volume. This is not a complete-session certification.
- Opportunity Radar and Chart Studio use the same strict candidate display validator in `publication_guard.js`. Invalid direction, geometry, types or candidate lists make the entire current watchlist unavailable, not partially verified. Current candidates and trigger overlays remain hidden in replay or when the publication gate is unavailable. Errors rendering the radar or zone sidebar are isolated so subsequent status and local-alert updates are attempted; local alerts still depend on eligible live data and the application running.
- The backend VWAP and radar generation calculations, execution, position sizing, risk and safety gates were not intentionally changed. A backend VWAP fallback identified in review remains for a separate analysis; this release does not claim to fix backend calculations or verify profitability.

## Validation and limitations

The Linux environment passed 3,033 Python tests. Synthetic Chromium tests passed 150 new assertions across 320, 390, 700, 1024 and 1440 pixel widths, plus prior Round 72 radar and research suites and the existing Chart Studio compatibility suite. Desktop and mobile synthetic screenshots were reviewed. These tests do not prove market-data quality, security, trading safety or profitability.

Windows, WebView2, real MT5 connectivity and actual demo orders were **not tested**. The app is not wholly offline: first-time dependency setup needs internet and live market data needs MT5. Real and contest accounts remain blocked. Stopping new entries does not close existing positions; an in-flight submission can still complete. Complete `LOCAL_DEMO_ACCEPTANCE.md` on a separate demo account before relying on demo execution.

Extract to a new writable folder and keep a stopped, consistent backup. See `START_HERE.md` and `PAPER_AND_RECOVERY.md`; do not delete risk or journal files to bypass a block. Integrity hashes detect accidental changes, not independent security certification. Run the synthetic checks as described in `support/round73/README.md`.
