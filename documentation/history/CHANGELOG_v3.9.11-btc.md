# Changelog — v3.9.11-btc

## Corrected

- Configured historical spread columns now fail closed when missing, non-numeric, negative, NaN, or infinite instead of silently substituting the constant spread proxy.
- Event-backtest confidence thresholds and summary sample settings are range- and type-validated.
- Calibration fitting and prediction reject values outside the configured bin domain.
- Calibration evaluation rejects malformed outcomes instead of treating truthy strings such as `LOSS` as wins.
- Loaded calibration artifacts validate bin coverage, counts, probabilities, and beta-prior consistency so tampered or corrupt files cannot influence research.
- Calibration files are written atomically as strict JSON.
- Risk plans derive raw R:R from entry/stop/target geometry rather than trusting a supplied ratio.
- Malformed signal geometry, supplied R:R, setup ATR, grade configuration, and broker symbol specifications fail closed without emitting NaN plans.
- Legacy research setup outcomes update only while still pending, preventing late or concurrent checks from overwriting the first completed result.
- Legacy tick and setup persistence rejects non-finite, crossed, unsupported, or geometrically invalid data.
- Historical setup resolution falls through to retained live ticks when valid MT5 bars have not yet produced an outcome.

## Validation

- 226 automated tests passed; four optional Flask route-execution tests were dependency-skipped because Flask is unavailable.
- Python compilation, frontend JavaScript syntax, strict JSON, integrity verification, and prohibited execution-call scans passed.
- A fresh extracted release was verified against its packaged SHA-256 manifest.

## Scope

These changes improve research-input and persistence integrity. They do not establish profitability, broker-fill quality, or live execution performance.