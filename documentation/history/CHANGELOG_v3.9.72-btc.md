# v3.9.72-btc

- Explicit unavailable/malformed top-level readiness now overrides timestamp eligibility, including historical-role age exemption.
- Current-analysis API export refuses ineligible snapshots and reports the actual reason.
- Direct diagnostic text exports retain content with a prominent UNAVAILABLE/no-current-signal banner.
- Normalize non-object direct renderer errors to schema ValueError; existing file-root protection retained.
- Preserve legacy omitted-ready and literal-true eligibility/text behavior.
- 22 new methods; 2,206 total tests; 200 controlled threaded publications; 500 freshness and 200 text comparisons.

See V3.9.72_EVIDENCE_READINESS_AUDIT.md. No native Windows/MT5 recovery, atomic publication, full schema, bug-free or profitability certification.
