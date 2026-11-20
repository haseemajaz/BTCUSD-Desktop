"""
signal_filter.py — Advanced Signal Filter & Confidence Recalibrator
====================================================================
DROP-IN upgrade for btcusd_scanner.

KEY IMPROVEMENTS:
  1. HTF Bias Gate    — M1/M5/M15 signals blocked if H1+H4 disagree
  2. Confidence Recal — Points-based system replacing arbitrary scores
  3. Session Filter   — Enforces Killzone-only entries on M1/M5
  4. Dynamic SL       — ATR multiplier adapts to current regime
  5. Signal Dedup     — One signal per direction per TF per 15 min
  6. Quality Score    — A/B/C grade replaces raw % confidence

Usage in scanner.py — replace the filtering block with:
    from signal_filter import SignalFilter
    sf = SignalFilter()
    # In scan loop, after getting all timeframe data:
    filtered = sf.filter(scan_results, htf_data)
"""

import math
import numpy as np
import pandas as pd
from datetime import datetime, timezone, timedelta
from runtime_utils import aware_utc, finite_number, finite_float
from signal_lifecycle import TIMEFRAME_SECONDS
from strategy_voter import GROUPS, evidence_records
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

UTC = timezone.utc
PKT = timezone(timedelta(hours=5), "PKT")


# ─────────────────────────────────────────────────────────────────
#  REGIME DETECTOR  (standalone, no MT5 dependency)
# ─────────────────────────────────────────────────────────────────

