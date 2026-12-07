# Required local Windows / MT5 demo acceptance

This checklist has **not** been completed in the Linux build environment. It is a gate before live execution is even considered. Use a disposable broker DEMO account, the minimum suitable demo limits, and independent MT5 supervision. No real money is needed.

## Installation and app shell

- [ ] Extract to a path with spaces and, separately, non-ASCII characters.
- [ ] Python 3.12 64-bit and Python Launcher detection work (3.11 is not supported — the pinned numpy/scipy ship no 3.11 wheels, Round 86).
- [ ] Cancel first-run dependency consent: no app/session starts.
- [ ] First accepted install writes only private environment/setup logs; next launch reuses it.
- [ ] With WebView2 present, one native app window opens; no Chrome/Edge tab opens.
- [ ] Theme toggle (Round 77/78 check): switch a view to light, close and reopen the app — the choice persists; open the trade-setup popup after switching — note whether the popup follows the saved theme or starts dark (WebView2 storage partitioning decides; record the observed behaviour).
- [ ] With WebView2 absent, the error is actionable, logs retained, server/workers stopped.
- [ ] A busy port 5000 does not affect startup (app uses an assigned private port).
- [ ] A second launch of this installation is refused without killing the first.
- [ ] Closing the main window stops owned server/scanner/executor cleanly and permits the next launch.
- [ ] Review `.runtime/logs` for exceptions and note Python, pywebview, WebView2 and MetaTrader5 versions.

## Account, symbol and popup

- [ ] Default is disarmed. No orders during analysis, install, popup preview or cancelled setup.
- [ ] REAL and CONTEST accounts are rejected. Do not test by placing any real order.
- [ ] Demo login/server/currency and exact BTCUSD suffix match the intended MT5 terminal.
- [ ] Account changes or disabled terminal/expert/Python trading permissions disarm/block.
- [ ] Configure/reconfigure displays the risk/lot popup; reopening creates a fresh confirmation.
- [ ] Invalid values, below-minimum volume, missing news calendar, unchecked review and wrong confirmation are rejected.
- [ ] Close during unfinished confirmation: automation does not remain armed.
- [ ] Close the popup after successful confirmation: session continues; native Stop and main-window close stop it.
- [ ] Broker supports FOK; otherwise the build clearly refuses execution rather than changing fill policies.

## Demo order acceptance — locally supervised only

- [ ] Maintain/review the UTC news calendar. Verify a test HIGH USD/BTC event blocks the intended window.
- [ ] Pre-arm, watchlist-only, stale, expired, disconnected and insufficient-evidence signals do not enter.
- [ ] A new qualified BUY and SELL after arming have correct executable side, exact symbol, risk-sized lots, SL, TP and magic/comment in MT5.
- [ ] Broker volume step/minimum, tick grid, stop/freeze level, margin and account-currency loss calculation are respected.
- [ ] No naked, duplicate or automatically retried order appears in broker order/deal history.
- [ ] Existing manual/demo positions or pending orders for the same exact symbol block new entries.
- [ ] Broker history and `.runtime/trading/demo-execution.sqlite3` agree for each intent/outcome. No unresolved INTENT/REVIEW is ignored.
- [ ] Uncertain submission/protection state stops entries and stays blocked across restart; reconcile rather than clearing files.
- [ ] Equity-loss, reserved-risk, trade-count, 4-hour and UTC-day controls behave as documented. Rearming does not reset the day's controls.
- [ ] Stop during an in-flight request has documented semantics: it waits; an already submitted trade may complete; no later submission follows.
- [ ] Main-window close disarms new entries but does not close existing MT5 positions; broker SL/TP remains independently visible.

Do not force dangerous broker/network fault scenarios on a funded account. Offline fault tests cover synthetic ambiguous responses, storage failures and races; native behavior can differ. Keep a dated acceptance record and terminal logs. Passing this checklist does not demonstrate profitability, eliminate trading risk, or enable live execution in this build.

