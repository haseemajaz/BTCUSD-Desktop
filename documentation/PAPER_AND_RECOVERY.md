# Paper simulation and background recovery

## Two separate modes

1. Automatic paper: starts with the app and waits for fresh qualified closed-candle analysis. It records local simulated trades only. It never calls order_send. No broker password, native trading permission or typed phrase is requested for this mode.
2. MT5 demo execution: the existing guarded executor remains manually configured through the native MT5 Demo Trader menu, disarmed on app startup and restricted to DEMO accounts. REAL and CONTEST are not enabled. No real-money order was placed or tested.

## Paper accounting

SQLite database: application/engine/data/paper-auto.sqlite3. Tables paper_trades, paper_quotes and paper_events persist entries, last observed quote times, outcomes and entry/outcome events. All trades are retained; history is paginated. Only one OPEN simulation per exact symbol is allowed. An event cannot reopen after completion or restart. There is no automatic compaction or deletion.

Entries require current completed publication, a quote no older than 5 seconds, an unconflicted final BUY/SELL vote from at least two groups, an A/B signal with score at least 72 and a fresh qualified entry window. These are ranking rules, not success probabilities. A BUY enters at ask and observes bid for exit; SELL is the reverse. A sampled target uses the target price; sampled stop exits use the observed exit-side quote and can lose more than 1R. Return is expressed in R, not money or broker account profit. No lots, fees, swaps or liquidity fill model is claimed.

Quotes come from completed scanner cycles (normally 8s, analysis latency can vary). Same/older quote timestamps are ignored within the same quote-source identity. Login, exact broker server, account currency and exact symbol are persisted as that identity. A source switch resolves an existing OPEN trade as INCONCLUSIVE, even when the new source reports the same timestamp. Missing account identity pauses processing; it cannot resolve a trade. Completed legacy records are preserved; legacy OPEN records without provenance become INCONCLUSIVE at the next fresh matching-symbol quote. This is not tick-replay/backtesting: a touch and reversal between samples can be missed. No broker ticks are downloaded for paper-history reconstruction. A gap over 30s, including a long restart, makes the prior OPEN simulation INCONCLUSIVE at the next fresh quote for the same exact symbol. Unknown outcomes have no invented exit price or R result, and never count as a win/loss. If that symbol never returns, its record remains OPEN rather than being fabricated closed. Existing research/legacy setup histories remain separate.

## Connection and display

The screenshots alone cannot identify a native terminal failure. A code defect was found and reproduced with doubles: terminal_info existing was treated as a connected server even if its connected flag was false. Data reads now require connected is True. A status probe observes transport without initialize/shutdown. Keeping a valid IPC lease during a broker outage avoids treating every transient outage as a new installation/terminal initialization.

The background scanner still owns reconnection; the page never restarts the native connection. Initial unsuccessful connection attempts wait 5, 10, 20, then 30 seconds, using a cooperative stop event. A verified disconnected broker keeps its native IPC lease; repeated failed reads no longer force a disconnect every five failures. Missing terminal metadata is still repaired by the feed. Connected-but-stale or unknown transport failures retain the existing repeated-failure native recovery. Recoverable exceptions while obtaining a startup/reinitialization lease are retried with the same bounded waits instead of permanently killing the scanner. A native shutdown/cleanup failure is not silently ignored. Native calls themselves may block and cannot be interrupted atomically. There is no guarantee of uninterrupted market data.

A completed scan is copied into a separate display-only snapshot. Cached chart/price timestamps and a stale label remain visible during BUILDING, feed outages and app-request failures. The last completed snapshot is saved at most once per minute. No cache is loaded into the execution-publication state. Current signals and entry permissions still fail closed. A changed timeframe never relabels another timeframe's bars.

## If connection still fails locally

Use a DEMO terminal for acceptance. Confirm terminal open/login, broker server available, exact contract present in Market Watch, history downloaded and a changing quote. Distinguish MT5 connected/analysis delayed from missing native library, stale quote, unavailable history, worker failure and app HTTP failure. Do not disable security requirements, delete safety state or run multiple trading copies.

Retain .runtime/logs/desktop.log, session.log and launch.log, plus the on-screen status/error and MT5 terminal Journal messages. These are needed to diagnose remaining machine-specific faults; screenshots do not substitute for them. Do not share broker passwords or private account credentials. Windows Python 3.11/3.12, WebView2 and native MT5 acceptance remains outstanding.

## Safe upgrade/backup

Close both installs before consistent backup. Preserve .runtime/trading/ and matching demo-risk anchors per START_HERE.md; the native journal schema is unchanged. Starting v3.9.92 creates a new paper model with no fabricated prior trades. For later upgrades, preserve paper-auto.sqlite3 (including a consistent SQLite backup if sidecars are present) and optionally last-good-workspace.json. Do not overwrite a running installation or copy virtual environments/locks. Paper storage has no funded-account authority.


## History and cache status in v3.9.93

Rows, totals, R aggregate, recent events and an optional selected off-page trade are read in one SQLite transaction. The selected record refreshes even after newer records push it outside the current page. History paging disables overlapping actions, and commits its cursor only after a successful response. On a failed read, the previous page remains and is explicitly marked retained/unverified. The history update timestamp describes the read of saved records, not a claim that an OPEN trade has fresh market quotes.

Display-cache read/write errors are reported independently in the workspace. A missing first-launch cache is normal, not a storage failure. A later successful cache write clears a prior write error. Neither paper nor display storage can authorize native execution. Stop and back up before the additive paper schema migration; see START_HERE.md for rollback limitations.


## v3.9.94: fail visibly, retain valid state

