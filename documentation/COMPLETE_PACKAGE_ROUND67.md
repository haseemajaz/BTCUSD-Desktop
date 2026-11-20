# Round 67 — final journal boundary and clearer setup

This complete package builds on Round 66 (base v3.9.102-btc). Earlier round documentation is historical; start with `START_HERE.md` and use the current state-preservation instructions.

## Technical investigation

Daily trade count and reserved risk rely on the execution journal. Round 66 checked that previously observed event identities and risks had not disappeared or changed, but an additional valid-looking same-day record could appear after a reservation and before the last journal check. In that interval, the final check could accept a different reservation set without reconsidering the daily total. An unresolved record on an earlier day could also appear after the prior account-wide check.

The final pre-send SQLite read transaction now requires the **same set of daily event identities and recorded risks** as the instance observed immediately after reservation. Any added, removed or risk-changed same-day reservation blocks the submission, even if it appears to fit within the budget. In that same snapshot, the newly reserved intent must be the **only unresolved intent for that account across all days**. The earlier clear and reserve gates also treat an invalid NULL status as unresolved. These are conservative stop conditions, not a new automatic repair or risk-limit increase. If a check fails before `order_send`, the application attempts to mark its reservation `NOT_SENT`; a storage fault can prevent that update and then the uncertain record must be preserved and reviewed. No journal schema or user-configured limit changed.

### Boundaries and limitations

The check is process-local and point-in-time, not an atomic broker transaction or a lock against future changes. It cannot detect records already missing before first observation, changes to fields other than observed identities and risk of completed records, replacement with the same identity and risk, external/manual orders, or changes after the last snapshot. It cannot reconstruct lost history or prove no duplicate broker trade exists. Do not run other traders on the same contract or alter journal files while the app is running. Stop disables new entries but does not close existing positions. Preserve journal and matching risk records, and reconcile independently in MT5 after any warning. Never delete or reset records to clear a block.

## Visual change

The daily-limits disclosure now includes a visually distinct, keyboard-accessible **Before a demo submission** explanation. It names the local pre-send check and explicitly says missing records cannot be restored and broker review is still needed. It is informational, not live account status, a review acknowledgement or a trading control. Existing inputs, defaults, review checkbox and bridge payload are unchanged.

## Upgrade and validation

Stop the old app, check MT5 orders and positions independently, and back up the complete stopped installation before extracting this ZIP into a separate writable directory. State is not automatically migrated. Preserve a consistent copy of paper history, the execution journal and corresponding risk data as explained in `START_HERE.md` and `PAPER_AND_RECOVERY.md`.

See `support/round67/README.md` for synthetic tests and reproduction. Native Windows, WebView2, MT5, live market data and actual broker orders were not tested here. This release is not a safety, profitability or broker-behavior guarantee; perform the separate demo acceptance checks before any use.