## v3.9.89 UI and stop-race checks

- [ ] There is **no typed security/account phrase** field. Select numeric limits, tick the review checkbox, and press Start. The account shown must still match the connected demo account.
- [ ] In a small window and at Windows 125%/150% display scaling, all setup fields, Start, Cancel/Close and status can be reached by scrolling/keyboard.
- [ ] All four app sections are reachable using the persistent navigation. Chart studio analysis/indicator controls remain accessible below the chart in a narrow window; no drawer covers the page.
- [ ] An unavailable setup recovers using Refresh connection after MT5/scanner becomes healthy. Refresh is disabled after a successful single-use Start.
- [ ] Press STOP while an uncommitted setup is open. That old popup must not subsequently arm. Open a **fresh** setup to start again.
- [ ] Tighten daily caps, stop, and request larger caps again on the same UTC day: stored tighter limits still apply, including after restarting this release.
- [ ] Read NOT_SENT entries as retained risk/count reservations, not broker fills. Do not delete the journal to reclaim the budget.

These native checks are not marked complete by the offline release tests.


## v3.9.90 additional acceptance gates

- With both releases stopped, verify the execution journal and demo daily anchors are retained using START_HERE.md. Confirm tightened daily caps survive the upgrade; unresolved INTENT/REVIEW records must continue to block.
- Preview one demo server, then switch MT5 to another server using the same login if available. Start must reject the old preview. Refresh, re-review the new account, and use a fresh setup. No typing challenge is expected.
- Verify all limits and Refresh are non-editable while Start is pending and after success; Cancel/Close remains available. Rejections must unlock correction.
- Verify status and popup show effective persisted daily caps, not higher values requested during rearm.
- Observe broker metadata/risk/margin rejection messages using a demo account only. Never weaken broker precision/freshness checks merely to force a fill.
- Native timing and order fills remain unverified by offline doubles. Keep enhancements gated until this checklist is completed and failures are triaged.


## v3.9.91 additional acceptance gates

- [ ] On a disposable DEMO account, confirm external equity drawdown reduces remaining daily stop-risk allowance without resetting the first-arm anchor. Do not create avoidable losses solely for this test. Synthetic fixtures cover exact numeric boundaries.
- [ ] Confirm ambiguous post-send account/connection/protection observations leave REVIEW (or INTENT if durable outcome recording fails), disarm and block rearm/restart. Do not deliberately switch a funded account during a request. No automated reconciliation is provided.
- [ ] Verify the execution journal and risk anchors are retained from v3.9.88–v3.9.90 using START_HERE.md. The journal schema is unchanged.
- [ ] Preserve the no-typed-phrase setup, risk/lot controls, narrow-screen scrolling, native Stop, and one top-level launcher behavior.


## v3.9.92 paper, recovery and workspace acceptance

- [ ] New app window opens Workspace automatically; no browser tabs and only RUN_BTCUSD.bat at the top level.
- [ ] Paper service starts without native broker execution setup; fresh qualified demo signals create only local paper records, with no MT5 orders. Check MT5 independently.
- [ ] Paper WIN/LOSS/OPEN/INCONCLUSIVE records and entry/outcome events survive a clean app close/restart. No duplicate event opens. Inspect a record to see its chart levels; older records remain reachable using pagination.
- [ ] Long no-data interval/restart does not invent a WIN/LOSS: the next valid quote marks the prior simulation INCONCLUSIVE. Sub-30s gaps are still sampled rather than complete path evidence.
- [ ] Last good chart stays visible during refresh/outage and is labelled cached/view-only. Restart with display-only cache cannot authorize a paper or broker entry.
- [ ] Transport connected, analysis rebuilding/delayed, app HTTP unavailable and history storage unavailable are visibly different. A false terminal connected flag must not read an old native quote as live.
- [ ] Check 1440px, 900px and narrow 390px windows, keyboard focus, history pagination and scrolling. Tables may scroll inside their own region, never the whole page.
- [ ] MT5 demo execution remains disarmed at startup and requires risk/lot review. REAL/CONTEST remain blocked. No native order is sent merely by launching paper mode.
- [ ] If a native connection issue remains, retain app logs and MT5 Journal messages; do not infer its cause from a screenshot alone.


