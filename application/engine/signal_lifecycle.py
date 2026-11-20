"""Real-time signal lifecycle and entry qualification.

Technical context is not an entry.  This module keeps persistent conditions
(trend, S/R proximity, RSI extremes, zones, bias, etc.) on the watchlist and
allows only fresh, closed-candle confirmation events to become actionable.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
import copy
import math
from typing import Any
from runtime_utils import aware_utc, finite_number
from strategy_voter import GROUPS


TIMEFRAME_SECONDS = {
    "M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600,
    "H4": 14400, "D1": 86400, "W1": 604800,
}
MAX_AGE_BARS = {"M1": 3, "M5": 3, "M15": 3, "M30": 3,
                "H1": 3, "H4": 2, "D1": 2, "W1": 1}

CONTEXT_TYPES = {
    "HTF_BIAS", "FIBONACCI", "SESSION", "KILLZONE", "BTC",
    "BTC_DERIVATIVES", "BTC_FLOW", "PROBABILITY",
}
CONFIRMATION_TERMS = (
    "engulfing", "morning star", "evening star", "piercing line",
    "dark cloud", "pin bar", "shooting star", "hammer",
    "three white soldiers", "three black crows", "marubozu",
    "crossover", " cross", "oversold exit", "overbought exit",
    "momentum shift", "swing failure", "inside bar breakout",
    "trendline break retest", "volume reversal", "liquidity sweep",
    "breakout retest", "rejection",
)
WATCHLIST_TERMS = (
    "watch for", "await ", "bias", "market structure", "hh/hl", "lh/ll",
    "order block", "fair value gap", " fvg", "ote", "magnet",
    "price above", "price below", "bullish stack", "bearish stack",
    "overbought", "oversold", "band touch", "strong trend",
)


def _seconds_between(
    later: datetime | None, earlier: datetime | None
) -> float | None:
    try:
        return (aware_utc(later, "Evaluation timestamp") -
                aware_utc(earlier, "Signal timestamp")).total_seconds()
    except ValueError:
        return None


def evaluate_signal(
    *,
    direction: str,
    entry: float,
    stop_loss: float,
    take_profit: float,
    market_price: float,
    timeframe: str,
    signal_time: datetime | None = None,
    as_of: datetime | None = None,
    min_live_rr: float = 1.25,
    max_adverse_r: float = 0.50,
) -> dict[str, Any]:
    """Classify a signal as current, active, retest-ready, or expired."""
    if not isinstance(direction, str):
        return {"accepted":False,"status":"INVALID","reason":"Signal direction must be text"}
    direction = direction.upper()
    if direction not in {"BULLISH", "BEARISH"}:
        return {
            "accepted": False, "status": "CONTEXT",
            "reason": "Non-directional context is not an entry",
            "age_seconds": 0, "live_rr": None,
        }

    if not all(finite_number(v) and v > 0 for v in (entry, stop_loss, take_profit, market_price)):
        return {"accepted": False, "status": "INVALID", "reason": "Price geometry requires finite positive real numbers"}
    entry, stop_loss, take_profit, market_price = map(float, (entry, stop_loss, take_profit, market_price))
    if not isinstance(timeframe, str) or timeframe not in TIMEFRAME_SECONDS:
        return {"accepted": False, "status": "INVALID", "reason": "Unsupported signal timeframe"}
    if (not finite_number(min_live_rr) or min_live_rr <= 0
            or not finite_number(max_adverse_r) or max_adverse_r < 0):
        return {"accepted": False, "status": "INVALID", "reason": "Lifecycle thresholds are invalid"}
    min_live_rr, max_adverse_r = float(min_live_rr), float(max_adverse_r)
    age_seconds = _seconds_between(as_of, signal_time)
    if age_seconds is None:
        return {"accepted": False, "status": "INVALID",
                "reason": "Signal and evaluation timestamps must be timezone-aware and UTC-representable"}
    if age_seconds < 0:
        return {"accepted": False, "status": "NOT_CLOSED",
                "reason": "Signal timestamp is in the future",
                "seconds_to_signal": round(abs(age_seconds))}
    age_seconds = max(0.0, age_seconds)
    max_bars = MAX_AGE_BARS[timeframe]
    max_age = TIMEFRAME_SECONDS[timeframe] * max_bars
    if age_seconds > max_age:
        return {
            "accepted": False, "status": "EXPIRED",
            "reason": f"Signal is older than {max_bars} closed bars",
            "age_seconds": round(age_seconds),
        }

    if direction == "BULLISH":
        if not (stop_loss < entry < take_profit):
            return {"accepted": False, "status": "INVALID", "reason": "Invalid BUY geometry"}
        if market_price <= stop_loss:
            return {"accepted": False, "status": "STOPPED", "reason": "Stop level already passed"}
        if market_price >= take_profit:
            return {"accepted": False, "status": "TARGET_PASSED", "reason": "Target already passed"}
        adverse_r = max(0.0, entry - market_price) / (entry - stop_loss)
        live_risk = market_price - stop_loss
        remaining_reward = take_profit - market_price
        favorable = market_price > entry
    else:
        if not (take_profit < entry < stop_loss):
            return {"accepted": False, "status": "INVALID", "reason": "Invalid SELL geometry"}
        if market_price >= stop_loss:
            return {"accepted": False, "status": "STOPPED", "reason": "Stop level already passed"}
        if market_price <= take_profit:
            return {"accepted": False, "status": "TARGET_PASSED", "reason": "Target already passed"}
        adverse_r = max(0.0, market_price - entry) / (stop_loss - entry)
        live_risk = stop_loss - market_price
        remaining_reward = market_price - take_profit
        favorable = market_price < entry

    if not all(math.isfinite(v) and v >= 0 for v in (adverse_r, live_risk, remaining_reward)) or live_risk <= 0:
        return {"accepted": False, "status": "INVALID", "reason": "Derived lifecycle geometry is non-finite or invalid"}
    if adverse_r > max_adverse_r:
        return {
            "accepted": False, "status": "INVALIDATED",
            "reason": f"Price moved {adverse_r:.2f}R against the setup",
            "age_seconds": round(age_seconds),
        }

    live_rr = remaining_reward / live_risk if live_risk > 0 else 0.0
    if not math.isfinite(live_rr):
        return {"accepted": False, "status": "INVALID", "reason": "Derived live R:R is non-finite"}
    if live_rr < min_live_rr:
        return {
            "accepted": False, "status": "TOO_LATE",
            "reason": f"Only {live_rr:.2f}R reward remains from current price",
            "age_seconds": round(age_seconds), "live_rr": round(live_rr, 2),
        }

    original_risk = abs(entry - stop_loss)
    entry_distance_r = abs(market_price - entry) / original_risk
    if not math.isfinite(entry_distance_r):
        return {"accepted": False, "status": "INVALID", "reason": "Derived entry distance is non-finite"}
    if entry_distance_r <= 0.20:
        status = "NOW"
    elif favorable:
        status = "ACTIVE"
    else:
        status = "RETEST"

    reasons = {
        "NOW": "Price remains close to the intended entry",
        "ACTIVE": "Moving toward target with sufficient reward remaining",
        "RETEST": "Valid for a near-term retest",
    }
    return {
        "accepted": True, "status": status, "reason": reasons[status],
        "age_seconds": round(age_seconds), "live_rr": round(live_rr, 2),
        "entry_distance_r": round(entry_distance_r, 2),
    }


def _ptype_name(pattern) -> str:
    ptype = getattr(pattern, "ptype", "")
    return str(getattr(ptype, "value", ptype)).upper()


def entry_policy(pattern) -> tuple[str, str]:
    """Return (policy, reason) without pretending context is an entry."""
    mode = getattr(pattern, "entry_mode", "MARKET_NEXT_OPEN")
    name, notes = getattr(pattern, "name", None), getattr(pattern, "notes", "")
    if (not isinstance(mode, str) or not isinstance(name, str) or not name.strip()
            or not isinstance(notes, str) or _ptype_name(pattern) not in GROUPS):
        return "WATCHLIST", "Malformed or unregistered entry-policy metadata"
    explicit = mode.upper()
    if explicit not in {"", "MARKET_NEXT_OPEN", "CONFIRMED_MARKET", "TRIGGERED_MARKET", "SETUP_ONLY", "WATCHLIST", "LIMIT_RETEST"}:
        return "WATCHLIST", "Unsupported entry mode; refusing name-based confirmation fallback"
    if explicit in {"CONFIRMED_MARKET", "TRIGGERED_MARKET"}:
        return "CONFIRMED_MARKET", "Detector explicitly supplied a confirmed entry event"
    if explicit in {"SETUP_ONLY", "WATCHLIST", "LIMIT_RETEST"}:
        return "WATCHLIST", "Detector explicitly marks this as a setup/watchlist item"

    # Metadata was validated before policy dispatch.
    name_text = name.lower()
    text = f"{name} {notes}".lower()
    ptype = _ptype_name(pattern)

    # The separately defined PB playbooks all require a completed rejection,
    # recovery, sweep, breakout, or retest candle in their detector logic.
    if name.startswith("PB:"):
        return "CONFIRMED_MARKET", "Playbook confirmation completed on the latest closed candle"
    if ptype in CONTEXT_TYPES:
        return "WATCHLIST", f"{ptype} is contextual evidence, not an entry trigger"
    # Confirmation language in a detector name identifies the event itself.
    # The same words in notes such as "watch for rejection" are instructions
    # to wait and must not turn a static level into a trade.
    if ptype == "CANDLE" and any(
        term in name_text for term in CONFIRMATION_TERMS
    ):
        return "CONFIRMED_MARKET", "Latest closed candle supplied a discrete confirmation"
    if any(term in name_text for term in CONFIRMATION_TERMS):
        return "CONFIRMED_MARKET", "A discrete closed-candle trigger was detected"
    if any(term in text for term in WATCHLIST_TERMS):
        return "WATCHLIST", "Condition describes context or an unconfirmed area"
    return "WATCHLIST", "Persistent technical condition has no discrete entry trigger"


def filter_confirmed_entries(patterns) -> tuple[list, list[dict[str, Any]]]:
    """Keep only discrete entry events for historical execution simulation."""
    confirmed, rejected = [], []
    if patterns is not None and not isinstance(patterns, (list, tuple)):
        raise ValueError("Entry candidates must be a list or tuple")
    for pattern in patterns or []:
        policy, reason = entry_policy(pattern)
        if policy == "CONFIRMED_MARKET":
            confirmed.append(pattern)
        else:
            rejected.append({
                "pattern": _text_label(getattr(pattern, "name", "")),
                "timeframe": _text_label(getattr(pattern, "timeframe", "")),
                "policy": policy,
                "status": "WATCHLIST",
                "reason": reason,
            })
    return confirmed, rejected


def _text_label(value, default=""):
    return value if isinstance(value, str) else default


def _validate_signal_map(results):
    if not isinstance(results, dict):
        raise ValueError("Signal results must be a timeframe mapping")
    if any(not isinstance(tf, str) or tf not in TIMEFRAME_SECONDS
           or not isinstance(rows, (list, tuple)) for tf, rows in results.items()):
        raise ValueError("Signal results require supported timeframes and list/tuple candidates")


def partition_entry_candidates(scan_results: dict) -> tuple[dict, list[dict[str, Any]]]:
    """Remove context before confidence ranking and per-side top-N limits."""
    _validate_signal_map(scan_results)
    candidates, watchlist = {}, []
    for timeframe, patterns in scan_results.items():
        matching = []
        for pattern in patterns:
            if getattr(pattern, "timeframe", None) != timeframe:
                watchlist.append({"pattern":_text_label(getattr(pattern, "name", "")),
                    "timeframe":timeframe,"policy":"WATCHLIST","status":"INVALID",
                    "reason":"Pattern timeframe disagrees with its batch label"})
            else:
                matching.append(pattern)
        candidates[timeframe], rejected = filter_confirmed_entries(matching)
        watchlist.extend(rejected)
    return candidates, watchlist


def _signal_close_time(pattern) -> datetime | None:
    try:
        timestamp = aware_utc(getattr(pattern, "timestamp", None), "Confirmation timestamp")
        timeframe = getattr(pattern, "timeframe", None)
        if not isinstance(timeframe, str) or timeframe not in TIMEFRAME_SECONDS:
            return None
        # Timedeltas represent elapsed candle durations, not local wall time.
        return timestamp + timedelta(seconds=TIMEFRAME_SECONDS[timeframe])
    except (ValueError, TypeError, OverflowError):
        return None


def _signed_seconds_between(later: datetime, earlier: datetime) -> float:
    return (aware_utc(later, "Evaluation timestamp") -
            aware_utc(earlier, "Confirmation close")).total_seconds()


def qualify_live_pattern(
    pattern,
    *,
    bid: float,
    ask: float,
    as_of: datetime,
    min_live_rr: float = 1.80,
    max_gap_r: float = 0.20,
) -> tuple[Any | None, dict[str, Any]]:
    """Convert a fresh confirmation into an executable-price advisory signal.

    Returns a copied/rebased pattern only when a confirmed setup is still
    realistically enterable.  Original technical stop and target levels are
    preserved.
    """
    policy, policy_reason = entry_policy(pattern)
    raw_setup = getattr(pattern, "_setup_entry", getattr(pattern, "entry", None))
    base = {
        "policy": policy, "policy_reason": policy_reason,
        "setup_entry": float(raw_setup) if finite_number(raw_setup) and raw_setup > 0 else None,
    }
    if policy != "CONFIRMED_MARKET":
        return None, {**base, "accepted": False, "status": "WATCHLIST",
                      "reason": policy_reason}

    timeframe = getattr(pattern, "timeframe", None)
    if not isinstance(timeframe, str) or timeframe not in TIMEFRAME_SECONDS:
        return None, {**base,"accepted":False,"status":"INVALID","reason":"Unsupported signal timeframe"}
    try:
        as_of = aware_utc(as_of, "Live evaluation timestamp")
        aware_utc(getattr(pattern, "timestamp", None), "Confirmation timestamp")
    except ValueError as exc:
        return None, {**base,"accepted":False,"status":"INVALID","reason":str(exc)}
    if (not all(finite_number(value) and value > 0 for value in (bid, ask)) or ask < bid
            or not finite_number(min_live_rr) or min_live_rr <= 0
            or not finite_number(max_gap_r) or max_gap_r < 0):
        return None, {**base,"accepted":False,"status":"INVALID","reason":"Executable quote or lifecycle thresholds are invalid"}
    bid, ask, min_live_rr, max_gap_r = map(float, (bid, ask, min_live_rr, max_gap_r))
    side = getattr(pattern, "signal", None)
    direction = getattr(getattr(pattern, "direction", None), "value", getattr(pattern, "direction", None))
    confidence = getattr(pattern, "confidence", None)
    if (not isinstance(side, str) or side not in {"BUY", "SELL"}
            or not isinstance(direction, str)
            or direction != ("BULLISH" if side == "BUY" else "BEARISH")
            or not finite_number(confidence) or not 0 < confidence <= 100):
        return None, {**base,"accepted":False,"status":"INVALID","reason":"Signal side/direction or confidence is invalid"}
    market_price = ask if side == "BUY" else bid
    raw_stop, raw_target = getattr(pattern, "stop_loss", None), getattr(pattern, "take_profit", None)
    if not all(finite_number(value) and value > 0 for value in (raw_setup, raw_stop, raw_target)):
        return None, {**base,"accepted":False,"status":"INVALID","reason":"Entry geometry requires finite positive real numbers"}
    setup_entry, stop, target = map(float, (raw_setup, raw_stop, raw_target))
    if not (stop < setup_entry < target if side == "BUY" else target < setup_entry < stop):
        return None, {**base,"accepted":False,"status":"INVALID","reason":"Invalid directional setup geometry"}

    close_time = _signal_close_time(pattern)
    tf_seconds = TIMEFRAME_SECONDS[timeframe]
    # "Next open" means shortly after the confirming candle closes—not at any
    # arbitrary price for the rest of a large timeframe.
    entry_window = min(300.0, max(15.0, tf_seconds * 0.25))
    if close_time is None:
        return None, {
            **base, "accepted": False, "status": "INVALID",
            "reason": "Confirmation close timestamp is missing or unrepresentable",
        }
    delay = _signed_seconds_between(as_of, close_time)
    if delay < 0.0:
        return None, {
            **base, "accepted": False, "status": "NOT_CLOSED",
            "reason": "Confirmation candle has not closed yet",
            "seconds_to_close": round(abs(delay)),
        }
    if delay > entry_window:
        return None, {
            **base, "accepted": False, "status": "MISSED",
            "reason": f"Confirmation entry window expired after {entry_window:.0f}s",
            "delay_seconds": round(delay),
        }

    risk = abs(setup_entry - stop)
    if risk <= 0:
        return None, {**base, "accepted": False, "status": "INVALID",
                      "reason": "Entry and stop are identical"}
    gap_r = abs(market_price - setup_entry) / risk
    if not math.isfinite(gap_r):
        return None, {**base,"accepted":False,"status":"INVALID","reason":"Derived entry gap is non-finite"}
    if gap_r > max_gap_r:
        return None, {
            **base, "accepted": False, "status": "MISSED",
            "reason": f"Executable price is {gap_r:.2f}R from the confirmed entry",
            "gap_r": round(gap_r, 3), "executable_entry": market_price,
        }

    direction = "BULLISH" if side == "BUY" else "BEARISH"
    live = evaluate_signal(
        direction=direction, entry=setup_entry, stop_loss=stop,
        take_profit=target, market_price=market_price,
        timeframe=str(getattr(pattern, "timeframe", "")),
        signal_time=close_time, as_of=as_of, min_live_rr=min_live_rr,
        max_adverse_r=max_gap_r,
    )
    if not live.get("accepted"):
        return None, {**base, **live, "executable_entry": market_price,
                      "gap_r": round(gap_r, 3)}

    executable = copy.copy(pattern)
    executable._setup_entry = setup_entry
    executable.entry = market_price  # Feed already supplies broker-native precision.
    executable._lifecycle = {
        **base, **live, "accepted": True, "status": "ACTIONABLE",
        "reason": "Fresh closed-candle confirmation; executable price remains inside tolerance",
        "executable_entry": market_price,
        "gap_r": round(gap_r, 3), "entry_window_seconds": round(entry_window),
    }
    return executable, executable._lifecycle


def partition_live_signals(
    filtered: dict,
    *,
    bid: float,
    ask: float,
    as_of: datetime,
) -> tuple[dict, list[dict[str, Any]]]:
    """Split filtered technical evidence into actionable signals and watchlist."""
    _validate_signal_map(filtered)
    actionable = {}
    watchlist = []
    for tf, patterns in filtered.items():
        actionable[tf] = []
        for pattern in patterns:
            if getattr(pattern, "timeframe", None) != tf:
                live, decision = None, {"accepted":False,"status":"INVALID",
                    "reason":"Pattern timeframe disagrees with its batch label"}
            else:
                live, decision = qualify_live_pattern(pattern, bid=bid, ask=ask, as_of=as_of)
            decision = {
                **decision, "timeframe": tf,
                "pattern": _text_label(getattr(pattern, "name", "")),
                "side": _text_label(getattr(pattern, "signal", "WATCH"), "WATCH"),
            }
            if live is not None:
                actionable[tf].append(live)
            else:
                watchlist.append(decision)
    return actionable, watchlist