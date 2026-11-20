# Moving Averages and RSI Engine — v2.2

## Moving-average map

Each timeframe publishes:

- EMA 8, 13, 21, 34, 50, 100, and 200
- SMA 20, 50, and 200
- full bullish or bearish EMA stack, mixed state, or fast-ribbon compression
- price above, below, or inside the EMA 8/13/21/34 ribbon
- ribbon width in ATR
- EMA21 and EMA50 slope in ATR per bar
- distance from price to EMA8, EMA21, EMA50, and EMA200 in ATR
- latest EMA 8/21, 21/50, and 50/200 cross with direction and age

## RSI map

The engine calculates Wilder-style RSI 7, 14, and 21. It publishes:

- fast/medium/slow bullish, bearish, or mixed alignment
- extreme-overbought, overbought, bullish, neutral, bearish, oversold, and
  extreme-oversold zones
- bullish-range, bearish-range, or range regime
- five-bar RSI slope
- completed-candle RSI 50 reclaim or loss
- regular and hidden divergence from confirmed price pivots
- confirmed bullish or bearish failure swing

Overbought or oversold does not mean price must reverse.

## Radar families

- `MA RIBBON PULLBACK`
- `MA COMPRESSION EXPANSION`
- `RSI REGULAR DIVERGENCE`
- `RSI HIDDEN DIVERGENCE`
- `RSI 50 MOMENTUM SHIFT`

The radar blocks or downgrades candidates when MA and RSI disagree, RSI is
already extremely extended, or divergence opposes the complete EMA stack.
Every item still requires a completed-candle price trigger and all normal
safety gates.

## Files and API

- `data/latest_ma_rsi.json`
- `GET /api/ma-rsi`
- Included automatically in the complete AI TXT export