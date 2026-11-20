# Round 72 — radar and research consistency

This complete package builds on Round 71 and remains based on v3.9.102-btc. It is not a new trading-engine version. Read `START_HERE.md` and `COMPLETE_PACKAGE_MERGED.md` before installing or upgrading.

## Changes

- For reports explicitly identifying the chronological event backtester and its known completed-outcome denominator, the result API checks complete outcome counts, win rate and expectancy against total R, with tolerances for the producer's rounding. Where curve coverage metadata is complete, it also checks coverage and the final curve value against total R. Inconsistency makes the result unavailable instead of displaying the contradictory report. The API derives a check-status field at read time; it does not rewrite stored reports. Incomplete/legacy reports are not assigned invented semantics and are shown as not checked. These checks do not authenticate reports, establish profitability, or verify every metric, strategy breakdown, intermediate curve point, or source data.
- The radar distinguishes an explicitly empty timeframe or cluster list from missing or invalid data. Missing grades make the grade A/B count unavailable. Readiness is no longer labeled as confluence. The unlabelled, non-obvious proximity bar was removed; the numeric distance to trigger is labeled. The workflow is labeled as an illustrative sequence, not live progress.
- Zone distance fallback calculations use the positive recorded ATR, including ATR below one; missing or non-positive ATR is unavailable. A new scan omits radar candidates when two-decimal published levels collapse directional geometry rather than inventing or shifting a price. This is a research candidate change and can also affect radar context attached to an audit record. The candidate producer does not have broker precision information; this does not replace broker tick-size validation.
- No order execution, position sizing, risk or safety gate was intentionally changed. No historical simulation calculation was changed.

## Validation and limitations

In Linux, 3,033 Python tests passed, including synthetic arithmetic, legacy, API rejection, and rounding tests. Synthetic browser checks passed at 320, 390, 700, 1024 and 1440 pixels: 90 new radar and 45 new research checks, plus 110 Round 71 radar, 115 Round 71 research, 140 Round 70 offline-research and 12 dashboard checks. Another 41 prior browser compatibility cases passed. Desktop and narrow screenshots were reviewed. These checks use synthetic data; they do not prove security, trading safety or profitability.

Windows, WebView2, real MT5 connectivity and actual demo orders were **not tested**. The application is not wholly offline: initial dependency setup needs internet and live market data needs MT5. Real and contest accounts remain blocked. Stopping new entries does not close existing positions; an in-flight submission can still complete. Independently verify MT5 and complete `LOCAL_DEMO_ACCEPTANCE.md` on a separate demo account before relying on demo execution.

Test instructions are in `support/round72/README.md`. Extract to a new writable folder and keep a stopped, consistent backup. See `START_HERE.md` and `PAPER_AND_RECOVERY.md` for state preservation; do not delete risk or journal files to bypass a block. Integrity hashes detect accidental changes, not independent security certification.
