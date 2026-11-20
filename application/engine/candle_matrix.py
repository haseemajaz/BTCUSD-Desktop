"""Closed-candle analysis across all configured BTCUSD timeframes.

The matrix is deliberately deterministic and uses only completed bars. It is a
confirmation/risk gate, not a claim that candle patterns predict profit.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from runtime_utils import atomic_json_write
import math

import pandas as pd

from candle_logic import candle_features, evaluate_candle_logics
from data_manager import normalize_ohlc


TIMEFRAME_WEIGHTS = {
    "M1": 0.35, "M5": 0.55, "M15": 0.85, "M30": 1.0,
    "H1": 1.35, "H4": 1.8, "D1": 2.3, "W1": 2.7,
}

BULLISH_PATTERNS = {
    "Bullish Marubozu", "Dragonfly Doji", "Hammer", "Bullish Pin Bar",
    "Bullish Belt Hold", "Bullish Engulfing", "Piercing Line",
    "Tweezer Bottom", "Bullish Harami", "Bullish Harami Cross",
    "Bullish Kicking", "Morning Star", "Three White Soldiers",
    "Three Inside Up", "Three Outside Up", "Rising Three Methods",
}
BEARISH_PATTERNS = {
    "Bearish Marubozu", "Gravestone Doji", "Hanging Man", "Shooting Star",
    "Bearish Pin Bar", "Bearish Belt Hold", "Bearish Engulfing",
    "Dark Cloud Cover", "Tweezer Top", "Bearish Harami",
    "Bearish Harami Cross", "Bearish Kicking", "Evening Star",
    "Three Black Crows", "Three Inside Down", "Three Outside Down",
    "Falling Three Methods",
}


def _clamp(value, low, high):
    return max(low, min(high, value))


def _finite(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class CandleMatrix:
    generated_utc: str
    required_timeframes: list[str]
    available_timeframes: list[str]
    coverage_pct: float
    consensus_bias: str
    consensus_score: float
    alignment_pct: float
    conflict: bool
    frames: dict
    summary: list[str]

    def to_dict(self):
        return asdict(self)


def analyze_timeframe(df, timeframe):
    if df is None or len(df) < 55:
        return None
    try:
        df = normalize_ohlc(df)
        values = df[["Open", "High", "Low", "Close"]].astype(float)
        if (
            not all(
                math.isfinite(float(value)) and float(value) > 0
                for value in values.to_numpy().ravel()
            )
            or (
                values["High"] < values[["Open", "Close"]].max(axis=1)
            ).any()
            or (
                values["Low"] > values[["Open", "Close"]].min(axis=1)
            ).any()
        ):
            return None
    except (ValueError, TypeError, KeyError):
        return None
    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    features = candle_features(df.iloc[-1])
    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    previous_close = close.shift()
    tr = pd.concat(
        [high-low, (high-previous_close).abs(), (low-previous_close).abs()],
        axis=1,
    ).max(axis=1)
    atr = float(tr.rolling(14).mean().iloc[-1])
    price = float(close.iloc[-1])
    recent_high = float(high.iloc[-21:-1].max())
    recent_low = float(low.iloc[-21:-1].min())
    range_position = (
        (price-recent_low) / max(recent_high-recent_low, 1e-12)
    )

    body_direction = 1 if features["bullish"] else -1 if features["bearish"] else 0
    body_score = body_direction * features["body_pct"] * 22
    wick_score = (features["lower_pct"]-features["upper_pct"]) * 22
    trend_gap = (ema20/ema50-1)*10000 if ema50 else 0
    trend_score = _clamp(trend_gap/7, -30, 30)
    return3 = (price/float(close.iloc[-4])-1)*100 if len(close) >= 4 else 0
    momentum_score = _clamp(return3*8, -18, 18)

    evaluations = evaluate_candle_logics(df)
    matched = [item.name for item in evaluations if item.matched]
    bull_pattern = sum(item.score for item in evaluations if item.matched and item.name in BULLISH_PATTERNS)
    bear_pattern = sum(item.score for item in evaluations if item.matched and item.name in BEARISH_PATTERNS)
    pattern_score = _clamp((bull_pattern-bear_pattern)*18, -30, 30)
    score = _clamp(body_score+wick_score+trend_score+momentum_score+pattern_score, -100, 100)
    bias = "BULLISH" if score >= 15 else "BEARISH" if score <= -15 else "NEUTRAL"

    return {
        "timeframe": timeframe,
        "closed_candle_time": str(df.index[-1]),
        "bias": bias,
        "score": round(score, 1),
        "trend": "UP" if ema20 > ema50 else "DOWN" if ema20 < ema50 else "FLAT",
        "open": round(features["open"], 2),
        "high": round(features["high"], 2),
        "low": round(features["low"], 2),
        "close": round(features["close"], 2),
        "body_pct": round(features["body_pct"]*100, 1),
        "upper_wick_pct": round(features["upper_pct"]*100, 1),
        "lower_wick_pct": round(features["lower_pct"]*100, 1),
        "atr": round(atr, 2),
        "atr_pct": round(atr/price*100, 3) if price else None,
        "range_position_pct": round(range_position*100, 1),
        "ema20": round(ema20, 2),
        "ema50": round(ema50, 2),
        "matched_patterns": matched[:8],
        "components": {
            "body": round(body_score, 1),
            "wick": round(wick_score, 1),
            "trend": round(trend_score, 1),
            "momentum": round(momentum_score, 1),
            "patterns": round(pattern_score, 1),
        },
    }


def build_candle_matrix(df_map, required_timeframes=None):
    required = list(required_timeframes or TIMEFRAME_WEIGHTS)
    frames = {}
    for timeframe in required:
        analysis = analyze_timeframe((df_map or {}).get(timeframe), timeframe)
        if analysis:
            frames[timeframe] = analysis
    coverage = len(frames) / max(len(required), 1) * 100
    weighted = [
        (row["score"], TIMEFRAME_WEIGHTS.get(tf, 1.0))
        for tf, row in frames.items()
    ]
    consensus = (
        sum(score*weight for score, weight in weighted) /
        sum(weight for _, weight in weighted)
        if weighted else 0.0
    )
    bias = "BULLISH" if consensus >= 15 else "BEARISH" if consensus <= -15 else "NEUTRAL"
    active = [1 if row["score"] >= 15 else -1 if row["score"] <= -15 else 0
              for row in frames.values()]
    active = [item for item in active if item]
    alignment = abs(sum(active))/len(active)*100 if active else 0.0
    conflict = 1 in active and -1 in active
    summary = [
        f"{len(frames)}/{len(required)} required timeframes have complete closed-candle analysis",
        f"Weighted candle consensus is {bias.lower()} ({consensus:+.1f})",
    ]
    if conflict:
        summary.append("Bullish and bearish candle evidence conflicts across timeframes")
    if coverage < 70:
        summary.append("Coverage is below the confirmation threshold; new trade alerts are blocked")
    return CandleMatrix(
        datetime.now(timezone.utc).isoformat(), required, list(frames),
        round(coverage, 1), bias, round(consensus, 1), round(alignment, 1),
        conflict, frames, summary,
    )


def candle_gate(matrix, side, signal_timeframe=None):
    """Return (allowed, reason); only strong opposing evidence blocks a setup."""
    side = str(side).upper()
    if side not in {"BUY", "SELL", "BULLISH", "BEARISH", "LONG", "SHORT"}:
        return False, "unsupported candle-gate direction"
    if (
        _finite(getattr(matrix, "coverage_pct", None)) is None
        or not 0 <= float(matrix.coverage_pct) <= 100
        or _finite(getattr(matrix, "consensus_score", None)) is None
    ):
        return False, "candle matrix contains invalid aggregate values"
    for row in getattr(matrix, "frames", {}).values():
        if _finite(row.get("score")) is None:
            return False, "candle matrix contains invalid timeframe scores"
    if matrix.coverage_pct < 70:
        return False, f"candle coverage {matrix.coverage_pct:.0f}% is below 70%"
    direction = 1 if side in {"BUY", "BULLISH", "LONG"} else -1
    for tf in ("W1", "D1", "H4"):
        row = matrix.frames.get(tf)
        if row and direction*row["score"] <= -18:
            return False, f"{tf} closed-candle structure strongly opposes {side}"
    if direction*matrix.consensus_score <= -28:
        return False, f"all-timeframe candle consensus opposes {side}"
    local = matrix.frames.get(signal_timeframe)
    if local and direction*local["score"] <= -55:
        return False, f"{signal_timeframe} trigger candle strongly opposes {side}"
    return True, "multi-timeframe closed-candle gate passed"


def filter_signal_map(matrix, results):
    """Apply candle compatibility before voting or downstream promotion."""
    allowed = {}
    blocked = []
    for timeframe, patterns in (results or {}).items():
        allowed[timeframe] = []
        for pattern in patterns:
            ok, reason = candle_gate(
                matrix, pattern.signal, pattern.timeframe
            )
            if ok:
                allowed[timeframe].append(pattern)
            else:
                blocked.append({
                    "pattern": pattern.name,
                    "timeframe": pattern.timeframe,
                    "signal": pattern.signal,
                    "reason": reason,
                })
    return allowed, blocked


def save_candle_matrix(matrix, path="data/latest_candle_matrix.json"):
    atomic_json_write(path,matrix.to_dict())