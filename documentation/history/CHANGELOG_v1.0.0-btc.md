# BTCUSD Super Agent Research v1.1.1-btc

- Converted the full research/paper-trading stack from the source asset to BTCUSD.
- Added common BTC CFD symbol aliases and broker-native quote precision.
- Replaced source-asset session, weekend, round-number, range, and liquidity-sweep assumptions.
- Added relative spread protection in basis points alongside an absolute ceiling.
- Kept sizing broker-native through MT5 tick size, tick value, and volume constraints.
- Expanded the deterministic event gate to accept both USD macro and BTC-specific events.
- Preserved the no-auto-execution boundary.
