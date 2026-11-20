# v0.4 — Built-in trade ledger, checker, and candle audit

## New modules

- `trade_ledger.py`: SQLite candles, logic evaluations, signals, paper trades,
  checker observations, and management events
- `trade_checker.py`: continuous bid/ask outcome and MFE/MAE checker
- `candle_logic.py`: 24 fully audited candle rules
- `ledger_cli.py`: summary and record inspection
- `strategy_voter.py`: independent evidence-family voting
- `drift_monitor.py`: paper-performance strategy quarantine
- `health_monitor.py`: runtime feed, candle, error, and latency health

## Record behavior

Every closed candle is uniquely keyed by symbol, timeframe, and opening time.
Repeated scanner cycles update logic records without duplicating the candle.
Every candle rule is stored, whether it matched or failed, so the system can
later analyze false positives, missed setups, and rule frequency.

Approved signals create paper trades only. The checker uses the bid for BUY
exits and ask for SELL exits, records every observation, and closes trades at
stop, target, or expiry. No broker order is sent.

## Accuracy protections

- multiple patterns from the same evidence family count as one vote
- at least two independent evidence groups are required by default
- opposing evidence can force WAIT
- degraded strategies are quarantined only after the configured sample size
- health snapshots and all blocks are written to the audit log