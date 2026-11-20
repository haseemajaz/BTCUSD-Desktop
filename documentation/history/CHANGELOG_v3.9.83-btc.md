# v3.9.83-btc

- Fail explicitly for runtime paths that are not directories and direct broken directory links.
- Use explicit runtime JSON enumeration; report access/disappearance/mid-enumeration faults instead of aborting or inferring successful emptiness.
- Distinguish broken links, obstructed parents and invalid database paths from genuinely absent optional databases; preserve read-only SQLite checking.
- Contain expected per-check filesystem/data failures so the integrity command reports all checks and exits nonzero instead of aborting during audit initialization.
- Add 30 regressions; retain every prior test/support file and all trading/risk/report logic unchanged.
- Native Windows/MT5 demo/shadow acceptance remains required before enhancements.