## Additional v3.9.93 acceptance (NOT completed here)

- [ ] With cached charts present, disconnect only the broker server for several minutes. Charts remain view-only; repeated failed reads do not repeatedly shut down the retained IPC lease. Restore the connection and confirm fresh publications resume.
- [ ] Start with the terminal unavailable or transient IPC errors; restore it without restarting the app and verify recovery. Close during retry and verify owned workers stop (a blocking native IPC call may delay shutdown).
- [ ] Switch a paper source between two test account/server identities on the same symbol. The previous OPEN paper record becomes INCONCLUSIVE with no R return, not WIN/LOSS from the new server price.
- [ ] On a backed-up copy of v3.9.92 paper history, verify completed records survive, legacy OPEN rows become INCONCLUSIVE at the next fresh matching quote, and repeated restarts do not duplicate events.
- [ ] Select a paper trade, then page away or let newer trades displace it; its displayed saved outcome still refreshes. During a history-read failure, old records remain visibly marked retained/unverified and paging does not advance.
- [ ] Use a disposable data directory to test an unwritable/corrupt chart cache. Its storage warning is distinct from MT5 connectivity and clears after a successful write. Never corrupt or remove actual execution safety state for testing.


## Additional v3.9.94 acceptance (native checks NOT completed here)

- [ ] Back up/retain the native execution journal, daily anchors and consistent paper database. From v3.9.93 no schema change is required. Verify prior history and tighter daily caps remain present after upgrade.
- [ ] On a disposable, nonexecuting copy ONLY, initialize paper storage, make it temporarily unavailable and verify history reports unavailable while old visible rows remain unverified. Do not test this by deleting actual trading/safety records. Stop and restore the consistent copy before further use.
- [ ] Distinguish App service, MT5 transport, Analysis and Saved history in the health strip. Connected transport without current analysis must not show fresh entry permission.
- [ ] Observe a native status outage/delay: the workspace must not indefinitely show an old armed/disarmed badge as verified. Native Status/Stop and MT5 remain authoritative; never infer disarm solely from a browser error.
- [ ] At 390px or equivalent Windows scaling, history becomes labelled cards with all fields and View available without sideways scrolling. At wider sizes the table remains internally scrollable where needed. Navigate by keyboard, including the skip link, focus ring, View and pagination.
- [ ] Check current, cached, empty, chart-cache error and unavailable-history states with real WebView2 scaling. Retained data is visibly reference-only/unverified; warnings do not erase it.
- [ ] Repeat clean close/restart, native demo arm/Stop, account/server review and MT5 order reconciliation checks above. No funded-account acceptance is covered, and passing tests is not an error-free certificate.


## Additional v3.9.95 acceptance (native checks NOT completed here)

- [ ] Verify stopped/consistent paper history, native execution journal and matching daily anchors survive upgrade. No schema change from v3.9.93/v3.9.94; older migrations/rollback warnings still apply.
- [ ] On a disposable nonexecuting copy, replace an invalid display-only JSON with a consistent valid snapshot and verify the app recovers its cached display without restart. Never modify actual paper/native safety databases as a workaround.
- [ ] Observe a real storage error followed by unavailable analysis on a test copy: no-data status must not falsely clear the storage error. Keep logs and verify recovery only after actual successful processing.
- [ ] Check the selected-record read-verification strip during history outages and after recovery. Retained WIN/LOSS/OPEN records do not imply currently verified outcomes or market freshness.
- [ ] At 900px/equivalent scaling history cards expose all fields and View without sideways scrolling; test 390px, keyboard focus and pagination too. Select an unavailable timeframe and verify both chart status/note name that timeframe without an old candle count.
- [ ] Check both Workspace and Advanced analysis read-only execution status under delay/outage. Expired status is unavailable, not confirmation of disarm. Verify native Status/Stop and MT5 independently; launching paper mode must not send orders.
- [ ] Continue the prior Windows 3.11/3.12, native WebView2, MT5 demo fill/protection, clean shutdown, persisted daily-cap and unresolved-intent acceptance checks. No live-money acceptance or error-free certificate is implied.


