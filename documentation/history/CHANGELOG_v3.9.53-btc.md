## v3.9.53 — Context object boundary audit

BitcoinContext and OptionsContext now normalize optional metrics at construction using the shared scalar parser and feed-domain constraints. Invalid metrics remain unavailable, not zero; invalid timestamps and non-text source identities reject. Timestamps normalize to UTC. Direct infinite/boolean funding and infinite CME bounds can no longer originate context signals, and invalid options ranges cannot affect options scoring through these objects. Feed constraints now live at the object boundary; valid signed metrics and zero endpoints remain supported.

**Checks:** 1,672 tests passed, zero skips in source and fresh extraction; 29 new methods. Seed3953: 2,000 valid record pairs, 200 feed/constructor pairs, 100 detector pairs; zero mismatches. Python compilation, five frontend syntax bundles, 376-file manifest, ZIP and SHA-256 checks passed. See `V3.9.53_CONTEXT_OBJECT_AUDIT.md`.

**Limits/upgrade:** stop processes and back up runtime state. No strategy/default risk changes, schema migration, automatic execution or regenerated DOCX. This validates record construction, not freshness/provenance of arbitrary direct context, all duck-typed callers or raw detector OHLC. Native Windows/MT5 and the previous missing-interval/reconnect case remain unverified. Broker demo integration remains a release prerequisite before enhancements.

