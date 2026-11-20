# BTCUSD Desktop v3.9.89-btc

## Requested workflow changes

- Removed the typed DEMO/account confirmation field. Choose risk and lot caps, review the displayed account, tick the review checkbox and click **Start demo auto-trader**.
- Added **Refresh connection** to retry readiness in the same popup. Success remains single-use; actual demo-account, matching-account, scanner, calendar and risk checks remain mandatory.
- Made all four app sections document-scrollable with persistent route navigation, larger controls/spacing, section shortcuts, wrapping chart labels and responsive panel stacking. Chart studio's sidebar stays in document flow on small screens.
- Kept the single root **RUN_BTCUSD.bat** launcher and native WebView2 app architecture; no browser-tab or fixed-port startup fallback.

## Reproducible defects fixed

- STOP now revokes pending setup authorization before waiting for execution locks. Main-window shutdown permanently revokes setup; a stale popup cannot cancel a newer session.
- Persisted tighter same-day loss/count caps instead of only retaining first-arm caps.
- Prevented rearming/restarting a permanently closed trader; improved failed worker-start cleanup and delayed publishing a trader until its worker starts.
- Revalidated cancellation, account, quote, position/order state, news, age, lifecycle, publication lease and feed connection generation **after** durable intent reservation. Known-no-send aborts are NOT_SENT with conservative retained reservations, never blindly retried.
- Journal outcome updates must transition exactly one pending intent; malformed stored risk/daily controls fail closed.
- Replaced the popup controller `js_api` object with exactly three exposed wrapper functions. This avoids pywebview 6.2.1 private-attribute fallback access to the controller; the main dashboard still has no execution bridge.
- Invalid non-ASCII local authentication tokens return denial instead of a server error. Cleanup attempts independent shutdown steps even after socket failure, and startup errors retain their original cause.
- Importing desktop_app no longer changes the caller's working directory. Instance locking occurs before opening/truncating daily logs.

- Dismissing the connection warning no longer reopens it on every polling cycle during the same outage; persistent unavailable status remains visible.
- Corrected one legacy test fixture to control both clocks; under a slower full run its import-time quote became stale. Production freshness gates are unchanged.

## Validation and limits

See **V3.9.89_DESKTOP_AUDIT.md** and the external evidence bundle for exact tests/results. All execution tests use fake brokers. Native Windows/WebView2/MT5 acceptance is outstanding. This is a Python app with a launcher, not a compiled EXE. REAL and CONTEST trading remain blocked; no profitability, live-readiness or bug-free guarantee is made. Existing broker positions are not closed by Stop.
