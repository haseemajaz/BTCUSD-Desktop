# v0.5 — Explicit playbooks and account-level risk controls

## Added strategies

- Trend-following pullback
- Donchian/Turtle-style breakout
- Range mean-reversion
- Liquidity-sweep reversal
- Breakout-and-retest

Each strategy has a stable `PB:` identifier, closed-candle rules, structural
stop placement, minimum reward potential, and separate ledger/drift history.

## Added portfolio protections

- maximum total open risk
- maximum simultaneously open trades
- maximum weekly loss
- consecutive-loss cooldown
- maximum trades per UTC session
- final portfolio approval before an alert or paper trade is created

Signals blocked by portfolio controls remain recorded for analysis, but no
trade alert is fired and no paper position is opened.

## Important

Losses remain unavoidable. These controls are designed to prevent one trade,
one session, or one losing sequence from causing disproportionate damage.
No live broker execution is included.