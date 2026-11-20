# BTCUSD Super Agent Research v1.1.1-btc

## Real-time signal lifecycle

- Removed expired opportunities from the live dashboard.
- Hides signals after their stop or target has already been crossed.
- Hides entries when current bid/ask leaves less than 1.25 live R:R.
- Invalidates setups after excessive adverse movement.
- Enforces a three-closed-bar maximum lifecycle for M1, M5, M15, and H1.
- Labels opportunities as `ENTER NOW`, `ACTIVE`, or `WAIT RETEST`.
- Uses event timestamps in setup IDs so a genuinely new occurrence of the
  same strategy can appear normally.

## Retest detector correction

- S/R flip and consolidation-breakout retests now require the latest closed
  candle to be genuinely near the broken level.
- Replaced broad percentage tolerances with ATR-aware absolute tolerances.
- Prevents old retest levels from regenerating after price moves beyond them.