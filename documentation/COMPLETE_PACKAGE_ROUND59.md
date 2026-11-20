# Round 59 — indicator-window comparison

This complete merged package builds on Round 58. Earlier notes and evidence remain historical. Extract the full ZIP and follow `START_HERE.md`.

## What changed

In Workspace, open **Latest closed candle · price details → Candle history & spacing → Compare indicator windows**. The new responsive, keyboard-accessible disclosure compares adjacent timestamp counts across three distinct scopes:

- **Latest 15 candles**: the simple mean of 14 true ranges uses these 15 bars and their 14 adjacent intervals.
- **Latest 20 candles**: the 20-candle metrics use these bars and their 19 adjacent intervals.
- **All loaded candles**: RSI 14 and Wilder ATR 14 use the loaded history for initialization and smoothing.

Each window separately counts long, very short and other off-nominal intervals. Long is greater than 1.5× the nominal timeframe; very short is less than 0.5×; other off-nominal includes the two boundaries and excludes exactly nominal. Partial windows show how many candles are available; a single candle shows dashes because there is no interval to compare. An adequate window length does not by itself guarantee that an indicator is available. Current and cached/unverified snapshots remain clearly distinguished.

The counts describe elapsed time between *loaded adjacent candle timestamps*, not missing candles. They do not establish freshness, completeness or a feed defect, nor do they constitute a trade signal. Session schedules and feed conventions can affect spacing. The comparison does not fetch data, change the chart, or alter indicator formulas, backend, strategy, risk rules or execution.

## Validation and limits

See `support/round59/README.md` for reproducible synthetic browser checks, previews and regression evidence. Selected previous browser suites and the backend test suite were also run on Linux. Comparisons against Round 58 check specific synthetic samples; they are not proof of equivalence in every possible case.

Native Windows, Windows Python 3.11/3.12, WebView2, MT5, real feeds and broker integration were **not tested**. This is not a profitability, completeness or trading-safety guarantee. Use a demo environment for local acceptance first.

## Upgrade precautions

Stop the existing application and back up the entire installation, especially settings, databases, paper history, logs and safety journals. Extract to a separate writable folder. Existing state is **not automatically migrated**; follow the upgrade and acceptance documentation before deciding whether to migrate it. Never overwrite the only copy of historical data.
