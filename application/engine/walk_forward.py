"""Chronological walk-forward selection and confidence calibration."""

from __future__ import annotations

from dataclasses import replace
import math
from event_backtester import EventBacktester, summarize, _required_columns, validate_backtest_config
from runtime_utils import finite_number, finite_float
from calibration import BinnedCalibrator


def chronological_folds(length, train_bars, test_bars, step_bars=None,
                        embargo_bars=0):
    values = (length, train_bars, test_bars, embargo_bars)
    if (
        not all(
            isinstance(value, int) and not isinstance(value, bool)
            for value in values
        )
        or length < 0 or train_bars < 1 or test_bars < 1 or embargo_bars < 0
        or (
            step_bars is not None
            and (
                not isinstance(step_bars, int)
                or isinstance(step_bars, bool) or step_bars < 1
            )
        )
    ):
        raise ValueError("Invalid chronological-fold configuration")
    step = step_bars if step_bars is not None else test_bars
    train_start = 0
    while train_start + train_bars + embargo_bars + test_bars <= length:
        train_end = train_start + train_bars
        test_start = train_end + embargo_bars
        test_end = test_start + test_bars
        yield train_start, train_end, test_start, test_end
        train_start += step


def run_walk_forward(
    df,
    signal_fn,
    base_config,
    confidence_candidates=(70.0, 75.0, 80.0),
    train_bars=5000,
    test_bars=1000,
    embargo_bars=48,
    min_calibrated_probability=0.50,
    min_train_trades=30,
    min_calibration_samples=10,
):
    """Tune on past data, embargo the boundary, then evaluate unseen bars."""
    _required_columns(df)
    validate_backtest_config(base_config, df)
    try:
        confidence_candidates = tuple(confidence_candidates)
    except TypeError as exc:
        raise ValueError("Invalid walk-forward configuration") from exc
    if (
        not confidence_candidates
        or not all(
            finite_number(x) and 0 <= x <= 100
            for x in confidence_candidates
        )
        or not finite_number(min_calibrated_probability)
        or not 0 <= float(min_calibrated_probability) <= 1
        or not isinstance(min_train_trades, int)
        or isinstance(min_train_trades, bool) or min_train_trades < 1
        or not isinstance(min_calibration_samples, int)
        or isinstance(min_calibration_samples, bool)
        or min_calibration_samples < 0
    ):
        raise ValueError("Invalid walk-forward configuration")
    confidence_candidates = tuple(finite_float(x, "Walk-forward confidence trial") for x in confidence_candidates)
    min_calibrated_probability = finite_float(min_calibrated_probability, "Walk-forward probability threshold")
    if len(set(confidence_candidates)) != len(confidence_candidates):
        raise ValueError("Duplicate walk-forward confidence trials are invalid")
    reports = []
    for fold, (start, train_end, test_start, test_end) in enumerate(
        chronological_folds(
            len(df), train_bars, test_bars, embargo_bars=embargo_bars
        ), start=1
    ):
        train = df.iloc[start:train_end]
        test = df.iloc[test_start:test_end]

        candidates = []
        candidate_trades = {}
        candidate_reports = {}
        for threshold in confidence_candidates:
            cfg = replace(base_config, min_confidence=float(threshold))
            trades = EventBacktester(cfg).run(train, signal_fn)
            stats = summarize(trades, bootstrap_samples=300)
            candidate_reports[str(threshold)] = stats
            if len(trades) >= min_train_trades:
                lower_expectancy = (
                    stats["expectancy_r_95pct_bootstrap"][0]
                    if stats["expectancy_r_95pct_bootstrap"] else float("-inf")
                )
                candidates.append((
                    lower_expectancy, stats["expectancy_r"],
                    (float("inf") if stats["profit_factor"] is None and stats["wins"]>0 and stats["losses"]==0
                     else stats["profit_factor"] or 0),
                    len(trades), threshold,
                ))
            candidate_trades[threshold] = trades
        if not candidates:
            reports.append({
                "fold": fold,
                "train_start": str(train.index[0]),
                "train_end": str(train.index[-1]),
                "embargo_bars": embargo_bars,
                "test_start": str(test.index[0]),
                "test_end": str(test.index[-1]),
                "status": "INSUFFICIENT_TRAINING_SAMPLE",
                "minimum_train_trades": min_train_trades,
                "candidate_trade_counts": {
                    str(key): len(value)
                    for key, value in candidate_trades.items()
                },
                "candidate_reports": candidate_reports,
            })
            continue
        _, _, _, _, best_threshold = max(candidates)
        train_trades = candidate_trades[best_threshold]

        calibrator = BinnedCalibrator().fit([
            {"confidence": t.confidence, "won": t.pnl_r > 0}
            for t in train_trades
        ], fitted_through=str(df.index[train_end]))

        test_cfg = replace(
            base_config,
            min_confidence=float(best_threshold),
            min_calibrated_probability=min_calibrated_probability,
            min_calibration_samples=min_calibration_samples,
        )
        # Include past-only warmup context so the first test decisions have the
        # same indicator history as live operation. No warmup trade is scored.
        context_start = max(start, test_start - test_cfg.warmup_bars + 1)
        test_with_context = df.iloc[context_start:test_end]
        tester = EventBacktester(test_cfg, calibrator)
        test_trades = tester.run(
            test_with_context, signal_fn, signal_start_time=test.index[0]
        )
        calibration_report = calibrator.evaluate([
            {"confidence": trade.confidence, "won": trade.pnl_r > 0}
            for trade in test_trades
        ])
        reports.append({
            "fold": fold,
            "train_start": str(train.index[0]),
            "train_end": str(train.index[-1]),
            "embargo_bars": embargo_bars,
            "test_start": str(test.index[0]),
            "test_end": str(test.index[-1]),
            "selected_min_confidence": best_threshold,
            "calibration_available_at": calibrator.fitted_through,
            "selection_metric": "highest lower 95% block-bootstrap expectancy bound",
            "selection_trials": len(confidence_candidates),
            "candidate_reports": candidate_reports,
            "train": summarize(train_trades),
            "test": summarize(test_trades),
            "test_rejections": dict(tester.rejections),
            "calibration_validation": calibration_report,
            "calibration_bins": [
                vars(item) for item in calibrator.bins
            ],
        })
    return reports