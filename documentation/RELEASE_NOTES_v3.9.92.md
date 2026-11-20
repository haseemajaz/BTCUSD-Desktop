# BTCUSD Desktop v3.9.92 — retained workspace and automatic paper simulation

- New default Workspace with readable responsive design, separate connection/data/service status, chart, paper trade detail and complete paginated local paper history.
- Broker connection check now respects the terminal connected flag, not just the existence of IPC metadata. Reconnection runs on backend workers; normal analysis rebuilding no longer wipes the new workspace chart.
- Cached display state survives transient failures and is separately persisted for restart. It never grants current execution permission. Chart studio retains same-timeframe reference bars on failed requests while hiding eligible analysis. Advanced analysis retains cached bars but clears stale active signals/account metrics.
- Paper worker starts with the application, never calls a broker, persists deduplicated simulated entries/outcomes/events and displays entry/SL/TP levels. Missing quote paths are not fabricated into wins.
- Existing guarded MT5 DEMO execution remains opt-in and disarmed at startup. REAL and CONTEST are not enabled. No typed phrase was added.

Read PAPER_AND_RECOVERY.md for the exact sampled-quote model, storage and gaps. Paper results are R-unit simulations, not account P&L or profitability evidence. Retain prior execution safety state before upgrading. No real orders or native Windows tests were performed. Complete LOCAL_DEMO_ACCEPTANCE.md.
