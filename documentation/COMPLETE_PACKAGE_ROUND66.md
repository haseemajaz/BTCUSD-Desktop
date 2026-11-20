# Round 66 — observed reservation continuity

This is the full merged Round 65 package with the changes below, still based on v3.9.102-btc. Earlier notes and test evidence remain historical. Start with `START_HERE.md` and follow the state-preservation instructions.

## Technical investigation

The daily demo cap counts both the number and risk of stored reservations, including records later marked `DONE` or `NOT_SENT`. Round 65 protected an observed daily anchor, but a previously observed reservation could be removed or its risk changed while the journal object was running; the next calculation could then use a smaller history.

The journal now retains a **process-local snapshot of observed event identities and reserved risks** for each account/UTC day. The daily check and reservation transaction refuse to proceed if a previously observed event is missing or its recorded risk differs. The final pre-send verification rechecks the snapshot along with the reserved intent and daily anchor in one SQLite read transaction. The check allows normal status transitions and additional valid reservations. If it detects inconsistency after reserving a new event, it blocks the send; where storage remains writable the new event is recorded `NOT_SENT` and remains charged.

The app has a hard maximum of 10 new reservations per UTC day. The new check treats more than 10 rows, blank event identities and non-positive or non-finite stored risks as a journal fault, rather than treating those rows as trustworthy. Any legacy or externally edited data that violates these rules now requires review. No database schema is changed, and there is no automatic repair or deletion. A failed transaction can conservatively leave process-local observations that cause later checks to block; retain the journal and investigate rather than bypassing the warning.

### Important limits

This is **not** an audit trail, a cryptographic integrity check or broker reconciliation. The snapshot is in memory for one `Journal` instance only. It cannot know that an event was deleted before that instance first observed it; it cannot detect removal and replacement with the same event identity and risk, changes to other fields, external trades, or changes after the last check. It cannot prevent loss of all safety state before a fresh start. The application still must not be run alongside another trader on the same contract. Stop does not close broker positions. Preserve the execution journal, matching risk anchors, backups and MT5 history if anything is uncertain.

## Visual design

The demo setup’s **How daily limits are calculated** disclosure now has a dedicated **Preserve records** card. The cards form a two-column layout in wider windows and a single column in narrow ones. The card explains retaining the execution journal and risk data and reconciling with MT5 rather than resetting a warning. The disclosure remains read-only; it does not acknowledge review, query or edit a file, or trigger a broker action. The example remains illustrative, not live account status.

## Validation and upgrade

See `support/round66/README.md` for synthetic tests and reproduction. This work was not tested with native Windows, WebView2, MT5, a real account, market data or broker orders, and is not a safety or profitability guarantee. Follow `LOCAL_DEMO_ACCEPTANCE.md` on a separate demo account.

Stop the old app, independently check MT5 orders and positions and back up the complete stopped installation. Extract this ZIP to a separate writable folder. State is not automatically migrated. Preserve consistent paper history, the execution journal and matching daily-risk anchors under `START_HERE.md` and `PAPER_AND_RECOVERY.md`. Do not reset or delete safety records to bypass a block.
