# Round 56 — interval context and compatibility

This is the complete merged package, built on Round 55. Earlier notes and evidence remain as historical context. Run from a newly extracted folder as described in `START_HERE.md`.

## What changed

- The flagged-interval cards now show **Open vs previous close** and **Later open-to-close**, alongside the existing close-to-close change. These are descriptive calculations from the loaded, validated adjacent OHLC candles. No additional fetch is performed; filtering, paging, review and cached/view-only labeling remain in place. A revision to the later open refreshes the card even if timestamps and closes do not change.
- Open vs previous close = (later open − earlier close) / earlier close × 100. Later open-to-close = (later close − later open) / later open × 100. Close-to-close = (later close − earlier close) / earlier close × 100. They use different denominators and do not simply add. Rounding is to two decimals, with tiny nonzero moves shown as less than 0.01%; invalid or unrepresentable results are unavailable. OHLC does not establish a tick-by-tick path, an executable price gap, missing candles, a forecast, or a trade signal.
- Four pandas duration constructions now explicitly specify minutes in `data_manager.py`, `live_history.py`, `database.py`, and `backtest.py`. These paths contribute to quality checks, live history/freshness, legacy closed-bar eligibility, and backtest timeframe inference. The intention is identical durations with improved NumPy compatibility; no strategy, thresholds, risk, or order-execution rules were intentionally changed. Because these are safety-sensitive paths, compare the detailed synthetic evidence and perform local demo acceptance before use.

## Validation and limits

- Linux/Python 3.13: 2,946 backend tests passed under each of pandas 2.3.3 / NumPy 2.5.5 and pandas 3.1.1 / NumPy 2.5.4. 352 old/new synthetic behavior comparisons passed in each environment across all supported timeframes. They are not an exhaustive proof of equivalence.
- 89 focused browser checks and 1,809 existing synthetic browser checks passed. Responsive previews in `support/round56/previews` were inspected at narrow and desktop widths. Tests use synthetic responses, not live prices.
- Remaining warnings include generic-unit timedelta deprecations in test fixtures under pandas 2 / NumPy 2.5 and date-frequency warnings in fixtures under pandas 3. Compatibility with future versions is not guaranteed.
- **Not tested:** native Windows, Python 3.11/3.12 on Windows, WebView2, MT5, real feeds, or a broker. This release is not a profitability or trading-safety guarantee. Test in a safe demo environment first.

## Upgrade precautions

Stop the existing app and back up the full installation, especially paper history, databases, settings, logs and safety journals. Extract this ZIP to a separate new writable folder; state is **not automatically migrated**. Follow the full instructions and acceptance checks in `START_HERE.md` and the existing package documentation before deciding whether to migrate any state. Never overwrite the only copy of historical data.
