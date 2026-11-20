# v3.9.44-btc

The risk planner now rejects non-positive prices, numeric-string/coerced inputs and malformed symbol/side/grade identity before approval. A supplied R:R must be a positive finite numeric value; pricing geometry remains the calculation source rather than supplied R:R. Invalid falsey configuration objects no longer silently select default policy.

Every supplied broker numeric field is checked, including an unused primary tick value when a positive loss tick value is selected. Missing optional tick-value fields and a legitimate zero loss-value fallback remain supported. Strings, booleans, None, negative tick values and non-finite fields do not become fallback defaults.

Approved plan diagnostics retain calculation precision rather than rounding small positive stop distances/spreads/R:R to zero. Human-readable formatting still rounds; published lot precision, volume-grid flooring and budget checks remain unchanged. Default thresholds, daily anchor persistence/locking and portfolio rules are unchanged.

**Checks:** 1,395 tests passed, no skips; 28 new methods. Temporary risk-state files and controlled synthetic inputs, positive/fallback and daily-loss controls. Source and fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures; sizing: 2,000 cases, zero invariant failures. See `V3.9.44_RISK_INPUTS_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop processes and back up runtime state. Callers relying on numeric strings or falsey invalid configs must validate inputs explicitly. Diagnostic JSON can contain more precision; fields/schema are unchanged and no state migration/repair is included. Plans remain advisory/manual-paper only. Broker/account/spec identity and currency/fills are not authenticated by these type checks. Native Windows/MT5, the prior broker-gap case, realistic costs/fills and holdout/demo remain required. No new strategy, execution, detector harness or regenerated DOCX.

