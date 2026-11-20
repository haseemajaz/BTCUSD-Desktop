# Changelog — v3.9.16-btc

## Corrected

- Legacy regime classification validates complete finite OHLC history and rejects irregular chronology.
- Removed the remaining absolute-dollar ATR volatility rule; regime decisions now use ATR ratio, ATR percentage, and rolling ATR percentile.
- Legacy backtest bar counts, timeframe lists, confidence, account balance, and risk settings are range- and type-validated before connecting to MT5.
- Historical backtests reject malformed, non-finite, non-positive, duplicate, off-grid, or reordered candle history.
- Detector exceptions abort the affected legacy backtest instead of silently removing decision bars.
- Legacy stop gaps record the observed bar-open exit and realized loss beyond `-1R`; favorable target gaps remain capped at the planned target.
- Completed legacy outcomes require valid sides, finite values, and signs consistent with WIN or LOSS.
- Backtest results publish through atomic strict-JSON writes.
- AI exports validate timeframe grids, candle geometry, signal scores, R:R, levels, aware timestamps, and BUY/SELL geometry.
- AI source snapshots and desktop text exports publish atomically; desktop export rejects non-standard JSON values.
- Market-history normalization no longer silently sorts reversed timestamps.

## Validation

- 265 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- The detector harness produced 10,894 outputs and 272 actionable events with zero invariant failures.
- Python compilation, five frontend JavaScript checks, strict JSON, integrity verification, and prohibited execution-call scans passed.
- The revised 60-page handbook was rendered and visually inspected.

## Scope

These corrections strengthen legacy research and export integrity. Bar-based simulation still cannot reconstruct intrabar order, queue position, partial fills, latency, or broker-specific slippage, and the controls do not establish profitability.
