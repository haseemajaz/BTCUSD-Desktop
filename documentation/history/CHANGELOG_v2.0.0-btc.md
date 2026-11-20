# BTCUSD Super Agent Research v2.0.0-btc

## Added

- Buy-side and sell-side liquidity-pool clustering.
- Resting, swept, and swept-and-reclaimed pool states.
- Closed-candle displacement events with structure-break evidence.
- Per-timeframe price-delivery chain and conflict reporting.
- Fibonacci price-and-time symmetry windows.
- FVG revisit, remaining-imbalance, proximity, decay, and role fields.
- Nested-FVG maps.
- Liquidity Sweep + Displacement radar family.
- Nested FVG Reaction radar family.
- Fibonacci Price + Time Window radar family.
- Candidate grade, workflow stage, confluence, ATR distance, R:R, checklist,
  blockers, and next action.
- Candidate deduplication and multi-timeframe opportunity clusters.
- Timeframe opportunity heatmap.
- Redesigned responsive radar command center with filtering and FIB/FVG
  proximity board.

## Safety

- Fibonacci time symmetry is context only, never an entry trigger.
- Radar stages are watchlist states, not trade approvals.
- Every setup still requires closed-candle confirmation and existing gates.
- No automatic order execution was added.