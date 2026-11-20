# Round 65 — daily-risk continuity and clearer setup

This is the full Round 64 merged package with the targeted changes below, still based on v3.9.102-btc. Earlier notes and evidence remain historical. Follow `START_HERE.md` and the upgrade precautions below.

## Technical investigation

### Missing daily anchor

The demo journal previously created a daily anchor whenever its account/day row was absent. If that row was removed while the process was running, or if surviving intent records proved the day had already been used, a later arm or scan could create a new anchor from current equity. That could change the daily budget rather than preserving the original first-arm equity.

The journal now refuses to recreate an anchor it has already observed during that journal object's lifetime. It also refuses to create a missing anchor when surviving intents for the same account and UTC day exist, including `DONE` and `NOT_SENT` records. Before reusing a previously observed anchor, it rejects a changed equity anchor or looser stored caps; valid tightening remains possible. Other accounts and new UTC days are not blocked by that check.

After a reservation, the final pre-send check now reads both the reserved intent and the daily anchor/limits in one SQLite read transaction and compares them with the state used for that attempt. If the anchor or limits have changed or disappeared, no order is sent. Where the journal is writable, the already-reserved intent becomes `NOT_SENT` and its reservation remains charged. The additional read runs before the existing final elapsed-time check, so excessive delay can conservatively block submission.

### Boundaries of this protection

This is not a broker-wide risk system or a complete tamper/loss detector. The process-local observations do not survive a restart. If an anchor and all evidence of prior intents are already missing at startup, the application cannot distinguish that loss from a genuinely new account/day. Missing intent rows, plausible replacement state, external trades and changes after the final snapshot can still evade detection. Do not run multiple traders, edit files while running, or treat a fresh folder as a reset. If state is missing or a safety check blocks, stop, preserve the complete journal and backups, and reconcile with MT5 before taking any action. Existing broker positions are not closed by Stop.

## Setup design

The **How daily limits are calculated** disclosure explains the first-arm UTC anchor, the larger-of-drawdown-or-reserved-risk rule, persistent trade count, and a clearly labelled illustrative calculation. It is read-only, keyboard accessible and stacks on narrow screens. Its example is not live account status. The revised field help no longer calls the two components a combined sum. No setup defaults, bridge calls, account confirmation or order rules were changed by the guide.

## Validation and upgrade

Synthetic tests and browser checks are summarized in `support/round65/README.md`; they cannot prove production trading safety or profitability. Windows, WebView2, MT5, real market data, broker orders and OS-level behavior were not tested. Use `LOCAL_DEMO_ACCEPTANCE.md` with a separate demo account.

Stop the old application, check MT5 orders and positions independently, and back up the complete stopped installation. Extract this ZIP into a separate writable folder. State is not automatically migrated: preserve consistent paper history, the execution journal and matching daily-risk anchors as described in `START_HERE.md` and `PAPER_AND_RECOVERY.md`. There is no schema migration. A newly detected inconsistency requires investigation, not deleting or resetting safety records.
