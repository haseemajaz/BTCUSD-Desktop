# Round 68 — session-bound local news calendar

This is the complete Round 67 package plus the changes below, still based on v3.9.102-btc. Prior round notes are historical; read `START_HERE.md` for current use and preservation guidance.

## Technical investigation

The demo executor validates a local manually maintained news calendar, but previously it could accept a different valid file during the same armed session. For example, removing a future HIGH event after setup could silently remove that protection. The user’s checkbox is an acknowledgement, not proof that a file was reviewed or that the news is complete.

On arming, the executor reads a bounded byte snapshot, parses exactly those bytes using the existing strict calendar rules, and retains their SHA-256 fingerprint in memory. It rechecks the file at the end of setup, during execution, after reservation, and again after the final journal/native checks. A different fingerprint blocks the entry; during a running step the trader disarms. A failure after an intent is reserved attempts to mark it `NOT_SENT`, retaining its budget and deduplication record. A file larger than **1 MiB** is refused for demo execution. Every byte change, including formatting or line endings, requires stopping, reviewing and configuring a new session. Rewriting identical bytes does not count as a change.

The final read remains within the existing wall-clock and monotonic execution lease; a slow read cannot extend the allowed stale-price window. The reusable calendar parser now also accepts a text stream, while existing file-path and optional research behavior remain available. No trading limits or database schema were changed.

### Limits and safe workflow

- **Stop new entries before editing**, independently check MT5 orders/positions, review the file and current news, and configure a fresh demo session. Stop does not close existing positions; an already in-flight broker request can still complete.
- The fingerprint is a point-in-time check, not continuous monitoring, a file lock or a tamper-proof audit. It cannot detect changes reverted before the next read, changes after the last read, or show whether the user actually reviewed the snapshot. A change immediately before the initial snapshot may be treated as the reviewed version.
- There is no automatic news feed or verification of completeness, timeliness, currency-code spelling or correctness. A header-only file is not proof of no news. Continue independent news review.
- Preserve the stopped, consistent execution journal and risk data; do not run another trader on the same contract, or reset records to clear a block. The Round 67 limitations still apply.

## Visual improvement

The setup’s keyboard-operable local calendar guide now has a distinct caution panel explaining stop-before-editing, re-review and reconfiguration, the 1 MiB limit, and the fact that stop does not close positions. This is read-only guidance; opening it does not review the file, tick the checkbox, arm trading or query a broker.

## Validation and upgrade

Stop the old application, independently check MT5 and back up the complete stopped installation before extracting the ZIP into a separate writable folder. State is not automatically migrated. Preserve consistent paper history, the execution journal and matching daily-risk anchors as described in `START_HERE.md` and `PAPER_AND_RECOVERY.md`.

See `support/round68/README.md` for reproducible synthetic tests and limitations. Native Windows, WebView2, MT5, live market data and actual broker orders were not tested here. This is not a trading-safety, broker-behavior or profitability guarantee. Perform the separate demo acceptance checks before use.
