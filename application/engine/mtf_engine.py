"""Point-in-time multi-timeframe snapshots with closed-candle alignment."""

from __future__ import annotations

from datetime import timedelta
from data_manager import TIMEFRAME_MINUTES, normalize_ohlc
from runtime_utils import finite_number, finite_float
from detectors import run_detectors
from signal_filter import SignalFilter
from signal_lifecycle import partition_entry_candidates
import math


def timeframe_delta(timeframe: str) -> timedelta:
    return timedelta(minutes=TIMEFRAME_MINUTES[timeframe])


def closed_history(df, timeframe: str, decision_time):
    """Return only candles whose closing instant is <= decision_time.

    Input indices represent candle opening times, matching MT5 bar timestamps.
    """
    df = normalize_ohlc(df)
    cutoff = decision_time - timeframe_delta(timeframe)
    return df.loc[df.index <= cutoff]


class MTFDecisionFunction:
    """Callable compatible with EventBacktester.

    The supplied base history contains complete base bars. Higher-timeframe
    frames are sliced by their true close times, preventing look-ahead.
    """

    def __init__(
        self,
        frames: dict,
        *,
        base_timeframe="M15",
        scan_timeframes=("M5", "M15", "H1"),
        htf_timeframes=("H1", "H4"),
        min_confidence=72,
        min_grade="B",
        router=None,
        news_gate=None,
        include_experimental=False,
    ):
        if not isinstance(frames, dict):
            raise ValueError("MTF frames must be a timeframe mapping")
        if not isinstance(scan_timeframes, (list, tuple)) or not isinstance(htf_timeframes, (list, tuple)):
            raise ValueError("MTF timeframe collections must be lists or tuples")
        scan_timeframes = tuple(scan_timeframes)
        htf_timeframes = tuple(htf_timeframes)
        all_timeframes = (base_timeframe,) + scan_timeframes + htf_timeframes
        if (
            any(not isinstance(tf, str) or tf not in TIMEFRAME_MINUTES for tf in all_timeframes)
            or base_timeframe not in scan_timeframes
            or not finite_number(min_confidence)
            or not 0 <= min_confidence <= 100
            or not isinstance(min_grade, str) or min_grade.upper() not in {"A", "B", "C", "D"}
            or not isinstance(include_experimental, bool)
        ):
            raise ValueError("Invalid multi-timeframe decision configuration")
        self.frames = frames
        self.base_timeframe = base_timeframe
        self.scan_timeframes = scan_timeframes
        self.htf_timeframes = htf_timeframes
        self.min_confidence = finite_float(min_confidence, "MTF configuration confidence")
        self.min_grade = min_grade
        self.router = router
        self.news_gate = news_gate
        self.include_experimental = include_experimental

    def __call__(self, base_history):
        base_history = normalize_ohlc(base_history)
        if len(base_history) == 0:
            return []
        decision_time = (
            base_history.index[-1] + timeframe_delta(self.base_timeframe)
        )
        raw, htf = {}, {}
        for tf in set(self.scan_timeframes + self.htf_timeframes):
            source = (
                base_history if tf == self.base_timeframe
                else self.frames.get(tf)
            )
            if source is None:
                history = None
            elif tf == self.base_timeframe:
                history = source
            else:
                history = closed_history(source, tf, decision_time)
            if tf in self.htf_timeframes:
                htf[tf] = history if history is not None and len(history) >= 50 else None
            if tf in self.scan_timeframes:
                raw[tf] = (
                    run_detectors(
                        history, tf,
                        include_experimental=self.include_experimental,
                    )
                    if history is not None and len(history) >= 250 else []
                )

        raw, _ = partition_entry_candidates(raw)
        signal_filter = SignalFilter(
            min_confidence=self.min_confidence,
            min_grade=self.min_grade,
        )
        filtered, _, regime, _, _ = signal_filter.process(
            raw, htf, as_of=decision_time.to_pydatetime(),
            apply_dedup=False,
        )
        if self.router is not None:
            filtered, _ = self.router.filter_results(filtered, regime)
        if self.news_gate is not None:
            decision = self.news_gate.evaluate(decision_time.to_pydatetime())
            if decision.blocked:
                return []
        return filtered.get(self.base_timeframe, [])