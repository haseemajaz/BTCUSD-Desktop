# Complete package — Visual Round 35

This complete source-based Windows desktop package builds on the full Round 34 archive with all earlier improvements pre-applied. Its desktop backend remains v3.9.102-btc; it is not a standalone executable or a v3.9.103 backend. The Round 34 ZIP SHA-256 was `48f36592116e5757442c236246b4722c24cc8dd591b362c0826476c7fd9ce409`.

## This round

- The Advanced analysis connection notice has clearer contrast, spacing and a more prominent Dismiss action. The checks scroll in short windows while the action stays visible; long diagnostic text has its own keyboard-scrollable area.
- Keyboard focus enters the notice, cycles within its controls and returns to the previous control when appropriate. Escape and Dismiss continue to close it.
- Removed conflicting fixed retry-rate claims: scanner retry delays can vary. The notice retains attempt and last-check details when supplied. It distinguishes connection checks from the separate demo-execution permission checks rather than presenting algorithmic-trading permission as an analysis connection requirement.
- The only modified application files are `application/engine/dashboard.html` and its updated engine manifest. The dashboard changes concern notice styling, wording and focus management. Backend connection handling, market-data gating, trade logic and execution safeguards were not changed.

## Install and preserve state

1. Close the old app and back up the entire existing installation while stopped, including paper history, news calendar, safety journals and runtime state. Read `START_HERE.md` and `PAPER_AND_RECOVERY.md` before upgrading. State is **not automatically migrated**; do not overwrite or delete existing journals.
2. Extract the entire ZIP to a **new writable local folder**, separate from the old installation. Read `START_HERE.md`, then double-click `RUN_BTCUSD.bat`.
3. Windows, Python 3.11 or 3.12 with the Python launcher, WebView2 Runtime and a running MT5 installation are prerequisites. Initial setup needs internet access for dependencies. The app is not an offline standalone EXE.
4. Verify the account, contract, current data and safeguards on a separate demo installation before use. Nothing was deployed. Synthetic tests do not establish trading performance or production safety.

## Validation and evidence

The local Linux run passed 2,942 Python regressions. Synthetic Chromium tests covered disconnected, missing-symbol, publication-not-ready, long-message, reconnect, dismiss and keyboard-focus states across eight viewport sizes. Existing browser and focused feature checks were rerun. Exact reports and reviewed synthetic previews are in `support/round35/`; earlier-round evidence is historical, not a certificate for this release. Run `python support/verify_integrity.py` to verify the shipped-file manifest.

**Limitations:** Native Windows/WebView2 and actual MT5 operation were not tested in this environment. No simulation or test suite guarantees error-free behavior. Follow the native acceptance guidance, preserve the original installation and start disarmed.
