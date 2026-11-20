# BTCUSD Validation Checklist

1. Confirm your broker's exact BTCUSD alias and contract specifications in MT5.
2. Populate `data/news_calendar.csv` with verified UTC USD and BTC events.
3. Export broker-native BTCUSD history; do not reuse the source asset calibration outputs.
4. Run the automated tests and chronological event backtest with realistic weekend spreads, slippage, commission, and gaps.
5. Recalibrate thresholds separately by timeframe and weekday/weekend regime.
6. Demo-forward test through volatile and quiet periods before relying on alerts.
7. Keep the system research/paper-only; it does not place orders.
