# v3.9.78-btc

## v3.9.78 — Report metrics and bounded request recovery

Rejects invalid known report metrics before API readiness; summary cards no longer convert missing/null evidence into zero, and adjacent chart/table coercion is blocked. Historical-backtest header/body requests have an eight-second deadline with visible recovery. A timeout does not cancel server work or automatically retry a start.

**Checks:** 2,320 tests (24 new methods), 122 actual-page browser scenarios, no final failures/errors/skips/captured warnings. One isolated test harness was adapted for the new helper/deadline timers; all its existing test methods/assertions are unchanged. See `V3.9.78_METRIC_AND_TIMEOUT_AUDIT.md`.

Complete legacy summaries and genuine zero/null-factor results remain supported; incomplete summaries are unavailable in the UI. Calculations and risk controls are unchanged. Native Windows/MT5 demo acceptance remains required before enhancements. Back up, stop processes and extract the complete ZIP separately, including `report_validation.py`.

