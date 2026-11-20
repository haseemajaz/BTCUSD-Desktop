# v3.9.47-btc

## v3.9.47 — Report publication and CSV boundary audit

The forward-demo report command now rejects output aliases of its audit JSONL, outcome CSV and audit lock sidecar before reading and again before publication. Normalized paths, symlinks and existing hard links are checked conservatively. This avoids replacing source evidence or the stable lock inode through a mistaken output argument.

Relative audit, outcomes and report paths now consistently use the packaged project root, including launch from another working directory. CSV parsing now rejects unterminated quoted fields and text after a closing quote; valid quoted commas, escaped quotes and multiline notes remain supported. Missing versus existing-empty audits are explicit through `audit_file_present`; missing input still does not prove a successful zero-signal observation window.

**Checks:** 1,483 tests passed with zero skips in source and fresh extraction; 24 new regression methods, including source preservation, alias and injected disk-error controls. Python compilation, five frontend syntax bundles, 352-file manifest, ZIP and SHA-256 verification passed. See `V3.9.47_REPORT_PUBLICATION_AUDIT.md`.

**Upgrade:** stop the scanner/server and back up runtime data. Use a separate report output path. No strategy/risk threshold change, schema migration, history repair, automatic trading or regenerated DOCX. Destination checks are not protection against hostile filesystem retargeting after the final check; audit/CSV are not an atomic pair. Windows/MT5 and the prior missing-interval/reconnect case remain unverified integration gates.

