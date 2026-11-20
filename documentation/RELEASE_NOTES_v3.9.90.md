# BTCUSD Desktop v3.9.90 — corrective release

This is a demo-only offline regression candidate, not live-trading approval.

## Repairs
- A last-moment execution lease now measures monotonic elapsed time as well as a fresh wall clock after blocking final checks. News-window and signal/quote expiry are checked at the resulting boundary.
- Recalculate the exact order against current broker specifications, stop-risk and margin before send. Changed sizing or risk above its reservation blocks the send. Recheck account/permission/quote/position/publication/generation after recalculation.
- Reject inconsistent broker digits/point/tick size and non-exact entry/SL/TP grids; do not round strategy protection levels. Validate stop/freeze fields individually and reject boolean filling masks.
- Bind popup review to login, server, currency and exact contract, without a phrase/code to type. Refresh requires renewed review.
- Lock risk/lot/daily controls and Refresh while Start is pending and after success. Restore controls on rejection; Cancel/Close remains available.
- Return/display enforced durable daily minima rather than higher requested limits. Reject risk per trade above an already tightened daily cap.
- Atomically block reservation if an unresolved intent exists for the same account in the same journal. This is not a cross-installation or broker-wide lock.
- Clarify stopped-install upgrade retention of the execution journal and daily risk anchors; no automated migration is added.

One top-level RUN_BTCUSD.bat, embedded-window behavior, scrolling/navigation, demo-only restriction, no-retry behavior and existing strategy/advisory risk algorithms remain intact. Core strategy/feed/risk_manager source files were not changed; the native execution wrapper was changed deliberately.

## Validation and gate
See V3.9.90_DESKTOP_AUDIT.md and the accompanying evidence bundle for exact final test results. Native Windows 3.11/3.12, WebView2 and MT5 demo acceptance remains outstanding. No native terminal or real order was invoked. More conservative checks may skip otherwise visible signals.

Before upgrading, read START_HERE.md, retain execution state, and keep the old installation stopped. Do not overwrite a running application or use a funded account.
