# Round 58 — scoped indicator-quality context

This complete merged package builds on Round 57. Earlier notes and evidence remain historical. Extract the full ZIP and follow `START_HERE.md`.

## What changed

The Workspace closed-candle context now shows **other off-nominal** timing deviations in its quality notes, separately from the existing long and very-short categories. The recent history note counts only intervals between the most recent 20 loaded candles (or all available if fewer). RSI and Wilder ATR notes use all loaded candles, matching their history-based calculation scope. The coverage summary also reports the count. The 14-bar simple true-range mean itself uses the latest 15 candles; the 20-candle note is a broader context warning, not a claim that each displayed calculation was affected.

A **Review other timing deviations** button appears when such intervals exist in the loaded history. It opens the existing review disclosure, starts at the newest page, and moves keyboard focus there. If the button disappears on refresh, focus is restored to the quality note. Cached or unverified snapshots remain explicitly labeled view only.

The methodology disclosure explains that the calculations operate on the candle sequence and are not adjusted for elapsed time. The other-deviation category includes elapsed durations from 0.5× through 1.5× nominal, excluding exactly nominal; the existing extreme thresholds remain unchanged. Deviations may reflect session schedules, feed conventions or data issues and do not prove missing candles, freshness or an executable price gap. These warnings are descriptive and are not trade signals, feed certification, new trade gates or orders.

Only `workspace.html` and its integrity hash changed within the application. No indicator formula, strategy, risk rule, order execution or backend Python code was intentionally changed. The navigation does not fetch data or change the chart.

## Validation and limits

- 179 focused synthetic browser checks covered warning windows, boundaries, stale/cached and insufficient-data states, keyboard focus, review navigation, network/chart invariants and responsive layouts. Five synthetic data samples were compared against Round 57 for all existing candle-context results and chart pixels; this is not an exhaustive proof of equivalence.
- 4,446 checks in selected previous synthetic browser suites and 2,946 backend tests passed. Backend tests ran on Linux Python 3.13 / pandas 3.1.1 / NumPy 2.5.4. Fixture date-frequency deprecation warnings remain; historical pandas 2 warnings are recorded in Round 56's evidence.
- Native Windows, Python 3.11/3.12 on Windows, WebView2, MT5, real feeds and broker integration were **not tested**. This is not a profitability, completeness or trading-safety guarantee. Use a demo environment for local acceptance first.

## Upgrade precautions

Stop the existing application and back up the entire installation, especially settings, databases, paper history, logs and safety journals. Extract to a separate writable folder. Existing state is **not automatically migrated**; follow the upgrade and acceptance documentation before deciding whether to migrate it. Never overwrite the only copy of historical data.
