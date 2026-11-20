# Round 60 — direct review from indicator windows

This complete merged package builds on Round 59. Earlier notes and evidence remain historical. Extract the full ZIP and follow `START_HERE.md`.

## What changed

In Workspace, open **Latest closed candle · price details → Candle history & spacing → Compare indicator windows**. For each window (latest 15 candles, latest 20 candles, all loaded candles), the card now identifies the newest off-nominal interval by its category, elapsed duration and UTC endpoint timestamps. When one exists, **Review adjacent candles** opens the existing loaded-candle review at its two endpoints, labels the newer and older candle, and moves keyboard focus to its status. The newest is selected by time across all three categories, not by severity. Because the windows overlap, several cards can correctly identify the same interval.

Partial windows use only the available loaded candles. A window with no deviations says so, and one with fewer than two candles says spacing cannot be compared; neither shows a review button. If a refresh changes or removes the interval while its review button has keyboard focus, focus returns to the comparison summary rather than silently retargeting the focused action. The review revalidates endpoint adjacency and classification against the currently loaded snapshot. Cached or rejected-refresh data remains labeled **Cached or unverified · view only**.

These are timestamp-spacing observations, not missing-candle counts, a feed audit or a trade signal. Market sessions and feed conventions can affect spacing; even zero deviations do not establish freshness or completeness. Review uses loaded closed candles only, without fetching data or changing the chart. No indicator formula, backend, strategy, risk rule or execution behavior was intentionally changed.

## Validation and limitations

- 433 focused synthetic browser checks cover window selection and boundaries, all eight supported timeframes, interval classifications, endpoint review, refresh and cache states, keyboard focus, responsive layouts and chart/network invariants. Six synthetic datasets were compared with the Round 59 workspace for indicator outputs and chart pixels; this is not exhaustive proof of equivalence.
- See `support/round60/README.md` for reproducible checks, visual previews and previous browser regression results. Backend unittest discovery passed 2,946 tests on Linux Python 3.13 with pandas 3.1.1 and NumPy 2.5.4; fixture date-frequency deprecation warnings remain.
- Native Windows, Windows Python 3.11/3.12, WebView2, MT5, real feeds and broker integration were **not tested**. This is not a profitability, completeness or trading-safety guarantee. Use a demo environment for local acceptance first.

## Upgrade precautions

Stop the existing application and back up the entire installation, especially settings, databases, paper history, logs and safety journals. Extract to a separate writable folder. Existing state is **not automatically migrated**; follow the upgrade and acceptance documentation before deciding whether to migrate it. Never overwrite the only copy of historical data.