## Additional v3.9.96 acceptance (native checks NOT completed here)

- [ ] Back up/retain stopped consistent paper SQLite history, native execution journal and matching daily anchors; no schema change from v3.9.93–v3.9.95. Verify existing records/caps after upgrading.
- [ ] In the actual Windows/WebView2 window, filter each outcome; counters remain global and page count is matching-only. Failed history reads retain the old filter/page, visibly unverified. Verify keyboard focus and 390/900px-equivalent scaling.
- [ ] Click Save page · JSON in the native host. Verify a usable save/download flow, parsed JSON with displayed records only, scope/filter/UTC metadata and no broker context. If the host blocks downloads, record the failure and do not assume a file was saved. Never use this page snapshot as your database backup.
- [ ] After a history outage/expired receipt, both saved-history health and selected detail show retained/unverified status; download is disabled. Recovery re-enables it only after a valid read.
- [ ] On a disposable, nonexecuting backed-up copy only, verify malformed off-page paper rows make history unavailable. Never change actual trading/safety records to test or clear faults. Keep logs/consistent backups for review.
- [ ] Continue all prior native Windows Python 3.11/3.12, WebView2/MT5 DEMO startup, recovery, fill/protection, Status/Stop, clean shutdown and unresolved-intent/risk-state checks. No live-money acceptance or error-free certification is implied.


## Additional v3.9.97 acceptance (native checks NOT completed here)

- [ ] Upgrade to a new writable folder with stopped consistent paper database, native execution journal and matching daily-risk anchors preserved. Verify existing records and caps; do not delete journals to remove faults.
- [ ] In actual Windows/WebView2, open/collapse Connection details. Verify keyboard focus, readable wrapping, full safety line and accessible controls at narrow/large scaling. The report starts collapsed and leaves retained charts/history intact.
- [ ] Test Copy status report through actual native clipboard policy. Confirm success only when copied; if denied/unavailable, selected text and Ctrl+C/Command+C work without false success. Selection is stable during polling; blur resumes status updates. Review output before sharing and confirm no account identifiers/raw errors/paths.
- [ ] Observe startup/unavailable transport observation as unverified, confirmed disconnect as recovering, and a valid fresh scan as current. Transport/read receipts are not broker execution confirmation. Verify retained charts remain view-only during outages and no stale entry occurs.
- [ ] On disposable nonexecuting backed-up fixtures only, reject malformed/mismatched chart candidates without overwriting the prior display. Recover with a valid scan. Never corrupt an actual trading install to test faults.
- [ ] Continue all previous native startup, JSON-download, MT5 DEMO fill/protection, Status/Stop, clean shutdown/restart and unresolved-intent/risk-persistence checks. Native Windows Python 3.11/3.12 and real MT5 acceptance are outstanding. No live-money or error-free certification is implied.


## Additional v3.9.98 acceptance (native checks NOT completed here)

