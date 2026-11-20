"""Route strategy families to market regimes instead of running everything."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping


@dataclass(frozen=True)
class RouteDecision:
    allowed: bool
    reason: str


class RegimeRouter:
    TREND_TYPES = {"SMC", "CHART", "INDICATOR", "HTF_BIAS", "PROBABILITY"}
    RANGE_TYPES = {"SR", "CANDLE", "SMC", "FIBONACCI", "PROBABILITY"}
    VOLATILE_TYPES = {"SMC", "HTF_BIAS", "PROBABILITY"}
    BREAKOUT_WORDS = {"breakout", "trendline break", "continuation", "ema stack"}
    REGIMES = {"TRENDING_UP", "TRENDING_DOWN", "RANGING", "VOLATILE", "NEUTRAL"}
    PATTERN_TYPES = TREND_TYPES | RANGE_TYPES | VOLATILE_TYPES | {
        "CANDLE", "VOLUME", "BILLWILLIAMS", "SESSION", "BTC",
        "BTC_DERIVATIVES", "BTC_FLOW", "KILLZONE", "FIBONACCI", "SR",
    }

    def evaluate(self, pattern, regime: dict) -> RouteDecision:
        try:
            if not isinstance(regime, Mapping):
                raise ValueError("Regime metadata must be a mapping")
            raw_name = regime["name"]
            raw_ptype = pattern.ptype.value
            raw_grade = getattr(pattern, "_grade", "C")
            raw_pattern_name = pattern.name
            if (not all(isinstance(value, str) for value in
                        (raw_name, raw_ptype, raw_grade, raw_pattern_name))
                    or not raw_pattern_name.strip()):
                raise ValueError("Routing identities must be text; pattern name must be nonblank")
            name = raw_name.upper()
            ptype = raw_ptype.upper()
            grade = raw_grade.upper()
            lowered = raw_pattern_name.lower()
        except (AttributeError, KeyError, TypeError, ValueError):
            return RouteDecision(False, "Malformed regime or pattern metadata")
        if name not in self.REGIMES:
            return RouteDecision(False, f"Unsupported regime: {name}")
        if ptype not in self.PATTERN_TYPES:
            return RouteDecision(False, f"Unsupported pattern type: {ptype}")
        if grade not in {"A", "B", "C", "D"}:
            return RouteDecision(False, f"Invalid pattern grade: {grade}")
        if name in {"TRENDING_UP", "TRENDING_DOWN"} and ptype not in self.TREND_TYPES:
            return RouteDecision(False, f"{ptype} disabled in {name}")
        if name == "RANGING":
            if ptype not in self.RANGE_TYPES:
                return RouteDecision(False, f"{ptype} disabled in range")
            if any(word in lowered for word in self.BREAKOUT_WORDS):
                return RouteDecision(False, "Breakout-style pattern disabled in range")
        if name == "VOLATILE":
            if grade != "A":
                return RouteDecision(False, "Volatile regime requires Grade A")
            if ptype not in self.VOLATILE_TYPES:
                return RouteDecision(False, f"{ptype} disabled in volatile regime")
        return RouteDecision(True, f"{ptype} allowed in {name}")

    def filter_results(self, results: dict, regime: dict):
        if not isinstance(results, Mapping):
            raise ValueError("Routing results must be a timeframe mapping")
        routed, reasons = {}, []
        for tf, patterns in results.items():
            if not isinstance(tf, str) or not tf.strip():
                raise ValueError("Routing timeframe labels must be nonblank text")
            if isinstance(patterns, (str, bytes, Mapping)):
                raise ValueError("Routing buckets must be pattern iterables, not text or mappings")
            try:
                iterator = iter(patterns)
            except TypeError as exc:
                raise ValueError("Routing buckets must be pattern iterables") from exc
            routed[tf] = []
            for pattern in iterator:
                decision = self.evaluate(pattern, regime)
                try:
                    label = getattr(pattern, "name", None)
                except (AttributeError, KeyError, TypeError, ValueError):
                    label = None
                if not isinstance(label, str) or not label.strip():
                    label = "<invalid pattern>"
                reasons.append({
                    "timeframe": tf,
                    "pattern": label,
                    "allowed": decision.allowed,
                    "reason": decision.reason,
                })
                if decision.allowed:
                    routed[tf].append(pattern)
        return routed, reasons