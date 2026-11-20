# v3.9.21-btc — Web history-gap integration hotfix

- Reproduce the v3.9.20 missing-interval reconnect storm in the original server loop with a healthy fake MT5 feed.
- Add live-only newest-contiguous-suffix selection, with a 200-closed-bar minimum and strict malformed/off-grid rejection.
- Quarantine histories per timeframe before any analysis; do not count history faults as terminal connection failures.
- Block the signal stream on incomplete configured history, clear missing-frame caches, and invalidate pre-gap research cache context.
- Expose quality, gap bounds, usable counts, and warm-up gate through state/health/chart endpoints and AI exports.
- Refuse stale cached analysis/export readiness when fewer than two frames are usable.
- Add `diagnose_mt5_history.py`, a local broker-history diagnostic with no trade/ledger operations.
- 425 tests pass, no skips; 36 new regression methods.

Scoped to `server.py`, the route shown in the supplied Windows log. Existing standalone scanner/research policies remain unchanged. No gap filling, relaxed research validation, broker-calendar assumptions, live orders, native Windows certification, or DOCX handbook regeneration.