- [ ] Preserve stopped consistent paper SQLite history, native execution journals and matching daily-risk anchors before moving to a new writable folder. No schema migration; do not delete invalid records to bypass faults.
- [ ] In actual Windows/WebView2, keyboard-focus a history View button and observe unchanged polls; focus remains. If rows change, focus remains on the same trade if present, otherwise the history region, never another trade.
- [ ] Pause auto-refresh: visible notice/pressed state; automatic history updates stop, while chart/paper/native execution state remains independent. Manual refresh/filters still work. Resume/reload restores automatic reads. Check narrow/tablet/desktop scaling and keyboard accessibility.
- [ ] During paused review, receipt aging makes records unverified and disables JSON save at the existing limit. A new manual successful read can verify again temporarily. Pause never confirms worker/broker shutdown; use native Status/Stop and MT5 independently.
- [ ] With disposable synthetic nonexecuting fixtures only, check in-flight auto results/errors cannot replace the paused page. Confirm malformed hidden timeframe/ID metadata makes history unavailable; preserve actual trading journals untouched.
- [ ] Continue all prior Windows Python 3.11/3.12, native clipboard/JSON-download, startup/recovery, clean close/restart, MT5 DEMO fills/protection, Status/Stop and risk/unresolved-intent persistence checks. No native/live-money or error-free certification is implied.


## Round 64 additional acceptance on a disposable demo installation

- [ ] Before arming, review all calendar rows and confirm the accepted three-letter currency codes and HIGH/MEDIUM/LOW impacts. With a **test copy** of the calendar, confirm an invalid impact blocks arming; restore and re-review the real manually maintained file afterwards. Do not alter the active calendar while automation is armed.
- [ ] Open the calendar guide with keyboard and at the narrow native-window size. Confirm it performs no review or start action and that account and risk confirmation remain explicit.
- [ ] On a **separate test copy** of paper history, confirm an inconsistent closing quote is reported as unavailable; retain the original and never repair or delete real records merely to clear a warning. Synthetic tests cover both sides and outcomes.


## Round 65 additional acceptance

- [ ] In demo setup, open **How daily limits are calculated** by keyboard at a narrow window size. Confirm the example is visibly illustrative and that reading it does not acknowledge the news review or start trading.
- [ ] On an isolated disposable **test copy**, use the synthetic test suite to check missing and changed daily anchors. Do not edit the active execution journal to test this. Preserve any genuine inconsistent journal and obtain reconciliation; never delete safety state to bypass a block.
- [ ] Check that existing same-day limits and first-arm anchor remain correct after the documented stopped-backup upgrade. This release does not validate the completeness of a missing or substituted journal.


## Round 66 additional acceptance

- [ ] Review the **Preserve records** card by keyboard at narrow and wide native-window sizes. Confirm it neither changes the review checkbox nor starts trading.
- [ ] Use the supplied synthetic regression tests on a disposable copy to exercise removal and risk changes to an observed reservation. Do not alter an active journal to test this. Preserve actual inconsistent state and reconcile with MT5; do not delete records to clear a block.
- [ ] Confirm the stopped, consistent upgrade retains execution and risk state. The new checks cannot prove completeness of data already missing before startup.


## Round 67 additional acceptance

- [ ] On a disposable nonexecuting test copy only, run the Round 67 synthetic tests for new reservations and unresolved intents appearing after reservation. Do not alter an active journal to test faults; preserve genuine inconsistent records and reconcile with MT5.
- [ ] In actual Windows/WebView2, open the daily-limits guide by keyboard at narrow and wide sizes; confirm the final-check explanation is readable, the review checkbox remains unchanged and opening it sends no orders.
- [ ] Confirm stopped, consistent backups include both execution and risk state. These point-in-time checks do not recover missing records or replace broker review; do not trade alongside another trader on the same contract.


## Round 68 additional acceptance

- [ ] Stop new entries before changing the news calendar. On an isolated, disposable demo test copy only, exercise calendar changes after arming and confirm a detected change disarms without sending. Re-review current news and the calendar before configuring a new session. Never alter an active trading installation to test faults.
- [ ] Open the calendar guide by keyboard at narrow and wide native window sizes; confirm the stop/edit/review sequence, 1 MiB limit and stop-does-not-close-positions caveat are visible. Opening the guide must not tick the review checkbox or start trading.
- [ ] Test in actual Windows/WebView2 and MT5 DEMO before use. Remember a hash check is not a continuous monitor, evidence of human review, or an automatic current-news source. Retain stopped consistent journal and risk backups.
