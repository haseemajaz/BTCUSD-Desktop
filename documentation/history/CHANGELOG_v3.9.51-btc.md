# v3.9.51-btc

## v3.9.51 — Research evidence-publication audit

The event/walk-forward and FIB/FVG research CLIs now reject output aliases of declared CSV inputs, additional timeframe files and requested news evidence before reading and again before publication. Stable normalized/symlink/existing hard-link aliases are checked through a shared guard; demo reporting uses the same guard and retains audit-lock protection. Guards do not create directories or files.

All CLI evidence/output paths now resolve consistently under the packaged project root; absolute paths remain supported and standalone library CSV loading still follows its caller's cwd. The event engine's configuration validator is shared with walk-forward research, so invalid controls or missing configured spread columns cannot bypass checks when no fold fits. Invalid base confidence cannot be silently repaired by a trial threshold. Valid no-fold research still returns an empty fold list, not proof of a completed evaluation.

**Checks:** 1,611 tests passed with zero skips in source and fresh extraction; 32 new methods, including real zero-trade/insufficient-sample CLI controls. Compatibility versus v3.9.50: 400 paired execution runs, 3,280 matching trade pairs and rejection counters, zero failures. Python compilation, five frontend syntax bundles, 368-file manifest, ZIP and external SHA-256 passed. See `V3.9.51_RESEARCH_PUBLICATION_AUDIT.md`.

**Upgrade:** stop processes and back up runtime state. Keep report outputs separate from evidence; use absolute paths for CSVs outside the installation directory. Relative CLI paths deliberately follow the installation root. No strategy/risk thresholds, schema migration, data repair, automatic trading or regenerated DOCX. Guards do not guarantee protection against hostile filesystem retargeting after the final check or atomic snapshots of multiple CSVs. Windows/MT5 and the prior missing-interval/reconnect case remain unverified.

