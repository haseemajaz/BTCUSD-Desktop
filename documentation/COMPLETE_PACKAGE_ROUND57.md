# Round 57 — other timing deviations

This complete merged package builds on Round 56; earlier notes and evidence remain historical. Extract the full ZIP and follow `START_HERE.md`.

## Changes

In Workspace → Latest candle → Candle history & spacing, **Other timing deviations** reviews adjacent loaded candle timestamps whose elapsed time differs from the selected nominal timeframe but was not included in the existing long / very-short heuristic. Its summary shows the count when at least two candles are loaded. The expanded view shows shorter and longer counts, timestamps in UTC, exact elapsed duration, difference from nominal and a button to review the adjacent candles. Lists are newest-first with five entries per page and top and bottom controls. An older page stays anchored to its first pair across new arrivals while that pair remains eligible; otherwise the view resets with a notice. A selection is revalidated on click and on refresh; disappeared or reclassified pairs lose their highlights. Cached or unverified snapshots remain labeled view only.

For nominal interval N, this separate category includes elapsed durations from 0.5×N through 1.5×N inclusive, excluding exactly N. The existing extreme categories remain unchanged: below 0.5×N is very short and above 1.5×N is long. Timing comparisons use parsed JavaScript timestamps at millisecond precision. Difference is elapsed time minus nominal, **not** a missing-candle count. The two disclosures are disjoint; neither is a feed audit. Market closures, session schedules and feed conventions may affect spacing. A timestamp difference does not prove missing data, current freshness or a data defect. The information is descriptive, not a signal, prediction, or execution input.

The new review uses the already loaded validated snapshot and does not fetch data or modify the chart. The existing chart warnings, strategy, risk and backend trading code are unchanged. No paper or broker orders are placed by this review.

## Validation and limitations

- 183 focused synthetic browser checks cover all eight timeframe thresholds, boundary milliseconds, counts, paging, endpoint revalidation, cached state, keyboard focus, contrast and responsive behavior. Screenshots were inspected in narrow and desktop states.
- 2,249 checks in selected earlier synthetic browser suites passed. The complete backend suite passed 2,946 tests on Linux Python 3.13, pandas 3.1.1 and NumPy 2.5.4. Pandas date-frequency deprecation warnings remain in test fixtures; see `support/round57/README.md` for scope and `support/round56` for prior compatibility evidence.
- These tests are not an exhaustive audit. Native Windows, Python 3.11/3.12 on Windows, WebView2, MT5, real feeds, and broker integration were **not tested**. This release does not guarantee profitability, data completeness or trading safety. Use a demo environment for local acceptance first.

## Upgrade precautions

Stop the existing app and back up the whole installation, especially settings, databases, paper history, logs and safety journals. Extract to a separate writable folder. Existing state is **not automatically migrated**; follow the existing upgrade and acceptance documentation before deciding whether to migrate it. Never overwrite the only copy of historical data.
