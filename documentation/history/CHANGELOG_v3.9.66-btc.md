# v3.9.66-btc

- Reuse strict optional scalar conversion in public feeds; reject nonzero conversion underflow rather than inventing neutral zero.
- Normalize known optional numeric fields on owned payloads while retaining strict native nonfinite/core quote rejection.
- Preserve finite Binance quotes when ordinary midpoint addition overflows.
- Isolate unavailable optional notional/daily-change calculations across affected adapters instead of publishing Inf or disabling valid core quotes.
- 35 new regression methods; 2,057 tests pass with zero skips/ResourceWarnings. Ordinary supported outputs match in 2,500 five-adapter comparisons.
- No default risk/strategy or broker execution change. See V3.9.66_PUBLIC_NUMERIC_AUDIT.md for scope and unverified native/live-feed limits.
