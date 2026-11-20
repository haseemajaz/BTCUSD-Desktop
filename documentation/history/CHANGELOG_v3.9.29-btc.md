# v3.9.29-btc — Manual context and FVG research integrity

- Share strict analyst CSV structure, aware-UTC selection and representable typed age validation across Bitcoin/options feeds.
- Reject conflicting selected-instant observations; accept identical equivalent-UTC records and preserve no backfill.
- Neutralize boolean/overflow numeric values; publish CME gaps only as complete positive ordered pairs.
- Validate FVG controls, chronological aware indices, candle quality and finite real prices/nonnegative volume.
- Normalize FVG research sessions/timestamps to UTC.
- Defer unproven entry-bar targets; preserve entry-bar STOP_FIRST and cap subsequent target gaps at target.
- Account for subsequent adverse stop gaps at observed bar opens, including losses below -1R.
- Retain full research price precision; include the final complete formation window.
- Disclose idealized costs, expiry placeholders, entry model and formation-order equity semantics.
- Use strict shared OHLC CSV and atomic JSON for FVG CLI; validate row widths and timestamp aliases.
- 55 new methods; 784 tests passed without skips on Linux.

Stop writers/back up state; reconcile conflicting observations and regenerate FVG reports. No new detector, automatic order execution or regenerated DOCX. Broker fills/costs, native installation and holdout/demo validation remain gates.
