# v3.9.49-btc

## v3.9.49 — Bootstrap precision and chart-statistic audit

Bootstrap risk estimation now requires a finite integer seed (never bool/None/text/fractional) and reports it. Nonzero risk fractions, initial risk stakes or simulated changes that disappear at supported floating-point precision abort rather than silently publish flat equity. Genuine zero-R outcomes and absorbing bankruptcy remain valid.

Both equity-chart overlays now compute a pointwise median of the displayed sample paths rather than a mean; their labels explicitly distinguish this from the full-population bootstrap median. Ragged, sparse, non-finite, negative or nonnumeric points are rejected rather than imputed as zero. Terminal downside labels now say balance below 50% of initial, not bankruptcy or an intrapath barrier. `prob_ruin` remains a documented legacy alias of `prob_terminal_half_loss`; endpoint comparison uses a ratio to avoid threshold underflow. Dashboard probability text is escaped.

**Checks:** 1,547 tests passed with zero skips in source and fresh extraction; 32 new methods, including 14 executed Node renderer regressions. Ordinary-input compatibility: seed3949, 200 paired calls, 6,000 paths per version, no legacy-metric mismatches. Python compilation, five frontend syntax bundles, 360-file manifest, ZIP and SHA-256 verification passed. See `V3.9.49_BOOTSTRAP_SEMANTICS_AUDIT.md`.

**Upgrade:** stop processes and back up runtime data. Use explicit integer seeds; research with equity changes too small to represent must be reviewed, not rounded to artificial zero. No trading strategy/risk thresholds, schema migration, history repair, automatic trading or regenerated DOCX. Native Windows/MT5 and the prior missing-interval/reconnect case remain unverified. These statistical checks do not establish profitability.

