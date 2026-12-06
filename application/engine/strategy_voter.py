"""Independent evidence-group voting to reduce correlated confirmations."""

from __future__ import annotations

from dataclasses import dataclass
import math
from runtime_utils import finite_number


GROUPS = {
    "SMC": "STRUCTURE", "SR": "STRUCTURE", "CHART": "STRUCTURE",
    "INDICATOR": "MOMENTUM", "BILLWILLIAMS": "MOMENTUM",
    "CANDLE": "CANDLE", "VOLUME": "VOLUME",
    "HTF_BIAS": "MACRO", "PROBABILITY": "MACRO",
    "FIBONACCI": "LEVELS", "KILLZONE": "SESSION",
    "SESSION": "SESSION", "BTC": "SESSION",
    "BTC_DERIVATIVES": "DERIVATIVES", "BTC_FLOW": "MACRO",
}

WEIGHTS = {
    "STRUCTURE": 1.4, "MACRO": 1.4, "MOMENTUM": 1.0,
    "VOLUME": 1.0, "DERIVATIVES": 1.2, "CANDLE": 0.8, "LEVELS": 0.8, "SESSION": 0.5,
}


@dataclass(frozen=True)
class VoteResult:
    side: str
    score: float
    buy_score: float
    sell_score: float
    agreeing_groups: int
    conflict: bool
    groups: dict
    reason: str


def evidence_records(results):
    """Return only recognized positive finite evidence; invalid candidates skip.

    Invalid outer/collection shape is a caller error, not an empty vote. No
    unknown detector category can manufacture an independent OTHER group.
    """
    if not isinstance(results, dict):
        raise ValueError("Evidence results must be a mapping")
    records = {}
    for timeframe, patterns in results.items():
        if not isinstance(patterns, (list, tuple)):
            raise ValueError("Evidence pattern collections must be lists or tuples")
        rows = []
        for pattern in patterns:
            try:
                side = pattern.signal
                category = pattern.ptype.value
                confidence = pattern.confidence
                if (not isinstance(side, str) or side not in {"BUY", "SELL"}
                        or not isinstance(category, str) or category not in GROUPS
                        or not finite_number(confidence) or not 0 < confidence <= 100):
                    continue
                group = GROUPS[category]
                strength = float(confidence)/100 * WEIGHTS[group]
                if not math.isfinite(strength) or strength <= 0:
                    continue
            except (AttributeError, TypeError, ValueError, OverflowError):
                continue
            rows.append((side, group, float(confidence), strength))
        records[timeframe] = rows
    return records


def vote(results: dict, min_groups=2) -> VoteResult:
    if (not isinstance(min_groups, int) or not finite_number(min_groups)
            or min_groups < 1):
        raise ValueError("Minimum evidence groups must be a finite positive integer")
    evidence = {"BUY": {}, "SELL": {}}
    for rows in evidence_records(results).values():
        for side, group, _confidence, strength in rows:
            evidence[side][group] = max(evidence[side].get(group, 0), strength)
    buy = sum(evidence["BUY"].values())
    sell = sum(evidence["SELL"].values())
    if buy == sell == 0:
        return VoteResult("WAIT", 0, 0, 0, 0, False, evidence, "No evidence")
    side = "BUY" if buy > sell else "SELL"
    winning, losing = (buy, sell) if side == "BUY" else (sell, buy)
    groups = len(evidence[side])
    conflict = losing >= winning * 0.65
    margin = (winning - losing) / max(winning + losing, 1e-9)
    if groups < min_groups:
        return VoteResult("WAIT", margin, buy, sell, groups, conflict, evidence,
                          f"Only {groups} independent evidence group(s)")
    if conflict:
        return VoteResult("WAIT", margin, buy, sell, groups, True, evidence,
                          "Opposing evidence is too strong")
    return VoteResult(side, margin, buy, sell, groups, False, evidence,
                      f"{groups} independent groups support {side}")