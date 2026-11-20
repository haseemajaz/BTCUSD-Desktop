# Complete package — Visual Round 36

This full source-based Windows desktop package builds on the complete Round 35 archive with all earlier improvements pre-applied. The underlying desktop backend remains v3.9.102-btc; this is not a standalone executable or a v3.9.103 backend. The Round 35 ZIP SHA-256 was `d068f208e268c8a4240989a0e52ed9c3a8f3d0e706d15baa626682cba060e4df`.

## This round

- The Advanced analysis account and system-readiness panels have clearer labels, stronger contrast and a compact, readable single-column layout on very narrow screens.
- Readiness values no longer disappear behind an ellipsis; long values and diagnostic text can wrap. Account values are preserved rather than clipped. The existing account formatting, freshness gate and health calculations are unchanged.
- The healthy research-feed note now says that demo-trader status is separate, rather than claiming execution is disabled. The note does not report whether the demo trader is armed. Check the native MT5 Demo Trader status separately before any action.
- The only changed application files are `application/engine/dashboard.html` and its engine manifest. Apart from the one readiness-note string, dashboard scripts are unchanged. The backend, trading logic and execution safeguards are unchanged.

## Install and preserve state

1. Close the old app and back up the entire existing installation while stopped, including paper history, news calendar, safety journals and runtime state. Read `START_HERE.md` and `PAPER_AND_RECOVERY.md` before upgrading. State is **not automatically migrated**; do not overwrite or delete existing journals.
2. Extract the entire ZIP to a **new writable local folder**, separate from the old installation. Read `START_HERE.md`, then double-click `RUN_BTCUSD.bat`.
3. Windows, Python 3.11 or 3.12 with the Python launcher, WebView2 Runtime, and a running MT5 installation are prerequisites. Initial setup needs internet access for dependencies. The app is not an offline standalone EXE.
4. Verify the account, contract, current data and safeguards on a separate demo installation before use. Nothing was deployed. Synthetic tests do not establish trading performance or production safety.

## Validation and evidence

The local Linux run passed 2,942 Python regressions. Synthetic Chromium checks covered unavailable, healthy, degraded, positive/negative, zero, invalid and unusually long values across ten widths, with before/after state and text comparison. Browser and earlier focused feature suites were rerun. Exact reports and reviewed synthetic previews are in `support/round36/`; prior-round evidence is historical, not a certificate for this release. Run `python support/verify_integrity.py` to verify the shipped-file manifest.

**Limitations:** Native Windows/WebView2 and actual MT5 operation were not tested here. No simulation or test suite guarantees error-free behavior. Follow the native acceptance guidance, preserve the original installation and start disarmed.
