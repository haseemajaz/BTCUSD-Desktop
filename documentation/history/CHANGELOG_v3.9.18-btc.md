# v3.9.18-btc — Paper-risk and process-safety maintenance

- Cap favorable live paper target gaps at planned reward; retain observed stop-gap losses.
- Persist terminal excursions, terminal check rows, and aware observation times.
- Validate close status/return signs and exit-price-derived R; reject stale observations.
- Include realized EXPIRED exits in weekly portfolio returns and loss cooldown while keeping WIN/LOSS edge summaries separate.
- Validate portfolio rows individually and normalize session/week boundaries to UTC.
- Preserve sizing risk precision; correct broker maximum-volume step alignment in both sizing paths.
- Reject malformed, boolean, non-finite, overflowing, and unsupported-precision sizing controls.
- Serialize cross-connection ledger updates and primary-scanner paper admission using SQLite write reservations; alert only after admission.
- Add cooperating-process file locks for daily equity anchors and audit chains; publish daily state atomically with strict JSON.
- Add 31 regression methods. 302 tests passed with Flask installed and no skips on Linux.
- No strategy feature additions, order execution, historical-ledger rewriting, or profitability claims.

Upgrade/deployment requirements and untested Windows/MT5 paths are documented in `V3.9.18_PAPER_RISK_PROCESS_AUDIT.md`.
