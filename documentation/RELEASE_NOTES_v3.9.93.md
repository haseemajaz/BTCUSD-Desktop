# BTCUSD Desktop v3.9.93 — targeted recovery and paper-history fixes

- Retain the native MT5 lease during verified broker disconnections instead of forcing shutdown every five failed quote reads.
- Retry recoverable startup/reinitialization connection exceptions in the backend, with bounded cooperative waits; no cached chart authorizes trading.
- Bind new paper entries/outcomes to login, server, currency and exact symbol. Changed or unknown legacy source continuity is INCONCLUSIVE, never fabricated profit/loss.
- Read history rows, totals, returns, events and a selected off-page trade from one SQLite snapshot.
- Refresh selected trades outside the current page, prevent overlapping pagination, retain the committed cursor on request failure, and label retained records explicitly.
- Surface display-cache failures independently and clear recovered write errors.

Automatic paper startup, durable local history, the single Windows launcher, native window, scrolling and no typed security phrase remain. Native demo execution remains opt-in and starts disarmed; REAL/CONTEST execution remains blocked. No real trades were placed. Windows/WebView2/native MT5 acceptance is still outstanding.

IMPORTANT: Stop and back up before upgrading. The additive paper schema migration preserves completed records; legacy OPEN records without source identity resolve INCONCLUSIVE on their next fresh quote. v3.9.92 must not write the migrated paper database. Retain all native execution journal/daily-risk state; see START_HERE.md.
