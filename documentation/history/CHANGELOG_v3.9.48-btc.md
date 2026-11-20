# v3.9.48-btc

## v3.9.48 — Raw research numeric-input audit

Event backtests and walk-forward research now validate the actual OHLC values supplied to detectors rather than a separately coerced copy. Boolean, numeric-string, datetime, timedelta and complex prices are rejected as invalid real numeric prices. Duplicate column labels are explicitly rejected before detector execution; genuine integer/float prices, including NumPy scalars and object-wrapped real numbers, remain supported.

Dynamic spreads now use the shared finite-real-number predicate instead of `float(...)` coercion. NumPy booleans and numeric strings cannot masquerade as spread prices; invalid entry spreads are counted/rejected and invalid open-trade spreads abort the research run. Genuine numeric zero remains valid.

**Checks:** 1,515 tests passed, no skips, in source and fresh extraction; 32 new methods. Seeded compatibility stress versus v3.9.47: 200 histories, 400 paired runs (800 engine executions), 3,280 matching trade pairs and matching rejection counters, zero failures. Python compilation, five frontend syntax bundles, 356-file manifest, ZIP and external SHA-256 checks passed. See `V3.9.48_RESEARCH_NUMERIC_INPUTS_AUDIT.md`.

**Upgrade:** stop processes and back up runtime state. Custom research callers that supply numeric text must parse and validate at a trusted ingestion boundary before running research; do not blindly coerce booleans or time-like values. No strategy/risk thresholds, schema migration, history repair, automatic trading or regenerated DOCX. Windows/MT5 and the prior missing-interval/reconnect scenario remain unverified gates. Synthetic parity is not independent execution correctness or profitability proof.

