# AI TXT Export and Advanced FIB/FVG Analysis — v1.9

## Export button

After the scanner completes one full cycle, click **Export AI TXT → Desktop**
in either dashboard. The local agent writes:

`BTCUSD_AI_Complete_Analysis_YYYYMMDD_HHMMSS.txt`

to the active Windows Desktop. The file is plain UTF-8 text and can be attached
to any AI that accepts text files.

## Contents

The export contains the complete current intelligence packet, all-timeframe
candle matrix, upcoming radar, current filtered signals, public-source context,
support/resistance levels, FIB/FVG maps, and exactly the 100 latest completed
candles available for each default timeframe:

`M1, M5, M15, M30, H1, H4, D1, W1`

Each candle includes timestamp, OHLCV, direction, body/range percentage,
upper/lower wick percentage, and a deterministic shape label. The last
completed D1 candle also appears in its own section.

## Embedded AI prompt

The prompt tells the receiving AI to:

- use only supplied values and never invent missing information;
- compare minute, hourly, daily, and weekly structure;
- evaluate levels, FIB OTE, FVG lifecycle, candles, and radar candidates;
- reject unconfirmed or higher-timeframe-conflicting ideas;
- return conditional trigger, invalidation, targets, horizon, and cancellation;
- separate current signals, upcoming watchlists, and no-trade;
- prefer no-trade when evidence is weak or contradictory.

## Fibonacci map

For each timeframe, the engine finds the high and low of the latest 100 closed
candles and determines the chronological impulse direction. It publishes
retracement prices at 0%, 23.6%, 38.2%, 50%, 61.8%, 70.5%, 78.6%, and 100%,
plus the 61.8%–78.6% OTE zone and distance from current price.

## Fair-value-gap lifecycle

The engine detects three-candle bullish and bearish imbalances and records:

- lower and upper boundary;
- midpoint and formation candle;
- OPEN, PARTIAL, or FILLED status;
- fill percentage;
- distance from current price;
- overlap with the active Fibonacci OTE zone.

FIB and FVG levels are research zones, not guaranteed reversal levels.

## Files and API

- `data/latest_ai_export_source.json` — atomic source for TXT generation.
- `data/latest_fib_fvg.json` — structured timeframe maps.
- `POST /api/export-ai-analysis` — writes the latest TXT to Desktop.
- `GET /api/fib-fvg` — returns current FIB/FVG analysis.