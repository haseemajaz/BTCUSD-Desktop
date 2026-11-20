## v3.9.60 — Legacy entry-point control audit

Legacy backtest confidence/balance/risk controls now reject boolean aliases, unsupported float-coercion objects, non-finite/overflowing values and nonzero-to-zero conversion loss. Supported numeric strings, Decimal and Real scalars remain. Direct Backtester confidence and timeframe validation precedes history processing and state reset. The runner checks the existing equity-risk precision gate before MT5 work.

Only None selects default timeframes; explicit empty/malformed selections reject. Runner validation and execution use the same immutable timeframe snapshot, preventing subsequent caller-list changes from altering the run. Valid false-valued list subclasses retain their requested contents.

**Checks:** 1,911 tests passed, zero skips in source/fresh extraction; 33 new methods. Seed3960: 100 direct backtester comparisons, 100 supported scalar checks, 20 full runner/report comparisons and 40 verified publications using a mocked feed and synthetic detector; zero mismatches. Compilation, five frontend bundles, 404-file manifest, ZIP and SHA-256 verified. See `V3.9.60_LEGACY_CONTROLS_AUDIT.md`.

**Limits/upgrade:** these fixes do not resolve native Windows/MT5 missing-interval recovery or the remaining SQLite resource warnings. No strategy/default risk change, broker execution, schema migration or regenerated DOCX. Stop scanner/server and back up state/configuration before upgrade. Freeze a reviewed build for broker-demo acceptance before enhancements.

