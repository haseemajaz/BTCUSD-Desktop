# FIB/FVG Zone Tracking and Point-in-Time Research — v1.9

## Persistent lifecycle tracker

Each FVG receives a stable ID derived from timeframe, direction, formation
timestamp, and boundaries. The state store retains:

- current lifecycle state;
- quality, freshness, touches, and mitigation;
- first and last seen timestamps;
- missing-cycle count;
- inversion direction;
- bounded transition history.

Events are emitted only for a new zone or a genuine state change. A zone absent
for the configured number of cycles becomes `EXPIRED`. This avoids repeated
alerts for an unchanged zone.

Files:

- `data/fib_fvg_zone_state.json`
- `data/latest_fib_fvg_events.json`

## Point-in-time FVG research

The research model:

1. detects an FVG using only candles available at formation;
2. calculates ATR, displacement, volume, quality, session, and Fibonacci
   overlap using only past data;
3. waits for a later touch of consequent encroachment;
4. applies a 0.25 ATR stop and 2R target;
5. checks stop before target on ambiguous candles;
6. expires unresolved plans at the configured horizon.

Results contain formed/touched/resolved counts, win rate, expectancy R, profit
factor, maximum drawdown R, and median bars to touch. A timeframe remains
`INSUFFICIENT_SAMPLE` until it reaches the configured resolved-trade minimum.

Historical results are not a forecast. The simplified model does not reproduce
broker latency, all spread regimes, order-book queueing, or discretionary
execution.

## Operation

Drag a broker OHLCV CSV onto `RUN_FIB_FVG_RESEARCH.bat`, or run:

`python fib_fvg_research_cli.py broker_btcusd.csv --timeframe H1`

Runtime endpoints:

- `GET /api/fib-fvg/events`
- `GET /api/fib-fvg/research`

The AI export embeds both tracker state and the latest research report, while
instructing external AI systems not to treat insufficient samples as an edge.