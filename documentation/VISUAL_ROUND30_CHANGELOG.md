# Visual Round30 — radar clarity and narrow-window fixes

Complete source-based Windows app, not a patch or standalone/offline EXE.

## Observed and fixed
The radar navigation stayed pinned over scrolled content in small windows. It now scrolls away at 760px and below. The three filters used 243px at 690px despite fitting across one row; they now use 73px there. At 320px, candidate badges inherited a vertical 200px flex basis from their row layout and stretched; they now retain intrinsic height.

## Added local display feature
The watchlist shows its filtered/current candidate count and the active criteria. Clear filters resets Timeframe, Direction and Grade and returns focus to Timeframe. It changes only this view, does not request a scan, does not persist preferences and cannot authorize or alter execution. A filtered-empty view can show zero of an available total; unavailable/stale packets instead show counts unverified and keep candidates hidden. Source packets and candidate markup/order are preserved.

## Preserved
All Python, publication guards, execution/risk safeguards, workspace, Chart Studio, setup form, data schema and existing records. REAL/CONTEST execution remains blocked. No new analysis strategy or performance claim is introduced.

## Upgrade and local checks
Follow START_HERE.md and COMPLETE_PACKAGE_ROUND30.md. Back up the complete stopped installation, preserve consistent paper history and native safety journals/risk anchors, and retain unresolved broker intents. Do not run executing copies together or treat a new folder as a limit reset. Extraction does not migrate existing state. No new schema migration is introduced.

On a separate local DEMO installation, inspect the radar at 680px and native OS scaling, combine filters, clear with Enter/Space, verify focus returns to Timeframe and verify unavailable data never reappears just by clearing. Follow LOCAL_DEMO_ACCEPTANCE.md; native Windows/WebView2 and real MT5 behavior remain unverified here.
