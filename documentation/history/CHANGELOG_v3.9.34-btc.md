# v3.9.34-btc

## v3.9.34 — Alert cooldown and runtime-health audit

Alert reserve/commit/cleanup validate native finite clock and cooldown values under the reentrant lock. A per-instance monotonic watermark detects regressions; malformed saved timestamps or state tables fail explicitly. Cleanup validates before deleting history, and failed/abandoned reservations do not consume cooldown.

Health cycle completion cannot silently overwrite a backwards/invalid heartbeat or clear an invalid error counter. Only None clears a health data fault; malformed empty/nontext faults are unhealthy. Snapshots use one aware UTC evaluation time and flag candle timestamps beyond the existing two-second clock allowance. That diagnostic tolerance does not relax the separate strict candle-close confirmation gate.

**Checks:** 1,016 tests passed, no skips; 44 new methods. Twelve simultaneous same-key callers commit once. Fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.34_ALERT_HEALTH_AUDIT.md` and `BUILD_VALIDATION.md`.

**Upgrade:** stop writers/back up state; use native numeric cooldown controls and None for no health fault. Cooldown is volatile and not a delivery receipt. Paper admission, notification output and cooldown commit are not crash-atomic. Native Windows/MT5/device delivery, broker costs/fills, load and holdout/demo evidence remain unverified. No new detector, automatic execution or regenerated DOCX.

