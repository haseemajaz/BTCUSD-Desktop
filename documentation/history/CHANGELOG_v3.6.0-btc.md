# Changelog — v3.6.0-btc

## Security and API safety

- Intercepts every `/api/*` `OPTIONS` request before endpoint code, preventing preflight requests from starting a backtest or causing any other mutation.
- Adds optional constant-time `X-BTCUSD-API-Token` checks for all mutating API methods.
- Refuses non-loopback server binding unless `BTCUSD_API_TOKEN` is configured.
- Caps incoming request bodies at 64 KiB and adds a restrictive browser Permissions Policy.
- Returns HTTP 500 for failed export or clear operations instead of reporting failure with status 200.

## Data recovery and audit integrity

- Creates a unique timestamped backup directory before database clearing; hourly exports can no longer overwrite the safety copy.
- Shares a per-path lock across audit logger instances and refreshes the chain head while holding it, preventing in-process chain forks.
- Flushes and fsyncs each audit event before advancing the in-memory chain head.
- Accepts legacy unchained records only before the first chained event and rejects an unchained row inserted after chaining begins.

## Offline verification

- Rejects malformed hashes, duplicate entries, absolute paths, traversal paths, and package-escaping paths in the release manifest.
- Parses runtime JSON strictly and rejects NaN/Infinity plus files above the 20 MB safety limit.

## Validation

- 137 automated tests passed; 1 Flask route-execution test was dependency-skipped because Flask was not installed in the audit sandbox. The same preflight invariant is also covered by a dependency-independent source contract.
- Python compilation passed.
- Frontend JavaScript syntax, manifest coverage, ZIP integrity, strict JSON, and no-execution scans passed in final packaging validation.