- PaperBook initializes once per configured data path in the app, with guarded concurrent access and retry after initialization failure. Each operation still owns/closes its own SQLite connection; no shared connection is used across HTTP/worker threads.
- Only initialization may create the database. Later reads/writes use SQLite `mode=rw`; a missing established database raises a fault instead of silently recreating empty history. This does not detect deletion across a new application start, restore lost data, authenticate storage against tampering, or repair corrupt files.
- Paper processing repeats publication/quote validation after acquiring the write transaction, using the current clock. Signal expiry is evaluated at that refreshed time. Database-wait time cannot preserve an already-expired entry opportunity.
- Requested history rows, an explicitly selected off-page row and open records being processed receive logical validation. Unknown statuses, impossible side/level geometry, inconsistent or non-finite R, invalid timestamps and damaged quote order fail visibly. No automatic repair is made. Aggregates must be finite. This is not a full forensic scan of every off-page record on each poll.
- Invalid processing rolls back its transaction, including quote-cursor writes. Storage faults are not broker connection faults.
- The UI validates complete candidate history and workspace data before replacing the prior good state. Invalid rows, invalid candle arrays, missing fresh displays and nonboolean service/armed flags become unverified state rather than partial success. History paging still commits only after success.
- Native execution-status polls do not overlap. A response ages from request start; after 10 seconds its badge becomes unavailable. This changes only the display, not the broker executor, and cannot assert that an in-flight order or armed native session stopped.
- Service health separates HTTP reachability, MT5 transport, analysis currency and saved-history readability. A successful history read is not market freshness or profitability verification. The history timestamp tells you when the records were read.
- Compact desktop metrics, outcome badges, selected-record highlighting, keyboard focus/skip link and narrow history cards improve inspection. No trading strategy or performance claim is added.


## v3.9.95 adjacent recovery safeguards

- Persisted workspace JSON is validated before being placed in the in-memory display cache: explicit aware quote/candle timestamps, positive finite prices, known timeframe names, bounded arrays, increasing candle times and valid OHLC geometry. A rejected file is not retained and can be retried after a consistent repair. A valid display cache remains separate from publication/entry state. This is structural validation, not authenticated provenance, market accuracy or a new backup/repair system.
- A paper processing/storage fault is not cleared just because the next scan is absent, blocked or rejected. A completed successful processing transaction can clear it. No-data cycles do not test storage recovery and do not claim it.
- A record's last quote must not precede its opening; a closed record's close must equal its last processed quote and not precede opening. WIN exit must equal the sampled target; LOSS exit must reach/pass the stop in the adverse direction. Price-derived R/sign checks remain. Updated candidate records are checked before writing too, including a source switch with an earlier timestamp. Failure rolls back all transaction changes. No automatic chronology or outcome repair is made.
- UI outcome/return pairs, supported trade timeframe names and explicit-offset timestamps are checked. Workspace transport/service labels become unverified when their response receipt expires. Selected-record read verification is visible beside the detail itself; a successful saved record read is not a live fill or fresh market quote.
- Legacy dashboard status polling now uses strict booleans, one request at a time, a 7-second request abort and 10-second response-age expiry. Labels/reasons are text, never HTML. No new broker-control endpoint or trading behavior is added.
- At tablet/narrow widths, labelled history cards avoid losing Inspect/Return offscreen. Missing timeframe notes are specific, and chart markers choose the closest displayed bar (earlier bar on an exact tie). These remain display markers, not tick-level execution evidence.


## v3.9.96: full-record integrity and outcome review

This supersedes the older “requested/selected rows only” scope above. Every contributing paper trade is logically validated on each history read in the same SQLite snapshot. No automatic repair, deletion or tamper-proof guarantee is provided. Outcome filtering keeps global counters and only changes matching rows/page count. Filters use exact allowed statuses; rejected filters do not become SQL expressions. This linear scan can cost more on a very large/slow journal; timed-out reads stay unverified.

Save page · JSON is a user-triggered snapshot of up to 20 displayed verified records, not a database backup, import file, broker report or performance evidence. It omits broker identity/context/raw events but still contains trade details. It is unavailable for busy, failed, expired or empty history. Native WebView2 save behavior must be checked locally. The saved-history health expires after 15 seconds, matching the selected-record read status. Market/execution freshness remains separate.


## v3.9.97: display retention and troubleshooting

Before replacing the retained chart, the scanner validates the newly built display packet, matching terminal chart symbol and final publication readiness. Invalid candidates retain the old display; structural/source failures surface a cache warning. This check is bounded, not atomic against later state changes, cryptographic provenance or execution authorization. Disk-write faults can leave an older persisted snapshot and must remain visible.

Transport observation now distinguishes connected, disconnected and unknown. Startup or failed observation is unverified. Analysis freshness and saved-history readability remain separate. Connection details offers a read-only allowlisted snapshot with Copy status report and manual selection fallback. It excludes account/raw error/context/path fields; inspect before sharing. Focus stops report text refresh until blur. The report has no reconnect/trading authority. Native clipboard/WebView2 behavior still requires local acceptance. No schema migration, journal deletion, strategy or native execution changes.


## v3.9.98: review pause and metadata integrity

Every contributing paper record now requires a supported timeframe and exact positive browser-safe ID. Malformed off-page/filtered-out metadata fails the history read; an invalid existing open row also rolls back local quote/outcome processing. No automatic repair, record deletion or schema migration is introduced. Preserve backups/logs for review.

Pause auto-refresh only controls this window's automatic history reads. It does not stop paper processing, charts, broker execution or positions. Manual refresh and explicit filters still work. In-flight automatic results/errors are discarded across pause/resume transitions; pending requests may remain busy until the normal timeout. Receipt aging includes request wait and uses the existing 15-second limit. Unchanged polls preserve focused inspect nodes; changed pages restore only the same trade's button or the history region, not a different ID. Pause is not a persisted preference.
