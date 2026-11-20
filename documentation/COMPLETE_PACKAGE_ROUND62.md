# Round 62 — filter deviations within indicator windows

This complete merged package builds on Round 61. Earlier notes and evidence remain historical. Extract the full ZIP and follow `START_HERE.md`.

## What changed

In Workspace, open **Latest closed candle · price details → Candle history & spacing → Compare indicator windows → Browse deviations by window**. Alongside the existing window selector, **Deviation type** now filters long intervals, very short intervals, or other off-nominal intervals; **All types** is the default. Results remain newest first. The summary distinguishes the number matching the selected type from the total number of deviations in that window, including when a type has no matches. If fewer than two candles are available, it says spacing cannot be compared rather than presenting a zero result.

Changing either selector returns the list to its newest page. Changing the window retains the selected deviation type; changing timeframe resets pagination and retains the selectors. On older pages, the first pair stays anchored while still eligible; an unavailable anchor returns to newest with a notice. The existing review buttons show the selected pair in the loaded-candle review. Cached or unverified snapshots remain explicitly labeled view only. The controls stack on narrow screens and support keyboard focus.

A 15-candle window has at most 14 adjacent intervals; a 20-candle window has at most 19. Long means greater than 1.5× nominal, very short means less than 0.5×, and other off-nominal includes the exact boundaries but excludes exactly nominal. The summary counts are observed timestamp deviations, not missing-candle counts. Session schedules and feed conventions can affect timestamps; no deviations do not establish freshness or completeness. This is not a feed audit or trade signal.

The filter and review use loaded closed candles only. They do not fetch data, change the chart, or intentionally alter indicator formulas, backend, strategy, risk rules or execution.

## Validation and limitations

- 3,166 focused synthetic browser checks cover all window/type combinations, independent classification, threshold boundaries, all eight supported timeframes, filtered counts, paging and refresh anchors, endpoint navigation, keyboard focus, responsive layouts, partial and cached states, and chart/network invariants. Six synthetic datasets were compared against Round 61 for indicator outputs and chart pixels; this is not exhaustive proof of equivalence.
- See `support/round62/README.md` for reproducible checks, previews and previous browser regression results. Backend unittest discovery passed 2,946 tests on Linux Python 3.13 with pandas 3.1.1 and NumPy 2.5.4; fixture date-frequency deprecation warnings remain.
- Native Windows, Windows Python 3.11/3.12, WebView2, MT5, real feeds and broker integration were **not tested**. This is not a profitability, completeness or trading-safety guarantee. Use a demo environment for local acceptance first.

## Upgrade precautions

Stop the existing application and back up the entire installation, especially settings, databases, paper history, logs and safety journals. Extract to a separate writable folder. Existing state is **not automatically migrated**; follow the upgrade and acceptance documentation before deciding whether to migrate it. Never overwrite the only copy of historical data.
