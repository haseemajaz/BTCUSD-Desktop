# BTCUSD Desktop v3.9.91 — corrective safety audit

DEMO-only offline regression candidate. No enhancements or strategy changes.

## Repairs
- Reserve new estimated stop risk against the remaining daily allowance after the greater of observed account drawdown or prior reserved risk. External losses can no longer be ignored just because the separate equity threshold has not yet been crossed. Own losses are not double-counted. Reservation equity must be finite and positive.
- Before marking a completed result DONE, verify the reviewed account identity, DEMO permissions and feed generation both before and after reading position protection. Changed/unavailable context or failed protection reads leave REVIEW, not DONE. An outcome-storage failure still leaves the durable intent unresolved. No automatic retry or closing is added.
- Harden publication authorization to pin the final vote as well as account/signals/cycle, and recheck the same current state and pinned fields at each guard callback. Unrelated diagnostic messages do not invalidate the vote.

## Preserved
One top-level RUN_BTCUSD.bat, native WebView2 app, scrollable navigation, risk/lot setup without a typed phrase, DEMO-only restrictions, exact SL/TP, persistent limits and no-retry safeguards. Journal schema is unchanged; retain stopped-install safety state per START_HERE.md.

## Validation
35 new synthetic-broker/publication regressions; see V3.9.91_DESKTOP_AUDIT.md and the evidence archive for complete clean-package results. Windows, WebView2 and native MT5 demo acceptance remains outstanding. No real orders were placed. Complete LOCAL_DEMO_ACCEPTANCE.md and triage failures before enhancements.
