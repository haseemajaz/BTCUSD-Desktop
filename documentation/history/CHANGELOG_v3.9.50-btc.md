# v3.9.50-btc

## v3.9.50 — Direct legacy Monte Carlo helper audit

The directly callable `backtest.monte_carlo` helper now validates counts, finite probability/coefficients, active win/loss signs, balance/risk settings and an explicit integer seed. A local seeded RNG no longer consumes NumPy or Python global RNG state. Its output identifies the independent binary, supplied-mean model and its limitations; it is not an observed-return bootstrap or forecast.

Common equity-risk/compounding safety was extracted from the block bootstrap and reused: non-finite or unrepresentable nonzero equity changes abort, bankruptcy clamps to zero and remains absorbing, and paths stay rectangular. Terminal profit/half-loss classification uses unrounded balances; rounding happens only for displayed summaries/paths. Precise terminal half-loss metadata and the legacy prob_ruin alias are consistent with v3.9.49.

**Checks:** 1,579 tests passed, zero skips, in source and fresh extraction; 32 new methods. Shared bootstrap: 200 paired cases, 6,000 paths per version, exact parity with v3.9.49. Direct helper: 200 seeded arithmetic-reference cases / 4,000 paths, zero mismatches. Python compilation, five frontend syntax bundles, 364-file manifest, ZIP and SHA-256 checks passed. See `V3.9.50_LEGACY_MONTE_CARLO_AUDIT.md`.

**Upgrade:** stop processes and back up runtime data. Direct callers must provide valid binary-model inputs; absent win/loss branches may use a zero mean, active branches may not. Default seed is 23; explicit seeds are keyword-only. Legacy outputs intentionally change from prior unseeded/rounded/negative-equity behavior. Main runner still uses observed-return block bootstrap; no strategy/risk thresholds, database schema, repair, automatic trading or regenerated DOCX. Native Windows/MT5 and the prior missing-interval/reconnect case remain unverified.

