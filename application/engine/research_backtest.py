"""CLI for leakage-resistant single-run and walk-forward research."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import pandas as pd

from detectors import run_detectors
from event_backtester import BacktestConfig, EventBacktester, summarize
from walk_forward import run_walk_forward
from mtf_engine import MTFDecisionFunction, timeframe_delta
from regime_router import RegimeRouter
from news_gate import NewsGate
from data_manager import inspect_quality, assert_usable, read_ohlc_csv, TIMEFRAME_MINUTES
from runtime_utils import atomic_json_write, resolve_project_path, ensure_distinct_output


def load_ohlc(path):
    return read_ohlc_csv(path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("csv")
    p.add_argument("--timeframe", default="M15")
    p.add_argument("--walk-forward", action="store_true")
    p.add_argument("--spread", type=float, default=0.30)
    p.add_argument("--slippage", type=float, default=0.05)
    p.add_argument("--commission", type=float, default=0.0,
                   help="Commission per lot per side")
    p.add_argument("--train-bars", type=int, default=5000)
    p.add_argument("--test-bars", type=int, default=1000)
    p.add_argument("--embargo-bars", type=int, default=48)
    p.add_argument("--min-train-trades", type=int, default=30)
    p.add_argument("--min-calibration-samples", type=int, default=10)
    p.add_argument(
        "--level-policy", choices=("preserve", "reanchor"), default="preserve",
        help="Preserve technical stop/target levels across next-open gaps (recommended)",
    )
    p.add_argument(
        "--spread-column", default="",
        help="Optional CSV column containing historical spread in price units",
    )
    p.add_argument("--max-spread", type=float, default=None)
    p.add_argument(
        "--bar-price-basis", choices=("mid", "bid"), default="mid",
        help="OHLC price basis; use bid for MT5 chart exports",
    )
    p.add_argument("--output", default="data/research_results.json")
    p.add_argument(
        "--frame", action="append", default=[],
        help="Additional closed-bar frame as TF=path.csv, e.g. H1=h1.csv",
    )
    p.add_argument("--news-calendar", default="")
    p.add_argument(
        "--include-experimental", action="store_true",
        help="Include Japanese/ChanLun candidate studies",
    )
    args = p.parse_args()

    args.timeframe = args.timeframe.strip().upper()
    if args.timeframe not in TIMEFRAME_MINUTES:
        raise ValueError("Unsupported base timeframe")
    frame_paths = {args.timeframe: resolve_project_path(args.csv)}
    for item in args.frame:
        if "=" not in item:
            raise ValueError("Additional frames require TF=path.csv")
        tf, path = item.split("=", 1)
        tf = tf.strip().upper()
        if tf in frame_paths:
            raise ValueError("Additional frame duplicates an existing/base timeframe")
        if tf not in TIMEFRAME_MINUTES:
            raise ValueError("Unsupported additional timeframe")
        if not path:
            raise ValueError("Additional frame path must be non-empty")
        frame_paths[tf] = resolve_project_path(path)
    news_path = resolve_project_path(args.news_calendar) if args.news_calendar else None
    protected = [*frame_paths.values(), *([news_path] if news_path is not None else [])]
    out = ensure_distinct_output(args.output, *protected)
    frames = {tf: load_ohlc(path) for tf, path in frame_paths.items()}
    df = frames[args.timeframe]
    qualities = {
        tf: inspect_quality(frame, tf) for tf, frame in frames.items()
    }
    for quality in qualities.values():
        assert_usable(quality)
    if news_path is not None and not news_path.is_file():
        raise ValueError("Requested news calendar does not exist")
    news = NewsGate.from_csv(news_path) if news_path is not None else None
    if args.frame:
        signal_fn = MTFDecisionFunction(
            frames,
            base_timeframe=args.timeframe,
            scan_timeframes=tuple(frames),
            htf_timeframes=tuple(
                tf for tf in ("H1", "H4") if tf in frames
            ),
            router=RegimeRouter(),
            news_gate=news,
            include_experimental=args.include_experimental,
        )
    else:
        def signal_fn(history):
            decision_time = history.index[-1] + timeframe_delta(args.timeframe)
            if news is not None and news.evaluate(decision_time.to_pydatetime()).blocked:
                return []
            return run_detectors(history, args.timeframe,
                                 include_experimental=args.include_experimental)
    cfg = BacktestConfig(
        spread=args.spread,
        slippage=args.slippage,
        commission_per_lot_per_side=args.commission,
        level_policy=args.level_policy,
        spread_column=args.spread_column or None,
        max_spread=args.max_spread,
        bar_price_basis=args.bar_price_basis,
    )
    if args.walk_forward:
        result = {
            "mode": "walk_forward",
            "data_quality": {
                tf: vars(quality) for tf, quality in qualities.items()
            },
            "folds": run_walk_forward(
                df, signal_fn, cfg,
                train_bars=args.train_bars,
                test_bars=args.test_bars,
                embargo_bars=args.embargo_bars,
                min_train_trades=args.min_train_trades,
                min_calibration_samples=args.min_calibration_samples,
            ),
        }
    else:
        trades = EventBacktester(cfg).run(df, signal_fn)
        result = {
            "mode": "single_chronological_run",
            "data_quality": {
                tf: vars(quality) for tf, quality in qualities.items()
            },
            "summary": summarize(trades),
            "trades": [t.to_dict() for t in trades],
        }
    ensure_distinct_output(out, *protected)
    atomic_json_write(out, result)
    print(json.dumps(
        result.get("summary", {"folds": len(result.get("folds", []))}),
        indent=2,
    ))


if __name__ == "__main__":
    main()