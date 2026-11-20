# Round 63 — execution-boundary hardening and workspace guide

This is the complete merged v3.9.102-btc package with Round 63 changes, continuing from Round 62. See `START_HERE.md` for setup, state preservation and safe operation. Previous notes and test claims are historical; the verification below applies to this round.

## Technical findings and changes

### Required calendar at the demo gate

Previously the demo trader checked that the calendar was a file, then called a loader that intentionally treated a missing file as an empty research calendar. If the file disappeared between those operations, the demo check could interpret it as having no blocking events. The demo gate now requests a required direct open; missing files fail closed. The optional research-loader behavior remains unchanged. Malformed or unreadable files still fail rather than being treated as a reviewed calendar.

The application reads a snapshot of the file during each check. This does not guarantee that the calendar is complete, correct, unchanged immediately after a read, or populated from a live news service. A header-only calendar still means no events recorded, not that no events exist. Review it manually as described in `START_HERE.md`.

### Journal disappearance during execution

Previously each SQLite connection could create a missing journal file. After initialization, journal connections now require an existing database (`mode=rw`); a missing file produces an error instead of creating an empty journal. Before submission, the trader also re-reads the reserved intent and checks its day, risk, status and exact serialized request. A missing or changed reservation prevents that send. The check runs before the final elapsed-time and quote checks, so a slow database read cannot extend the execution lease.

These are point-in-time checks, not an atomic lock against external deletion, replacement or tampering after the check. On a fresh process, an absent journal may still be initialized; the software cannot distinguish a genuinely new installation from lost safety state. A copied/replaced journal can also have missing historical records that a row-level check cannot prove. Do not move or edit files while running, run concurrent traders, or use a fresh folder to bypass unresolved intents or daily caps. If the journal disappears or cannot record an outcome, stop, retain the installation and backups, and reconcile with MT5. Do not assume that disarming closes broker positions.

### Integrity-check scope

The legacy offline integrity command checks the engine manifest, two research databases, selected runtime JSON and the audit chain. It does not check the demo execution journal or paper database, and absent optional databases are skipped. Its success message previously suggested all installation/runtime records were consistent. The command now labels skipped checks and states its limited scope. A pass is not evidence of valid trading state, an exhaustive scan, or successful broker reconciliation. It has not been converted into a backup or repair tool.

### Workspace design

The collapsible **Safety & data guide** brings together freshness, paper-versus-demo distinctions, and the actual native Stop action. It is keyboard operable, stacks at narrow widths and offers local chart/history links. It makes no data request and cannot change execution. It does not replace connection status, the manual news review, or checking MT5 directly.

## Validation

- Synthetic and offline tests only; test files, counts and instructions are in `support/round63/`. Existing Round 62 window-filter tests also passed.
- No indicator formulas, trading strategies, paper model, schemas, UI endpoints, or existing limits were intentionally changed. The journal recheck adds disk work on the submission path and can conservatively block if a check exceeds the existing two-second lease.
- No actual Windows, WebView2, MT5, market feed or broker order was tested. Complete `LOCAL_DEMO_ACCEPTANCE.md` on a separate demo account before relying on the application. This is not a guarantee of profitability, execution safety or completeness.

## Upgrade

Stop the old application, independently check MT5 positions/orders and back up the entire stopped installation. Extract this ZIP into a separate writable directory. State does not automatically migrate. Preserve consistent paper history, execution journal and matching daily-risk anchors under the instructions in `START_HERE.md` and `PAPER_AND_RECOVERY.md`. No schema migration is introduced here. Never delete or reset unresolved intent records to get past a block. Review the news calendar and complete demo acceptance before arming.
