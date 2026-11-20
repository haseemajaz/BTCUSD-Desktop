# v3.9.19-btc — Research execution and evidence-integrity maintenance

- Use executable bid/ask surfaces for research stops/targets; avoid double exit spread adjustment.
- Cap favorable target gaps; retain observed adverse stop gaps and explicit slippage.
- Abort an affected research run on missing/invalid post-entry spread rather than deleting the position.
- Enforce calibration presence, aware availability cutoff, and valid sample support.
- Reject out-of-domain scores and wrong-side original levels before reanchoring.
- Preserve CSV order, require explicit timezone instants, reject duplicate frames/headers, and enforce single-frame news gating.
- Order timestamped outcomes by exit-bar stamp; separate breakeven from negative loss metrics.
- Fail closed on derived cash/R/aggregate/bootstrap overflow and invalid published geometry.
- Protect reserved audit metadata; verify chain snapshots and refuse corrupt or known-head-reset appends.
- Link new paper admissions to decision hashes; reject orphan/blocked/unverified demo outcomes.
- Validate drift rows before minimum-sample gates.
- Add 47 regression methods: 349 tests passed, no skips, on Linux with Flask installed.
- Add reproducible synthetic execution-surface parity testing; no strategy feature, automatic order path, or historical-record rewriting.

Remaining Windows/MT5, net-cash, authenticity, and large-audit-history performance gates are documented in `V3.9.19_RESEARCH_LINEAGE_AUDIT.md`.