def compute_regime(df: pd.DataFrame) -> dict:
    """Timeframe-normalized volatility/trend regime from completed bars."""
    c = df["Close"]; h = df["High"]; l = df["Low"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr_series = tr.rolling(14).mean()
    atr14 = float(atr_series.iloc[-1])
    atr50 = float(tr.rolling(min(50, len(df)//2)).mean().iloc[-1])
    atr_ratio = atr14 / (atr50 + 1e-9)

    # ADX
    dmp = df["High"].diff().clip(lower=0)
    dmn = (-df["Low"].diff()).clip(lower=0)
    dmp[dmp < dmn] = 0; dmn[dmn < dmp] = 0
    tr14 = tr.rolling(14).mean()
    dip = (dmp.rolling(14).mean() / (tr14 + 1e-9) * 100).replace([np.inf, -np.inf], 0)
    din = (dmn.rolling(14).mean() / (tr14 + 1e-9) * 100).replace([np.inf, -np.inf], 0)
    dx = abs(dip - din) / (dip + din + 1e-9) * 100
    adx = float(dx.rolling(14).mean().iloc[-1]) if len(dx) >= 14 else 20.0

    # EMA alignment
    e21  = float(c.ewm(span=21,  adjust=False).mean().iloc[-1])
    e50  = float(c.ewm(span=50,  adjust=False).mean().iloc[-1])
    e200 = float(c.ewm(span=200, adjust=False).mean().iloc[-1])
    cur  = float(c.iloc[-1])
    atr_pct = atr14 / abs(cur) * 100 if cur else 0.0
    history = atr_series.dropna().tail(200)
    atr_percentile = (
        float((history <= atr14).mean() * 100) if len(history) else 50.0
    )

    if atr_ratio > 1.55 and atr_percentile >= 80:
        name = "VOLATILE"
        sl_mult, tp_mult = 2.2, 4.0   # wider SL in volatile markets
    elif adx > 27 and e21 > e50 > e200 and cur > e21:
        name = "TRENDING_UP"
        sl_mult, tp_mult = 1.4, 3.5
    elif adx > 27 and e21 < e50 < e200 and cur < e21:
        name = "TRENDING_DOWN"
        sl_mult, tp_mult = 1.4, 3.5
    elif adx < 20:
        name = "RANGING"
        sl_mult, tp_mult = 1.0, 2.0   # tighter SL, smaller TP in range
    else:
        name = "NEUTRAL"
        sl_mult, tp_mult = 1.5, 3.0

    return {
        "name": name, "atr": atr14, "atr_ratio": atr_ratio,
        "atr_pct": atr_pct, "atr_percentile": atr_percentile,
        "adx": adx, "sl_mult": sl_mult, "tp_mult": tp_mult,
        "ema": {"e21": e21, "e50": e50, "e200": e200, "cur": cur},
        "dip": float(dip.iloc[-1]), "din": float(din.iloc[-1])
    }


# ─────────────────────────────────────────────────────────────────
#  HTF BIAS  (Higher Timeframe Directional Bias)
# ─────────────────────────────────────────────────────────────────

def compute_htf_bias(df_h1: pd.DataFrame, df_h4: Optional[pd.DataFrame] = None) -> dict:
    """
    Computes the higher-timeframe directional bias.
    Returns: {"bias": "BULL"/"BEAR"/"NEUTRAL", "strength": 0-10, "reasons": [...]}
    """
    bull = 0; bear = 0; reasons = []

    def _check_tf(df, label, weight=1):
        nonlocal bull, bear
        if df is None or len(df) < 50:
            return
        c = df["Close"]
        e21  = float(c.ewm(span=21,  adjust=False).mean().iloc[-1])
        e50  = float(c.ewm(span=50,  adjust=False).mean().iloc[-1])
        e200 = float(c.ewm(span=200, adjust=False).mean().iloc[-1])
        cur  = float(c.iloc[-1])

        # EMA stack
        if cur > e21 > e50 > e200:
            bull += 3 * weight; reasons.append(f"{label}: EMA full bull stack")
        elif cur < e21 < e50 < e200:
            bear += 3 * weight; reasons.append(f"{label}: EMA full bear stack")
        elif cur > e50 > e200:
            bull += 2 * weight; reasons.append(f"{label}: Price above EMA50/200")
        elif cur < e50 < e200:
            bear += 2 * weight; reasons.append(f"{label}: Price below EMA50/200")

        # RSI
        delta = c.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rsi_s = 100 - 100 / (1 + gain / loss.replace(0, np.nan))
        rsi = float(rsi_s.iloc[-1]) if not np.isnan(rsi_s.iloc[-1]) else 50
        if rsi > 60:
            bear += 1 * weight; reasons.append(f"{label}: RSI {rsi:.0f} (overbought)")
        elif rsi < 40:
            bull += 1 * weight; reasons.append(f"{label}: RSI {rsi:.0f} (oversold)")

        # Last 3 candles
        recent_bull = sum(1 for i in range(-3, 0) if float(c.iloc[i]) > float(df["Open"].iloc[i]))
        if recent_bull >= 3:
            bull += 1 * weight; reasons.append(f"{label}: 3 consecutive bull candles")
        elif recent_bull == 0:
            bear += 1 * weight; reasons.append(f"{label}: 3 consecutive bear candles")

        # Swing structure
        h = df["High"].values; l = df["Low"].values
        n = len(df)
        if n >= 20:
            recent_h = max(h[-20:])
            recent_l = min(l[-20:])
            mid = (recent_h + recent_l) / 2
            if cur > mid + (recent_h - recent_l) * 0.15:
                bull += 1 * weight
            elif cur < mid - (recent_h - recent_l) * 0.15:
                bear += 1 * weight

    _check_tf(df_h1, "H1", weight=1)
    if df_h4 is not None:
        _check_tf(df_h4, "H4", weight=2)  # H4 has double weight

    total = bull + bear
    if total == 0:
        return {"bias": "NEUTRAL", "strength": 0, "reasons": ["Insufficient data"], "bull": 0, "bear": 0}

    if bull > bear * 1.4:
        bias = "BULL"
    elif bear > bull * 1.4:
        bias = "BEAR"
    else:
        bias = "NEUTRAL"

    strength = min(10, round(abs(bull - bear) / max(1, total) * 15))
    return {"bias": bias, "strength": strength, "reasons": reasons, "bull": bull, "bear": bear}


# ─────────────────────────────────────────────────────────────────
#  KILLZONE CHECKER
# ─────────────────────────────────────────────────────────────────

KILLZONES = {
    "London Open":  (7,  9),    # 07:00–09:00 UTC  → 12:00–14:00 PKT
    "NY Open":      (12, 14),   # 12:00–14:00 UTC  → 17:00–19:00 PKT
    "Asian Open":   (0,  2),    # 00:00–02:00 UTC  → 05:00–07:00 PKT (minor)
}

def in_killzone(dt: Optional[datetime] = None) -> Tuple[bool, str]:
    """Returns (is_in_killzone, zone_name)"""
    if dt is None:
        dt = datetime.now(UTC)
    dt = aware_utc(dt, "Killzone evaluation time")
    h = dt.hour
    for name, (start, end) in KILLZONES.items():
        if start <= h < end:
            return True, name
    return False, ""


# ─────────────────────────────────────────────────────────────────
#  CONFIDENCE RECALIBRATOR
# ─────────────────────────────────────────────────────────────────

def recalibrate_confidence_detailed(pattern, htf_bias: dict, regime: dict,
                                    kz_active: bool, kz_name: str):
    """
    Replaces arbitrary confidence scores with a points-based system.
    Returns a ranking score, grade, block reason, and component audit.
    The score is not a calibrated probability.
    
    Blocking reasons cause confidence to drop to 0 (signal suppressed).
    """
    from patterns import Direction  # avoid circular; Direction is simple enum

    def blocked():
        reason = "BLOCKED: malformed, non-finite or out-of-range ranking inputs"
        return 0.0, "X", reason, {"block": reason}
    try:
        if not isinstance(htf_bias, dict) or not isinstance(regime, dict):
            return blocked()
        base_confidence = pattern.confidence
        raw_rr = pattern.rr
        htf_strength_value = htf_bias.get("strength")
        levels = (pattern.entry, pattern.stop_loss, pattern.take_profit)
        if (not finite_number(base_confidence) or not 0 < base_confidence <= 100
                or not finite_number(raw_rr) or raw_rr <= 0
                or not finite_number(htf_strength_value) or not 0 <= htf_strength_value <= 10
                or htf_bias.get("bias") not in {"BULL", "BEAR", "NEUTRAL"}
                or regime.get("name") not in {"TRENDING_UP", "TRENDING_DOWN", "RANGING", "VOLATILE", "NEUTRAL"}
                or not isinstance(kz_active, bool) or not isinstance(kz_name, str)
                or pattern.direction not in {Direction.BULLISH, Direction.BEARISH}
                or not isinstance(pattern.timeframe, str) or pattern.timeframe not in TIMEFRAME_SECONDS
                or pattern.ptype.value not in GROUPS
                or not isinstance(pattern.name, str) or not pattern.name.strip()
                or not isinstance(pattern.notes, str)
                or any(not finite_number(v) or v <= 0 for v in levels)):
            return blocked()
        for key in ("atr", "atr_ratio", "atr_pct", "atr_percentile", "adx", "sl_mult", "tp_mult", "dip", "din"):
            if key in regime and not finite_number(regime[key]):
                return blocked()
        entry, stop, target = map(float, levels)
        if not (stop < entry < target if pattern.direction == Direction.BULLISH else target < entry < stop):
            return blocked()
        raw_rr = abs(target-entry)/abs(entry-stop)
        if not math.isfinite(raw_rr) or raw_rr <= 0:
            return blocked()
        base_confidence = float(base_confidence)
        htf_strength_value = float(htf_strength_value)
    except (AttributeError, TypeError, ValueError, OverflowError, ZeroDivisionError):
        return blocked()

    direction = pattern.direction
    blocking_reason = ""
    points = 0
    components = {"base_score": base_confidence}
    grade_notes = []

    # ── 1. HTF Bias Gate (most important) ──────────────────────
    htf = htf_bias.get("bias", "NEUTRAL")
    htf_strength = htf_strength_value

    if direction == Direction.BULLISH:
        if htf == "BEAR" and htf_strength >= 4:
            reason = f"BLOCKED: H1/H4 bearish bias (strength={htf_strength}) — BUY signal suppressed"
            components["block"] = reason
            return 0.0, "X", reason, components
        elif htf == "BEAR":
            points -= 4; grade_notes.append("HTF against (-4)")
            components["htf"] = -4
        elif htf == "BULL":
            pts = 3 + min(2, htf_strength // 3)
            points += pts; grade_notes.append(f"HTF aligned (+{pts})")
            components["htf"] = pts
        # else NEUTRAL: no change

    elif direction == Direction.BEARISH:
        if htf == "BULL" and htf_strength >= 4:
            reason = f"BLOCKED: H1/H4 bullish bias (strength={htf_strength}) — SELL signal suppressed"
            components["block"] = reason
            return 0.0, "X", reason, components
        elif htf == "BULL":
            points -= 4; grade_notes.append("HTF against (-4)")
            components["htf"] = -4
        elif htf == "BEAR":
            pts = 3 + min(2, htf_strength // 3)
            points += pts; grade_notes.append(f"HTF aligned (+{pts})")
            components["htf"] = pts

    # ── 2. Killzone bonus ────────────────────────────────────────
    tf = pattern.timeframe
    if kz_active:
        points += 1; components["session"] = 1
        grade_notes.append(f"In {kz_name} (+1 timing-quality)")
    elif tf in ("M1", "M5") and not kz_active:
        points -= 1; components["session"] = -1
        grade_notes.append("M1/M5 outside KZ (-1)")

    # ── 3. Regime match ──────────────────────────────────────────
    regime_name = regime.get("name", "NEUTRAL")
    if (direction == Direction.BULLISH and regime_name == "TRENDING_UP") or (
        direction == Direction.BEARISH and regime_name == "TRENDING_DOWN"
    ):
        # HTF bias and regime share EMA/price inputs. Only award regime points
        # when HTF is neutral to avoid counting the same evidence twice.
        regime_points = 2 if htf == "NEUTRAL" else 0
        points += regime_points
        components["regime"] = regime_points
        grade_notes.append(
            f"Regime aligned (+{regime_points}; correlated HTF evidence capped)"
        )
    elif regime_name == "VOLATILE":
        points -= 3; grade_notes.append("Volatile regime (-3)")
        components["regime"] = -3
    elif regime_name == "RANGING" and pattern.ptype.value in ("CHART", "SMC"):
        # Breakout patterns are unreliable in ranging markets
        points -= 2; grade_notes.append("Range market, trend pattern (-2)")
        components["regime"] = -2

    # ── 4. R:R is disclosed, not treated as win-probability evidence ──
    rr = raw_rr
    components["raw_rr"] = rr
    grade_notes.append(f"RR={rr:.1f} (payoff, not probability evidence)")

    # ── 5. Map to confidence ─────────────────────────────────────
    # Base from original pattern confidence (already 60–92%)
    base = base_confidence
    # Normalise points: each point worth ~2% confidence
    adjusted = base + (points * 2.0)
    adjusted = max(45.0, min(97.0, adjusted))

    # ── 6. Assign grade ──────────────────────────────────────────
    if adjusted >= 85 and points >= 5:
        grade = "A"
    elif adjusted >= 75 and points >= 2:
        grade = "B"
    elif adjusted >= 65:
        grade = "C"
    else:
        grade = "D"

    components["point_adjustment"] = points
    components["ranking_score"] = round(adjusted, 1)
    components["notes"] = grade_notes
    return round(adjusted, 1), grade, "", components


def recalibrate_confidence(pattern, htf_bias: dict, regime: dict,
                           kz_active: bool, kz_name: str) -> Tuple[float, str, str]:
    """Backward-compatible wrapper returning a ranking score, not probability."""
    score, grade, reason, _ = recalibrate_confidence_detailed(
        pattern, htf_bias, regime, kz_active, kz_name
    )
    return score, grade, reason


# ─────────────────────────────────────────────────────────────────
#  DYNAMIC SL/TP ADJUSTER
# ─────────────────────────────────────────────────────────────────

def adjust_sl_tp(pattern, regime: dict):
    """
    Preserve detector-specific technical invalidation and target levels.

    Older releases replaced every setup with H1 ATR multiples, including M1
    and M5 signals. That mixed timeframes and erased structure-derived levels.
    """
    return float(pattern.stop_loss), float(pattern.take_profit)


# ─────────────────────────────────────────────────────────────────
#  SIGNAL DEDUPLICATOR  (one signal per direction per TF per 15min)
# ─────────────────────────────────────────────────────────────────

class SignalDedup:
    """Prevents signal floods from same bar firing 20 identical patterns."""

    def __init__(self, window_minutes: int = 15):
        if (
            not isinstance(window_minutes, int)
            or isinstance(window_minutes, bool)
            or not finite_number(window_minutes) or window_minutes < 1
        ):
            raise ValueError("Deduplication window must be a positive integer")
        try:
            self.window = timedelta(minutes=window_minutes)
        except (OverflowError, ValueError) as exc:
            raise ValueError("Deduplication window exceeds supported duration") from exc
        self._seen: Dict[str, datetime] = {}

    def _key(self, pattern, now):
        now = aware_utc(datetime.now(UTC) if now is None else now, "Deduplication time")
        try:
            direction, tf = pattern.direction.value, pattern.timeframe
            if direction not in {"BULLISH", "BEARISH"} or tf not in TIMEFRAME_SECONDS:
                raise ValueError("Invalid deduplication metadata")
            bucket = int(now.timestamp() // self.window.total_seconds())
        except (AttributeError, TypeError, ValueError, OverflowError, OSError) as exc:
            raise ValueError("Invalid deduplication metadata or timestamp") from exc
        return f"{direction}_{tf}_{bucket}", now

    def is_duplicate(self, pattern, now: Optional[datetime] = None) -> bool:
        key, _ = self._key(pattern, now)
        return key in self._seen

    def register(self, pattern, now: Optional[datetime] = None):
        key, now = self._key(pattern, now)
        self._seen[key] = now
        self._seen = {k:v for k,v in self._seen.items() if now-v < timedelta(hours=2)}


# ─────────────────────────────────────────────────────────────────
#  PATTERN RANKER  (selects the single BEST signal per TF per side)
# ─────────────────────────────────────────────────────────────────

# Higher-quality pattern types preferred
PTYPE_PRIORITY = {
    "PROBABILITY":  10,
    "SMC":          9,
    "CHART":        8,
    "HTF_BIAS":     8,
    "INDICATOR":    7,
    "FIBONACCI":    7,
    "SR":           6,
    "KILLZONE":     6,
    "CANDLE":       5,
    "VOLUME":       5,
    "BILLWILLIAMS": 4,
    "SESSION":      3,
    "BTC":         3,
}

# Patterns to de-prioritize (too noisy, low forward win rate)
DEPRIORITIZED = {
    "Doji", "Inside Bar (Compression)", "Bullish Exhaustion", "Bearish Exhaustion",
    "Price Above EMA200", "Price Below EMA200", "ADX Weak/Ranging",
    "BB Squeeze (Breakout Imminent)", "CCI Oversold", "CCI Overbought",
    "Parabolic SAR",
}

def rank_patterns(patterns: list) -> list:
    """
    Ranks patterns by quality and returns top N.
    Priority: grade A > B > C > D, then ptype priority, then confidence.
    """
    grade_order = {"A": 4, "B": 3, "C": 2, "D": 1, "X": 0}

    def score(p):
        g = getattr(p, "_grade", "C")
        ptype_score = PTYPE_PRIORITY.get(p.ptype.value, 5)
        dedup_penalty = -5 if p.name in DEPRIORITIZED else 0
        return grade_order.get(g, 0) * 1000 + ptype_score * 10 + p.confidence + dedup_penalty

    return sorted(patterns, key=score, reverse=True)


# ─────────────────────────────────────────────────────────────────
#  MASTER SIGNAL FILTER
# ─────────────────────────────────────────────────────────────────

class SignalFilter:
    """
    Drop-in signal filter for BTCUSDScanner.

    Usage:
        sf = SignalFilter(min_confidence=72, min_grade="B")
        ...
        # Instead of filtering in scanner.py:
        filtered_results = sf.process(scan_results, htf_dfs)
        # filtered_results has same shape as scan_results
    """

    def __init__(self, min_confidence: float = 72.0, min_grade: str = "B",
                 max_per_tf_per_side: int = 2, dedup_window_min: int = 15):
        if not finite_number(min_confidence) or not isinstance(min_grade, str):
            raise ValueError("Invalid signal-filter configuration")
        min_confidence = finite_float(min_confidence, "Signal-filter configuration confidence")
        min_grade = min_grade.upper()
        if (
            not np.isfinite(min_confidence) or not 0 <= min_confidence <= 100
            or min_grade not in {"A", "B", "C", "D"}
            or not isinstance(max_per_tf_per_side, int)
            or isinstance(max_per_tf_per_side, bool)
            or max_per_tf_per_side < 1
        ):
            raise ValueError("Invalid signal-filter configuration")
        self.min_conf  = min_confidence
        self.min_grade = min_grade
        self.max_each  = max_per_tf_per_side
        self.dedup     = SignalDedup(dedup_window_min)
        self._grade_order = {"A": 4, "B": 3, "C": 2, "D": 1, "X": 0}

    def process(
        self,
        scan_results: dict,
        htf_dfs: dict,
        *,
        as_of: Optional[datetime] = None,
        apply_dedup: bool = True,
    ) -> dict:
        """
        scan_results: {tf: [Pattern, ...]}
        htf_dfs:      {"H1": df, "H4": df}  — can have None values
        Returns filtered {tf: [Pattern, ...]}
        """
        if not isinstance(scan_results, dict) or not isinstance(htf_dfs, dict) or not isinstance(apply_dedup, bool):
            raise ValueError("Invalid signal-filter process controls")
        evidence_records(scan_results)  # Validate outer collection shape.
        # 1. Build HTF bias from H1 + H4 data
        df_h1 = htf_dfs.get("H1")
        df_h4 = htf_dfs.get("H4")
        htf_bias = compute_htf_bias(df_h1, df_h4)

        # 2. Determine regime from H1 (most reliable)
        regime = compute_regime(df_h1) if df_h1 is not None and len(df_h1) > 50 else {
            "name": "NEUTRAL", "atr": 15, "sl_mult": 1.5, "tp_mult": 3.0
        }

        # 3. Check killzone
        kz_active, kz_name = in_killzone(as_of)

        filtered = {}
        for tf, patterns in scan_results.items():
            if not patterns:
                filtered[tf] = []
                continue

            upgraded = []
            for p in patterns:
                # Skip neutral signals unless they're informational
                from patterns import Direction
                if not isinstance(getattr(p, "direction", None), Direction) or p.direction == Direction.NEUTRAL:
                    continue
                if getattr(p, "timeframe", None) != tf:
                    continue

                # Skip already-deprioritized noisy patterns outright
                if isinstance(getattr(p, "name", None), str) and p.name in DEPRIORITIZED:
                    continue

                # Recalibrate confidence
                new_conf, grade, block_reason, score_components = (
                    recalibrate_confidence_detailed(
                    p, htf_bias, regime, kz_active, kz_name
                    )
                )

                if block_reason:
                    continue  # HTF gate blocked this signal

                # Adjust SL/TP for regime
                new_sl, new_tp = adjust_sl_tp(p, regime)

                # Clone pattern with upgraded values
                import copy
                up = copy.copy(p)
                up.confidence = new_conf
                up.stop_loss  = new_sl
                up.take_profit = new_tp
                up._grade     = grade
                up._score_semantics = "ranking_score_not_probability"
                up._score_components = score_components
                up.notes      = f"[Grade {grade} | HTF={htf_bias['bias']} str={htf_bias['strength']} | Regime={regime['name']} | {'KZ:'+kz_name if kz_active else 'No KZ'}] " + up.notes

                upgraded.append(up)

            # 4. Filter by min confidence and grade
            min_grade_val = self._grade_order.get(self.min_grade, 2)
            qualified = [
                p for p in upgraded
                if p.confidence >= self.min_conf
                and self._grade_order.get(getattr(p, "_grade", "C"), 0) >= min_grade_val
            ]

            # 5. Rank and limit per side
            ranked = rank_patterns(qualified)

            from patterns import Direction
            bulls = [p for p in ranked if p.direction == Direction.BULLISH][:self.max_each]
            bears = [p for p in ranked if p.direction == Direction.BEARISH][:self.max_each]
            best  = bulls + bears

            # 6. Dedup: only emit if not duplicate in this 15-min window
            final = []
            for p in best:
                if not apply_dedup:
                    final.append(p)
                elif not self.dedup.is_duplicate(p, as_of):
                    self.dedup.register(p, as_of)
                    final.append(p)

            filtered[tf] = final

        return filtered, htf_bias, regime, kz_active, kz_name


# ─────────────────────────────────────────────────────────────────
#  MULTI-TIMEFRAME CONFLUENCE SCORER  (upgraded version)
# ─────────────────────────────────────────────────────────────────

def compute_mtf_confluence(scan_results: dict, htf_bias: dict) -> dict:
    """
    Independent-group MTF confluence.

    Multiple indicators derived from the same prices count once per evidence
    group, preventing detector quantity from manufacturing conviction.
    """
    from patterns import Direction

    bull_count = 0; bear_count = 0
    tf_votes   = {}

    for tf, records in evidence_records(scan_results).items():
        tb = max((confidence for side, _, confidence, _ in records if side == "BUY"), default=0)
        ts = max((confidence for side, _, confidence, _ in records if side == "SELL"), default=0)
        bull_count += sum(side == "BUY" for side, _, _, _ in records)
        bear_count += sum(side == "SELL" for side, _, _, _ in records)
        tf_votes[tf] = "BUY" if tb > ts else "SELL" if ts > tb else "NEUTRAL"

    from strategy_voter import vote
    decision = vote(scan_results, min_groups=2)
    if decision.side == "BUY":
        bias = "BULLISH"
    elif decision.side == "SELL":
        bias = "BEARISH"
    else:
        bias = "MIXED" if (bull_count or bear_count) else "NEUTRAL"
    g = decision.reason
    score = round(abs(decision.score) * 100)

    return {
        "bias": bias, "score": score, "buy": bull_count, "sell": bear_count,
        "guidance": g, "tf_votes": tf_votes, "htf_bias": htf_bias,
        "independent_groups": decision.groups,
        "agreeing_groups": decision.agreeing_groups,
        "conflict": decision.conflict,
        "buy_group_score": round(decision.buy_score, 4),
        "sell_group_score": round(decision.sell_score, 4),
    }


# ─────────────────────────────────────────────────────────────────
#  TRADE QUALITY REPORT  (printed to console / shown in dashboard)
# ─────────────────────────────────────────────────────────────────

def format_signal_report(pattern, htf_bias: dict, regime: dict,
                          kz_active: bool, kz_name: str) -> str:
    grade = getattr(pattern, "_grade", "?")
    stars = {"A": "★★★", "B": "★★☆", "C": "★☆☆", "D": "☆☆☆"}.get(grade, "?")
    kz_str = f"✅ {kz_name}" if kz_active else "⚠️ Outside KZ"

    lines = [
        f"╔═══════════════════════════════════════════",
        f"║ {stars} Grade {grade}  |  {pattern.timeframe}  |  {pattern.signal}",
        f"║ {pattern.name}",
        f"╠═══════════════════════════════════════════",
        f"║ Confidence : {pattern.confidence:.0f}%",
        f"║ Entry      : {pattern.entry:.2f}",
        f"║ Stop Loss  : {pattern.stop_loss:.2f}  (Risk: {abs(pattern.entry-pattern.stop_loss):.2f})",
        f"║ Take Profit: {pattern.take_profit:.2f}  (R:R {pattern.rr})",
        f"╠═══════════════════════════════════════════",
        f"║ HTF Bias   : {htf_bias['bias']} (strength {htf_bias['strength']}/10)",
        f"║ Regime     : {regime['name']}  (ATR={regime['atr']:.1f})",
        f"║ Session    : {kz_str}",
        f"╠═══════════════════════════════════════════",
        f"║ {pattern.notes[:120]}",
        f"╚═══════════════════════════════════════════",
    ]
    return "\n".join(lines)
