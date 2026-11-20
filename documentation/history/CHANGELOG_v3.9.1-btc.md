# Changelog — v3.9.1-btc

## Pre-enhancement bug-fix audit

- Applied the v3.9 entry-qualification pipeline to the web scanner; it no longer publishes context states through the older permissive lifecycle function.
- Aligned web thresholds with the research scanner: minimum score 72, grade B, and two candidates per side/timeframe.
- Added the explicit playbook detector set to the web scanner so desktop and web paths no longer omit different strategy families.
- Added the same context-versus-entry policy to chronological event backtests and the MTF decision engine.
- Moved context removal ahead of confidence ranking and top-N limits so static conditions cannot crowd genuine confirmation events out of the candidate set.
- Corrected missing M30 lifecycle duration (1,800 seconds); M30 setups were previously timed as M1.
- Rejected future/not-yet-closed confirmation timestamps instead of clamping their age to zero.
- Rejected NaN and Infinity price geometry at lifecycle entry.
- Fixed classification where notes such as “watch for rejection” could accidentally self-confirm a static S/R level.
- Changed legacy backtesting from five-bar sampling to every-bar decisions, next-open entry, preserved technical levels, and exact-event deduplication.
- Prevented global name/nearby-price deduplication from suppressing valid later occurrences throughout a backtest.
- Added stale broker-tick rejection before signals, trade checks, or web publication; health now records the broker quote time rather than scanner receipt time.
- Completed launch-directory independence for signal logs and the standalone analysis viewer.

## Validation

- 169 automated tests passed; one optional Flask route test dependency-skipped.
- Python compilation, five frontend JavaScript bundles, strict JSON, offline integrity, archive integrity, and prohibited execution-call scans passed.
