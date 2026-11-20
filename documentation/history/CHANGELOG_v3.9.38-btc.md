# v3.9.38-btc

## v3.9.38 — Legacy outcome evidence and chronology audit

The legacy resolver now validates OHLC history and only uses fully closed candles within entry/evaluation/expiry bounds. Firing must match a candle open: intrabar-entry extremes cannot establish whether a stop or target occurred before entry. Such setups fall back to valid retained executable bid/ask quotes, not midpoint-only prices. SELL candle resolution requires a valid fresh timestamped bid/ask spread proxy; an absent/invalid quote is not zero spread.

Retained ticks are bounded by evaluation and the 24-hour expiry deadline. Eligible observed exits are replayed before a late timeout check. Future firing times remain blocked pending, protecting against clock rollback; malformed stored setups are isolated. Outcome R is not prematurely rounded to zero, targets stay capped, stop gaps use observed executable prices, and processed-evidence counts stop at exit. SQL failures propagate instead of disappearing inside a feed fallback. Bounded evidence diagnostics are exposed by the web scanner.

**Checks:** 1,187 tests passed, no skips; 40 new methods. Actual controlled web cycle exposes resolver diagnostics. Source and fresh extraction reran the full suite. Execution stress: 600 paired runs / 1,413 matched trade pairs, zero invariant failures. Sizing: 2,000 cases, zero invariant failures. See `V3.9.38_LEGACY_RESOLUTION_AUDIT.md` and `BUILD_VALIDATION.md`.

**Behavior impact:** ordinary intrabar live entries generally cannot be resolved from OHLC alone. They may remain pending until valid sampled quotes establish an observed exit or expire at 0R after the existing 24-hour window. Missing evidence is not proof that neither level was hit. Existing completed outcomes are not rewritten; review older bar-based outcomes separately. The spread remains a constant current proxy, not historical ask reconstruction. No new strategy, automatic execution, schema migration or regenerated DOCX. Windows/MT5, real fills/costs, production load and holdout/demo remain unverified.

