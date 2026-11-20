# Round 61 — browse deviations within indicator windows

This complete merged package builds on Round 60. Earlier notes and evidence remain historical. Extract the full ZIP and follow `START_HERE.md`.

## What changed

In Workspace, open **Latest closed candle · price details → Candle history & spacing → Compare indicator windows → Browse deviations by window**. Select the latest 15 candles, latest 20 candles, or all loaded candles. The browser combines long, very short and other off-nominal intervals in newest-first order, with five entries per page and newest/newer/older/oldest controls when needed. Each entry shows both UTC endpoints, observed duration, nominal duration and their difference. **Review adjacent candles** opens the existing loaded-candle review with both endpoints labeled.

Window boundaries are applied to both adjacent candles: a 15-candle window contains at most 14 intervals and a 20-candle window at most 19. Partial windows describe the available data; fewer than two candles cannot be compared. No-deviation and cached/unverified states are identified separately. Older pages anchor to their first pair as new data arrives; if that pair is no longer adjacent and eligible within the selected window, the list returns to newest with a notice. Changing window or timeframe resets the page. Page changes and refreshing data maintain or safely restore keyboard focus as appropriate.

Long means more than 1.5× nominal; very short means less than 0.5×. Other off-nominal intervals differ from nominal within those boundaries, including exactly 0.5× and 1.5×. Difference is elapsed time minus nominal, not a missing-candle count. Market sessions and feed conventions can affect timestamps. A deviation does not establish a feed defect, and a zero count does not establish freshness or completeness. This is not a trade signal.

The browser uses loaded closed candles only. It does not fetch data, change the chart, or intentionally alter indicator formulas, backend, strategy, risk rules or execution.

## Validation and limitations

- 928 focused synthetic browser checks cover window and threshold boundaries, mixed-category ordering, all eight supported timeframes, paging and refresh anchors, endpoint navigation, keyboard focus, responsive layouts, partial and cached states, and chart/network invariants. Six synthetic datasets were compared with the Round 60 workspace for indicator outputs and chart pixels; this is not exhaustive proof of equivalence.
- See `support/round61/README.md` for reproducible checks, previews and previous browser regression results. Backend unittest discovery passed 2,946 tests on Linux Python 3.13 with pandas 3.1.1 and NumPy 2.5.4; fixture date-frequency deprecation warnings remain.
- Native Windows, Windows Python 3.11/3.12, WebView2, MT5, real feeds and broker integration were **not tested**. This is not a profitability, completeness or trading-safety guarantee. Use a demo environment for local acceptance first.

## Upgrade precautions

Stop the existing application and back up the entire installation, especially settings, databases, paper history, logs and safety journals. Extract to a separate writable folder. Existing state is **not automatically migrated**; follow the upgrade and acceptance documentation before deciding whether to migrate it. Never overwrite the only copy of historical data.
