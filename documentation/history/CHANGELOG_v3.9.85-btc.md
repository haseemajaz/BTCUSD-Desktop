# v3.9.85-btc

## v3.9.85 — Desktop stale-state and failure invalidation

Clears old price/account/best-setup/current signal views on rejected evidence or render failure, rechecks the existing quote/analysis freshness gates, independently qualifies optional panels, removes invented change/default measurements and labels historical alerts. Status now identifies a fresh sampled quote (display only), not LIVE/trade approval.

**Checks:** 2,534 tests (40 new headless packaged-GUI methods), 299 retained browser scenarios. All 135 previous test/support files and trading/risk/sizing/producer/web/console logic unchanged. Headless widget doubles are not native Tk certification. See `V3.9.85_DESKTOP_STATE_AUDIT.md`. Native Windows/Tk/MT5/BTCUSDm demo/shadow acceptance is required **before enhancements**. Earlier sections below are historical.

See the audit for reproducible defects, unchanged boundaries, acceptance and rollback.
