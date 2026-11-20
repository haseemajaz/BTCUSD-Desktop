# Complete package — Visual Round 34

This complete, source-based Windows desktop package builds on the verified full Round 33 archive, with all previous improvements included. Its underlying desktop version is v3.9.102-btc; this is not a standalone executable or a replacement for a v3.9.103 backend. The supplied Round 33 ZIP SHA-256 was `9dca7fa8cd5bca63fdd68a076b765c13d9433df5b00fd13b335cc8a41e4205f0`.

## This round

- Advanced analysis candlestick-chart timeframe buttons are grouped into regular rows; overlays have clear On/Off labels, more legible inactive states, and consistent touch targets. The layout adapts to narrow and desktop windows.
- Chart status is visible at narrow widths. A cached chart retains the explicit **CACHED / view only** label even after redraws, including toggling an overlay or resizing. This corrects a pre-existing display-label defect; it does not make cached data current.
- Only `application/engine/dashboard.html` and its associated engine manifest were changed in the application. The dashboard script changes only append a cached-status qualifier to the two existing chart-status strings. The trading backend, execution safeguards, market-data selection and chart calculations were not changed.

## Install and preserve state

1. Close the old app and MT5-related processes as appropriate; back up the entire existing installation, including paper history, news calendar, safety journal and runtime state, while the application is stopped. See `START_HERE.md` and `PAPER_AND_RECOVERY.md` before any upgrade. Do not overwrite or delete existing journals; state is not migrated automatically.
2. Extract the entire ZIP to a **new writable local folder**, not inside the old installation, and double-click `RUN_BTCUSD.bat`. Keep the package folders together. Read `START_HERE.md` first.
3. Requirements: Windows with Python 3.11 or 3.12 and the Python launcher, Microsoft WebView2 Runtime, and MT5 installed, running and signed into the intended account. First setup needs internet access to install dependencies. This is not an offline standalone EXE.
4. Verify account, contract, current data and safeguards on a separate demo installation before use. Nothing was deployed, and simulated checks do not establish trading performance or safety in production.

## Validation and evidence

The local Linux run passed 2,942 Python regression tests. Synthetic Chromium checks include nine chart viewport widths and cached/live/expired/unavailable statuses, toggle and keyboard checks, and before/after chart pixel and state comparisons. Prior feature and browser suites were also run; exact summaries and reviewed synthetic previews are in `support/round34/`. The previous-round artifacts in `support/` are historical, not a certificate for this version. Hashes are recorded in `support/MANIFEST_SHA256.txt` and the engine manifest; use `python support/verify_integrity.py` to verify the shipped files.

**Limitations:** The app was not run or accepted on native Windows/WebView2 or against a live MT5 terminal in this environment. No simulation or test run guarantees error-free behavior. Follow the included native acceptance guidance, preserve your original installation, and start disarmed.
