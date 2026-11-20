# Improvement Roadmap After v1.2

## Completed in v1.3–v2.3

- Four-layer technical, pattern, derivatives, and microstructure synthesis.
- Explanation-first packet, psychology/risk states, and MT5-only fallback.
- Optional verified options-context layer with IV, skew, put/call OI,
  expiry concentration, max pain, and point-in-time freshness controls.
- Evidence agreement/conflict, scenario planning, decision states, per-layer
  quality, missing-input disclosure, and advisory risk scaling.
- Eight-timeframe closed-candle matrix, higher-timeframe opposition gate, and
  upcoming-trade radar with triggers, invalidation, horizons, and blockers.
- W1 context, advanced Fibonacci/FVG lifecycle maps, multi-timeframe levels,
  and one-click complete AI-readable Desktop export with 100 closed candles
  per timeframe.
- Active pivot-leg Fibonacci, extension targets, FVG quality/freshness,
  inverse FVGs, balanced price ranges, and multi-timeframe FIB/FVG clusters.
- Multi-leg Fib ensembles/clusters, FVG touch/reaction analytics, stacked gaps,
  liquidity voids, delivery-state classification, and conditional plans.
- Persistent transition-only zone tracking and conservative point-in-time FVG
  touch research with minimum-sample and drawdown controls.
- Liquidity-pool and sweep maps, displacement events, Fib time symmetry,
  nested FVGs, price-delivery chains, staged opportunity workflow, candidate
  deduplication, multi-timeframe clusters, and responsive command-center UI.
- Confirmed swing structure, HH/HL/LH/LL state, point-in-time BOS/CHOCH,
  order blocks, breakers, inducement, contextual price action, SMC radar
  families, and the multi-timeframe structure-map UI.
- Multi-speed EMA/SMA ribbon, slope/cross/compression lifecycle, RSI 7/14/21
  alignment and regime, confirmed divergence and failure swings, MA/RSI radar
  families, and the multi-timeframe Momentum Stack UI.
- HMA/VWMA and session VWAP, MACD, ADX/DMI, Stochastic RSI,
  Bollinger/Keltner squeeze lifecycle, ATR/bandwidth regimes, indicator-vote
  conflicts, and advanced momentum/volatility radar families.

The remaining options work below refers to automated point-in-time Deribit
history and richer Greeks—not the verified CSV context already supported.

## Highest value

1. **WebSocket market data** — trades, book ticker, and incremental L2 books
   with sequence-gap recovery for Coinbase, Kraken, Binance, Bybit, and OKX.
2. **Order-flow engine** — cumulative volume delta, aggressive buy/sell
   imbalance, absorption, sweep failure, microprice, and liquidity withdrawal.
3. **Real-time liquidation streams** — venue-specific forced-order feeds with
   deduplication and explicit incomplete-coverage labels.
4. **Options regime** — Deribit IV term structure, 25-delta skew, put/call OI,
   expiry concentration, and volatility risk premium.
5. **ETF context** — verified daily flow import; avoid fragile webpage scraping.
6. **On-chain context** — optional Coin Metrics Community integration first;
   paid Glassnode/CryptoQuant only if the user later chooses credentials.

## Research quality

7. Persist every public observation to SQLite/Parquet with source timestamps.
8. Add point-in-time multi-venue backtests, funding, spread, slippage, outage,
   and stale-feed simulation.
9. Add purged walk-forward validation, parameter-stability maps, multiple-test
   correction, Monte Carlo drawdown, and minimum sample-size gates.
10. Track expectancy by regime, venue availability, weekday/weekend, timeframe,
    and signal family; quarantine deteriorating strategies automatically.

## Operations

11. Add public-feed health cards to the web and Tkinter dashboards.
12. Add Windows Task Scheduler/service installation and daily database backups.
13. Add log rotation, disk-space monitoring, and corruption-safe database repair.
14. Add notification routing for feed outages, recovery, and circuit-breaker
    events without sending duplicate trade alerts.

## Safety boundary

External information should improve context and confidence, not silently replace
broker-native sizing or create an automatic live-order path. No strategy should
be promoted as profitable until it passes cost-aware walk-forward and
forward-demo validation.
