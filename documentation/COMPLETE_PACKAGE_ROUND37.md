# Complete package: Visual Round 37

This is the complete source-based Windows application, not a patch or standalone executable. It builds on `BTCUSD_Desktop_v3.9.102-btc_Visual_Round36_FULL.zip` (SHA-256 `0392c982fabc1f4d0c5e0a97b35fb68182822d12dd99d8840ac2659f26b0e7bd`). Previous enhancements and the original launcher, engine, documentation and support materials are included.

## What's improved

- The Advanced analysis side panel's Setups, Backtest, Active and History tabs have a consistent two-column layout, readable selection and focus states, and at least 44-pixel targets. They are native buttons with accessible tab/panel associations. Arrow keys move between tabs; Home/End go to the first/last tab. Enter and Space activate a focused tab.
- The setup expiry control and H1→M5 confirmation button no longer clip in narrow panels. The range has an associated label, a larger target and a visible keyboard focus indicator. These are existing setup filters; their defaults and filtering behavior have not been changed.
- The only application source file changed from Round 36 is `application/engine/dashboard.html`; changes are limited to the panel tab markup/selection handling and setup-control presentation/label. No backend, execution safeguards, numeric thresholds, or trading code were intentionally modified. The exact prior dashboard and diff are in `support/round37/`.

## Installation and safe upgrade

Extract the whole archive to a new writable local folder and read `documentation/START_HERE.md`. Run `RUN_BTCUSD.bat` on supported Windows. You need Python 3.11 or 3.12, Microsoft Edge WebView2 Runtime, and a running, signed-in MetaTrader 5 desktop. First-time dependency installation requires internet access. This is not an offline standalone EXE.

Before upgrading, stop the application, back up your existing installation and runtime data, including history and safety/execution journals. User data are not automatically migrated into this package. Follow the existing backup and recovery instructions in `START_HERE.md` and the prior package guides. Do not overwrite or reset an existing installation without a verified backup.

## Validation limits

Synthetic browser tests and offline Python regression tests were run on Linux. A full 2,942-test Python run passed on rerun; the first full run had one failure in a legacy resolution diagnostic test, which then passed independently and in the full rerun. The cause of the first failure was not established. Detailed logs and test evidence are in `support/round37/`. Visual checks use synthetic data, not trading recommendations. Native Windows, WebView2, broker connectivity and MT5 acceptance have not been tested here. Test on a separate copy and complete the supplied acceptance checklist before relying on the software.
