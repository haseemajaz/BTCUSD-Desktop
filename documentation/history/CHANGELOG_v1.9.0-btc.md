# BTCUSD Super Agent Research v1.9.0-btc

## Added

- Stable persistent FVG zone IDs and lifecycle state.
- Transition-only events with duplicate suppression.
- NEW, PARTIAL, FILLED, INVERTED, and EXPIRED event history.
- Zone first/last-seen and missing-cycle records.
- Point-in-time consequent-encroachment FVG research engine.
- Stop-first ambiguous-bar policy and finite evaluation horizon.
- Win rate, expectancy R, profit factor, drawdown R, and touch-speed metrics.
- Minimum resolved-sample gate.
- Multi-timeframe runtime research summaries.
- Standalone broker-CSV research CLI and Windows launcher.
- Zone-event and research API endpoints.
- Tracker/research packets in the complete AI TXT export.

## Safety

- Insufficient samples are explicitly labeled and must not imply an edge.
- Historical metrics are not forecasts.
- Research execution assumptions remain simplified and conservative.
- No automatic live-order execution was added.