# Changelog — v3.9.8-btc

## Corrected

- Browser mutation protection no longer trusts a matching unvalidated `Host` header. Loopback requests require loopback source and target hosts, matching scheme, and matching effective port unless an explicit configured origin is used.
- This closes a DNS-rebinding path where a malicious hostname could otherwise appear same-origin while resolving to the local server.
- Non-loopback binding now requires an API token of at least 32 characters.
- Bind host and port are validated before the MT5 scanner thread starts; invalid configuration cannot briefly start background broker activity before server refusal.
- Server ports must be integers from 1 through 65535.
- Backtest-unavailable responses use HTTP 503 and already-running responses use HTTP 409.
- Database-unavailable stats, analytics, export, and clear endpoints use HTTP 503.
- System status now handles non-numeric, NaN, Infinity, negative duration, and invalid timeframe counters without crashing or reporting false freshness.

## Validation

- 209 automated tests passed; four Flask route-execution tests were dependency-skipped because Flask is unavailable in the audit environment. The same invariants have dependency-independent helper and source-contract coverage.
- Randomized detector stress test: 11,144 outputs, 272 actionable events, zero actionable invariant failures.
- Python compilation, frontend JavaScript syntax, strict JSON, integrity verification, and prohibited execution-call scans passed.

## Scope

These controls reduce local-browser and remote-server attack surface. They do not replace an operating-system firewall, reverse proxy, TLS, rate limiting, or professional deployment review.
