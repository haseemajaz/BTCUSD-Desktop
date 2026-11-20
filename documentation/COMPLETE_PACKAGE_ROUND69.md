# Round 69 — workspace clarity and safer orientation

This package builds on Round 68 and remains based on v3.9.102-btc. It is a targeted visual and navigation update, not a new trading engine release.

## Changes

- Paper simulation and broker demo cards have clearer mode labels and separate visual accents.
- The demo card explicitly states where to stop new entries and that existing MT5 positions remain open. The live status and reason still come from the existing native status poll; the new text is not a control or evidence that an order has stopped.
- A keyboard-operable **Where to go** guide explains the existing chart, paper history, Chart Studio, radar, advanced analysis and research destinations. Opening it sends no request and changes no market, broker, or trading state. Following a link navigates normally.
- No strategy, execution, sizing, freshness, storage, migration, authentication or risk gate was intentionally modified. Existing Python and workspace JavaScript are unchanged.

## Important limits

Native Windows, WebView2, real MT5 data and broker orders were not tested in this environment. Real and contest accounts remain blocked; do not treat this package or its synthetic tests as a trading-safety or profitability certification. Stop does not close positions; an already in-flight submission can complete. Independently check MT5. Complete `LOCAL_DEMO_ACCEPTANCE.md` on a separate demo account before relying on demo execution.

News remains manually reviewed and may be incomplete. Paper results are sampled, not tick-level fills, and exclude fees, swaps and liquidity. Status can be unavailable or stale; cached data remains view-only. Follow Round 68 guidance before changing the calendar.

## Upgrade

Stop new entries, inspect MT5 orders/positions, close the old app, and back up the complete stopped installation. Extract this ZIP into a separate writable folder. State is not automatically migrated. Preserve a consistent paper database, native execution journal and matching daily-risk anchors as described in `START_HERE.md` and `PAPER_AND_RECOVERY.md`. Never delete state to bypass a block. No schema migration is introduced.

See `support/round69/README.md` for synthetic verification and its limits.
