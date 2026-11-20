# Visual Round29 — demo setup refinement

This is the complete source-based app, not a patch or compiled offline EXE.

## Observed and fixed
At 690px, the two daily-limit inputs were 24px apart vertically because one label wrapped. Shared grid rows now align paired fields without clipping labels; single-column mobile forms remain intact. The review checkbox now has a full-row keyboard-focus outline and a checked background/border while keeping the real checkbox. Setup menu references now match the native MT5 Demo Trader menu, including the success message. Account text spacing is slightly more open.

## Unchanged
All Python, workspace and Chart Studio files. Numeric input defaults, ranges, required fields, account identity binding, native bridge calls, rejection/pending/success logic, execution/risk gates, paper monitoring, storage schema and migration behavior. Only setup CSS and displayed menu wording changed. No new trading capability or automatic arm is added.

## Upgrade and local checks
Read START_HERE.md and COMPLETE_PACKAGE_ROUND29.md. Back up the whole stopped installation and preserve consistent paper history, native journals, risk anchors and unresolved broker intents. Extraction does not migrate records or justify resetting daily limits. Do not run executing copies together. No new schema migration is introduced.

On Windows, verify numeric controls at native scaling, Tab/Shift+Tab focus, required review, disabled pending/committed settings, native menu names and Stop behavior on a separate DEMO installation. Follow LOCAL_DEMO_ACCEPTANCE.md. Synthetic tests do not certify WebView2, MT5 recovery/fills, OS scaling or profitability.
