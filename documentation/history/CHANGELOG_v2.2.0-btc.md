# BTCUSD Super Agent Research v2.2.0-btc

## Added

- EMA 8/13/21/34/50/100/200 and SMA 20/50/200 maps.
- Bullish, bearish, mixed, and compressed ribbon states.
- Price location relative to the fast EMA ribbon.
- ATR-normalized EMA slopes and distance.
- EMA 8/21, 21/50, and 50/200 cross lifecycle.
- RSI 7/14/21 values and alignment.
- RSI zones and bullish/bearish range regimes.
- RSI 50 reclaim and loss events.
- Confirmed regular and hidden divergence.
- Confirmed RSI failure swings.
- Multi-timeframe momentum bias, alignment, and MA/RSI conflict.
- MA Ribbon Pullback, MA Compression Expansion, RSI Divergence, and RSI 50
  Momentum Shift radar families.
- Eight-timeframe Momentum Stack dashboard panel.
- MA/RSI API and complete AI TXT export integration.

## Safety

- Crosses, divergences, and failure swings use completed candles.
- Overbought or oversold RSI is never treated as a standalone reversal.
- MA and RSI confluence scores are rankings, not win probabilities.
- No automatic order execution was added.