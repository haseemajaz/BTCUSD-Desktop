# Changelog — v3.9.3-btc

## Backtest execution-model corrections

- Added explicit `bar_price_basis` support to the chronological event backtester.
- The server now declares and uses `bid` basis for MT5 chart bars.
- With bid bars, BUY entries pay the full entry spread and close on bid; SELL entries open on bid and stops/targets/time exits use the ask surface (`bid + spread`).
- Gap and intrabar stop/target tests now operate on the executable exit side for bid-based bars.
- Estimated cost reporting now matches the selected bar-price basis.
- Research CSV CLI exposes `--bar-price-basis mid|bid`; midpoint remains the neutral default for midpoint datasets.

## Research-statistics corrections

- Added log loss to event-backtester calibration summaries for consistency with walk-forward calibration reports.
- Removed the remaining legacy independent Bernoulli win/loss Monte Carlo call.
- The legacy runner now uses deterministic moving-block resampling of the observed R sequence, preserving local streak behavior.
- No-loss profit factor now returns `null`/N/A instead of dividing by 0.01 and presenting a fabricated large finite value.
- Dashboard and backtest UI render unavailable profit factor as `N/A` rather than `0.00`.

## Failure visibility

- Backtest regime-analysis exceptions are recorded in results instead of silently discarded.
- The confluence endpoint no longer uses a bare exception; malformed signal rows are counted and disclosed.

## Validation

- 177 automated tests passed; one optional Flask route test dependency-skipped.
- Randomized detector invariants remain clean: 10,894 outputs, 272 actionable events, zero actionable failures.
