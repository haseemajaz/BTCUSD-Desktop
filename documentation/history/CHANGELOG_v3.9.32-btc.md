# v3.9.32-btc — Signal lifecycle and entry boundaries

- Require aware UTC-representable evaluation/signal times; remove early-close tolerance for confirmations.
- Add candle durations in elapsed UTC seconds, not DST-sensitive local wall time; reject close-time overflow.
- Require finite real lifecycle prices/controls and reject nonfinite derived gap/R:R/entry distance.
- Keep unknown/non-text modes and malformed/unregistered policy metadata as watchlist.
- Validate live side/direction, positive confidence and directional setup geometry.
- Bind candidate/live batch timeframe labels; validate container shape and sanitize rejected labels/anchors.
- Align research positive real confidence/price and custom probability numerics with typed gates.
- Preserve exact native executable prices, original anchor and technical stop/target levels.
- Add 50 methods; 929 tests passed without skips on Linux.

Stop writers/back up state and regenerate affected research before comparison. Naive legacy callers must use the real source timezone. Upstream data/quote gates may have blocked these latent low-level defects already; no actual erroneous live admission is claimed. No new detector, automatic execution or regenerated DOCX. Native broker, cost/fill and holdout/demo validation remain required.
