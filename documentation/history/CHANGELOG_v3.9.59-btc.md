## v3.9.59 — Research conversion integrity audit

Research controls and R records now reject nonzero Real values that disappear into zero during float conversion. A shared check covers event costs/sizing/thresholds, dynamic spreads, walk-forward thresholds, summary/bootstrap R, legacy Monte Carlo controls and signal-filter/MTF confidence. True zero, signed zero, supported subnormals and existing report rounding remain supported.

EventBacktester uses default configuration only for None; false-valued invalid objects no longer silently select defaults, and valid false-valued configurations are retained.

**Checks:** 1,878 tests passed, zero skips in source and fresh extraction; 37 new methods. Seed3959: 200 event, 100 summary, 100 bootstrap, 20 walk-forward and 20 legacy Monte Carlo comparisons; 100 underflow fixtures rejected at three boundaries each; zero mismatches. Compilation, five frontend syntax bundles, 400-file manifest, ZIP and external SHA-256 checked. See `V3.9.59_RESEARCH_CONVERSION_AUDIT.md`.

**Limits:** these are synthetic numeric-boundary defects, not proof of a common broker fault. Later float arithmetic and intentional rounding are not universally guarded. Native Windows/MT5 missing-interval recovery and other SQLite resource warnings remain open. No strategy/default risk changes, schema migration, automatic broker execution or regenerated DOCX. Stop processes and back up state before upgrade; broker-demo acceptance precedes enhancements.

