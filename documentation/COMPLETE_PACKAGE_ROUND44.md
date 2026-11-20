# Round 44 — complete merged desktop package

This complete source-based Windows app builds on Merged Round 43 (SHA-256 `a3032f2742452fe9a467915935bb2f937f430f175166909f5194d90d29c764df`). Earlier features, files and documentation are retained; no patch copying is required. The backend remains v3.9.102-btc. The only changed application file is `application/engine/workspace.html`; no backend trading, risk, alert, data-feed, stored-record or order-execution code changed.

## New 20-close dispersion context

Open **Latest closed candle · price details → 20-candle range & movement**. Beneath the range cards, two responsive, read-only cards describe the latest 20 validated closed prices in the selected timeframe, including the latest close:

- **Close standard deviation:** population standard deviation of those 20 close prices, `sqrt(sum((close − mean)^2) / 20)`, expressed in price units. This divides by 20, not 19. It describes dispersion of *price levels*, not annualized return volatility, ATR, a prediction or a trade return.
- **Latest close z-score:** `(latest close − mean) / population standard deviation`. The sign indicates whether the close is above or below the mean; the number is in standard deviations. The latest close is part of the same window used to calculate the mean and deviation. This is not an out-of-sample or probability estimate and does not assume a normal distribution.

Fewer than 20 candles makes both values unavailable and displays the count. Equal closes produce zero deviation and an undefined z-score, not an invented zero score. Calculations use centered offsets and scaled deviations to reduce rounding/overflow; if the result is not representable, it is unavailable. Display values are rounded, and tiny nonzero magnitudes are identified instead of rounded to zero.

Irregular spacing and stale or poor-quality data can affect both values. Existing short/long-interval warnings are heuristics: no warning does not prove freshness or completeness. Cached or unverified snapshots remain view-only. Check candle timestamps and source. None of these values is a trade signal or affects alerts, simulation, execution gates, orders or trading decisions.

## Validation and limitations

- 352 focused synthetic browser checks across 12 widths, including flat and insufficient histories, the 1–20 analytic result, 25 independently generated high-precision Decimal reference vectors, very large values, floating-point underflow, gap/cached states, accessibility and unchanged chart output.
- Earlier synthetic regressions passed: 351 coverage, 314 movement/snapshot, 288 range, 225 RSI, 480 candle-context, 318 workspace and 614 history checks, plus 48, 45 and 104 workspace scenarios.
- 2,942 Python tests passed in an isolated Linux copy with zero failures, errors, skips or captured resource warnings. `support/round44` contains tests, reference vectors, synthetic screenshots and machine-readable results. Prior validation records describe earlier builds and do not certify live broker behavior.

## Install / upgrade safely

Extract the entire ZIP into a new writable folder, read `START_HERE.md`, then run `RUN_BTCUSD.bat`. Python 3.11/3.12, Microsoft WebView2 Runtime and MetaTrader 5 are external Windows prerequisites; first setup may download dependencies. This is not a standalone EXE. Stop the old installation and back up the complete installation, paper history, runtime execution journals and safety records before upgrading. They are not automatically migrated; follow `START_HERE.md`.

Native Windows, WebView2, actual MT5 connection and broker operation were not tested here. Test a separate copy disarmed with a demo account, following `LOCAL_DEMO_ACCEPTANCE.md`. No profitability, error-free-operation or production-readiness claim is made.
