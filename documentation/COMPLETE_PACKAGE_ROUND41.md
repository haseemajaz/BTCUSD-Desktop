# Round 41 — complete merged desktop package

This is the complete source-based Windows app, based on the supplied Merged Round 40 archive (SHA-256 `17b623640efd3dd29ab7e30c657d9f592544ec4f1aefa7f05fbc4b315fe89670`). Earlier features, files and documentation are retained; no patch copying is needed. The underlying desktop backend remains v3.9.102-btc. Only `application/engine/workspace.html` changed in the application. No backend trading, risk, alert, stored-record, data-feed or order-execution code changed.

## What's new

Open **Latest closed candle · price details**, then **20-candle range & close change**. This optional read-only panel shows the highest high and lowest low across the latest 20 validated closed candles of the selected timeframe, including the latest candle. It also shows:

- **Close in range:** `(latest close − window low) / (window high − window low) × 100`. A close at the low is 0% and at the high is 100%. If the full window's high and low are equal, position is undefined and shown as unavailable.
- **Close change:** `(latest close / first window close − 1) × 100`. Twenty closes span 19 close-to-close intervals, so this is not a 20-period return. It is not annualized and is not a trading or investment return.

All four values require 20 valid candles; otherwise the number available is shown. Percentages are rounded to two decimals, and nonzero magnitudes below 0.005% are labeled `<0.01%` with direction preserved for change. Prices use the app's existing display rounding. No missing candles are invented; invalid sequences are not used. The surrounding status labels still indicate cached/unverified snapshots. The existing interval heuristic flags spacing greater than 1.5 times the nominal timeframe across the last 20 candles; normal market closures may trigger it, smaller gaps and other data-quality problems may be missed, and no warning is proof neither of freshness nor of completeness. RSI retains its separate whole-loaded-history gap check. Always check timestamps and data source.

The panel is descriptive and **not** a breakout signal, forecast, profitability measure or trade approval. It does not feed alerts, paper trading, risk decisions or MT5 order execution. Its collapsed default limits visual clutter, while the four cards and keyboard-accessible disclosure adapt to narrow screens.

## Validation and limits

- 288 focused synthetic browser checks across 12 screen widths, covering range math and boundaries, 19/20-candle thresholds, flat range, gaps, cached and invalid data, disclosure state, keyboard access, color contrast and no mutation requests.
- 225 prior RSI checks, 480 candle-context checks, 318 workspace checks, 614 history interaction checks and 104 earlier workspace visual-review scenarios passed with intercepted synthetic browser data.
- 2,942 Python tests passed in an isolated Linux copy, with no failures, errors, skips or captured resource warnings.
- `support/round41` includes the new test, synthetic previews and results. These checks do not establish behavior with real market data or broker orders. Earlier rounds' validation reports are historical, not certifications of this build.

## Install or upgrade

Extract the complete ZIP into a new writable folder. Read `START_HERE.md` and run `RUN_BTCUSD.bat`. Python 3.11/3.12, Microsoft WebView2 Runtime and MetaTrader 5 are external Windows prerequisites; first setup may download dependencies. This is not a standalone EXE. Stop the old app and back up the entire installation, paper history, runtime execution journals and safety records before upgrading. They are not migrated automatically; follow the preservation instructions in `START_HERE.md`.

Native Windows, WebView2, actual MT5 connection and broker behavior were not tested here. Test the new copy disarmed with a demo account according to `LOCAL_DEMO_ACCEPTANCE.md`. No profitability, error-free-operation or production-readiness claim is made.
