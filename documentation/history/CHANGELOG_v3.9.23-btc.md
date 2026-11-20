# v3.9.23-btc — Evidence persistence and publication

- Preserve first candle/logic pairs and add hashed full observations for corrections/context changes.
- Validate candle numeric metadata, aware intervals, timeframe and logic fields before SQL.
- Bind paper admissions to the recorded signal identity.
- Freeze missing-cycle expiry for absent, unready or invalid FVG observations.
- Reject malformed persisted zone geometry, state, direction, timeframe and timestamps.
- Preserve calculation precision of source FVG bounds, widths and entry models.
- Export one checked strict snapshot; recheck service readiness before output.
- Avoid same-second desktop export collisions using microseconds plus UUID names.
- Use one copied state for packet history annotations and publication gating.
- Show unavailable D1 references explicitly, retaining legitimate zero changes.
- Add 36 regressions; 523 tests pass with no skips.

No strategy enhancements or automatic orders. Stop writers and back up state before upgrade. Existing ledger evidence is not repaired or certified; invalid legacy FVG state requires review. See the audit report for limits.
