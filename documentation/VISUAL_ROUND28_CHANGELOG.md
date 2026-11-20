# Visual Round 28 — paper-history controls

Complete source-based app, not a patch. Backend identity: v3.9.102-btc.

## Focus
The Round27 toolbar allowed export to wrap alone at intermediate widths and cramped the selector at 320px. This update groups the existing filter and actions, gives them explicit responsive rows, and adds concise scope explanations. It prioritizes readable labels and predictable alignment over reducing every panel's height.

## Unchanged
Workspace JavaScript, all Python application code, Chart Studio, demo execution popup, DEMO-only restrictions, trade/risk logic, local monitoring, history schema, data validation and export payload. No new broker feature, recommendation, analytics model or automatic migration is introduced.

## Review locally
Resize the workspace to 680px and inspect Paper history: Outcome appears above a single row of three actions. At 390px, pause is full width and refresh/export are paired. At 320px, all three actions stack. Check all outcomes, pause/resume, manual refresh, and disabled export during unavailable or stale history. Pausing is not a trading stop. See LOCAL_DEMO_ACCEPTANCE.md for native platform checks.

## Upgrade and rollback
Use START_HERE.md and COMPLETE_PACKAGE_ROUND28.md. Stop the old app, back up the whole installation, retain consistent paper history and native safety state, and never run executing copies together. Preserve unresolved broker-intent records. No new schema migration is introduced. A new folder does not migrate or reset your records. Rollback requires reconciliation and state-preservation review, not deleting journals.
