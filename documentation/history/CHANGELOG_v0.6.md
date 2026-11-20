# v0.6 — Expanded Japanese candle studies and ChanLun candidate

## Candle audit

The per-candle audit increased from 24 to 40 rules. Every rule stores match
state, score, and measured explanation for every closed candle.

## Experimental candidate strategies

- Heikin-Ashi transition
- Ichimoku Kumo breakout
- Three-Line Break reversal
- simplified ChanLun-inspired overlap-zone breakout

Candidate studies are disabled by default and require an explicit flag. They
never bypass established filters or risk controls.

## Safety

No technique is labelled “winning” without out-of-sample and forward-demo
evidence. Heikin-Ashi synthetic values are never used as executable prices.
Ichimoku displacement is handled point-in-time. ChanLun support is explicitly
described as simplified rather than a complete implementation.