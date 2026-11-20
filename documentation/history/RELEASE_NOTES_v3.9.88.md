# 3.9.88-btc — desktop packaging and demo execution

## Delivered

- One top-level `RUN_BTCUSD.bat`; source/resources are under `application`, documentation/history under `documentation`, checksums under `support`.
- Existing engine files remain together to preserve imports and resource paths. Fourteen legacy launchers are retained as non-executable `.bat.txt` reference files, not offered as launch options.
- Native pywebview/WebView2 app shell with an owned private loopback server, assigned port, startup health check, native menu and lifecycle cleanup. No external browser fallback.
- Host/origin checking and per-run private cookie; dashboard has no pywebview execution bridge. New execution controls are native-popup/menu actions, not order-sending HTTP endpoints.
- Risk/lot-cap popup, exact demo-account confirmation, manual news-calendar acknowledgement, one-session arming, explicit Stop and read-only execution status banner.
- BTC/USD-only DEMO order adapter with shared MT5 connection lock/lease; current publication/final-vote checks; post-arm confirmation policy; quote, lifecycle, account, news, grid, FOK, margin, SL/TP and risk checks.
- Durable pre-send intent journal and duplicate suppression; persistent daily equity/reserved-risk/trade caps; no automatic retry after uncertainty or silent rearming after restart.
- Existing research/paper ledger remains separate from actual demo execution records. The desktop-only status wrapper no longer claims automatic execution is impossible when a demo session is armed.

## Bugs/issues found and addressed in this work

1. Legacy launcher opened a fixed browser URL on a timed delay regardless of server readiness. New launcher owns/checks the service and opens an embedded window only after health succeeds. This changes the startup path; it is not a claim that the screenshot's exact Windows failure was reproduced.
2. Root-level documents, historical audits and numerous launchers cluttered the entry point. They are organized without throwing away historical material.
3. Execution preflight needed immutable starting equity/free-margin values: a synthetic mutable broker account record could otherwise change both sides of a comparison. Captured scalar values now protect the comparison.
4. Reopening a consumed setup popup could leave its confirmation inactive. Reconfiguration now disarms, replaces the old popup and uses a fresh single-use setup object.
5. Closing/cancelling during confirmation could race arming. Cancellation is recorded before waiting for the API lock; a pending arm cannot leave the app armed after that cancellation. Dismissing an already successful confirmation is distinguished from cancelling an unfinished one.
6. A worker exit must not leave an apparently armed session. Executor worker teardown explicitly disarms; storage/native/data errors fail closed.
7. Cleanup attempts must continue after a window-cleanup error. Trader and host shutdown are attempted separately and errors retained.
8. Two original tests read legacy launchers at old locations. Only their paths now point to archived text; original assertions remain. The new launcher/root/lifecycle behavior has separate tests.

9. pywebview recursively advertises public object attributes. Popup callbacks/window/locks/flags are now private, leaving only preview/arm/cancel advertised.
10. A too-restrictive popup CSP could block the library’s dynamic API function construction. The policy now permits that required feature, with a browser regression, while denying external resources/network connections.

## Deliberate boundaries

- **Real-money execution is blocked in code**, not hidden behind a default checkbox.
- No EXE build, bundled Python/MT5/WebView2, automatic news feed, automatic user-data migration, broker-certified fills, automatic emergency close, stop trailing, journal-reset or automatic reconciliation.
- Price levels off the broker grid are rejected, not silently rounded to change the strategy. Unsupported fill policies/contracts also block. This may result in few or no eligible demo trades for a broker until separately reviewed.
- Local checks are not an atomic lock against other terminals, robots, manual trading or separate installation copies. Do not run them concurrently on this contract.
- Strategy profitability, live edge and comprehensive absence of bugs are not established by offline regressions.

See `V3.9.88_DESKTOP_AUDIT.md` for recorded verification and `LOCAL_DEMO_ACCEPTANCE.md` for the native integration gate.
