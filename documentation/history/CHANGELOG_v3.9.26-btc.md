# v3.9.26-btc — Reporting, drift and standalone health

- Validate all matching strategy paper evidence before drift sample thresholds.
- Quarantine ERROR/unknown/incoherent/future records; retain valid OPEN/EXPIRED exclusion from legacy metrics.
- Enforce unique allowed paper-trade/signal identities and ordered aware admission joins.
- Reject allowed admissions contradicting blocked plans/portfolio context and supplied plan-side mismatches.
- Validate outcome CSV headers and row widths; support BOM and normalized header names.
- Validate the documented outcome alias as well as status; reject conflicting labels and incorrect R signs.
- Require standalone health's completed-cycle monotonic heartbeat, not only a recent tick.
- Require real health controls, aware candle times/known frames and valid error counts.
- Copy snapshot candle maps; sanitize corrupt internal metadata to unhealthy strict-JSON-safe output.
- Convert UTC normalization overflow to a labelled validation error.
- Add 43 tests; 646 pass with no skips on Linux.

No strategy enhancements or automatic execution. Back up state and stop writers before upgrade. Invalid legacy records/audit joins/outcome files require review. Reports and health do not prove fills, broker cash, account isolation or profitability. See audit report for scope and remaining gates.
