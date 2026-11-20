## v3.9.58 — Calibration arithmetic and model-state audit

Posterior arithmetic is shared by fitting and model validation. Unsupported/non-finite aggregates and positive raw probabilities lost into zero reject, rather than validating false-zero models. Nonzero controls lost into zero during float conversion also reject. True zeros/ones, represented tiny probabilities intentionally rounded to six decimals and ordinary calibration behavior remain.

Refits now build and validate candidate bins before replacing instance state; row/generator/arithmetic/validation failures do not publish a partial candidate. Successful fits normalize supported priors. Malformed persisted model fields/bins raise typed ValueError; file I/O failures retain their types. Fitted-through metadata and downstream availability checks remain unchanged.

**Checks:** 1,841 tests passed, zero skips in source and fresh extraction; 30 new methods. Seed3958: 200 fit/evaluation comparisons, 100 persistence round-trips and 100 false-zero model rejections supported by a decimal oracle; zero mismatches. Compilation, five frontend syntax bundles, 396-file manifest, ZIP and external SHA-256 verified. See `V3.9.58_CALIBRATION_STATE_AUDIT.md`.

**Upgrade/limits:** stop processes and back up runtime state. Investigate rejected model evidence; do not replace invalid values with invented zero. No default priors/strategy/risk changes, schema migration, automatic broker execution or regenerated DOCX. Other SQLite warnings and native Windows/MT5 missing-interval recovery remain open; broker-demo acceptance precedes enhancements.

