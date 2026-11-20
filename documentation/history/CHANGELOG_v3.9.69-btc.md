# v3.9.69-btc

- Reserve auxiliary backtest ownership through target cleanup, callbacks and startup acknowledgement; reject overlapping research jobs.
- Keep startup error publication under API admission ownership and expose worker_busy status.
- Frontend waits for drain before re-enabling retry/finalizing errors; old reports are not substituted for failed current jobs.
- Preserve primary feed exceptions/interruption through secondary disconnect/note failures and harden diagnostic formatting/failure callbacks.
- 29 new methods; 2,138 tests pass with zero skips/ResourceWarnings. See V3.9.69_BACKTEST_DRAIN_AUDIT.md for scoped evidence and native limitations.
- No default strategy/risk, outcome-accounting or broker-execution change.
