"""Broker-aware, advisory-only risk controls for BTCUSD signals.

This module never places orders.  It converts a qualified signal into a
position-size recommendation and rejects trades that violate configured
limits.  Tick size/value and volume constraints should come from MT5 because
Bitcoin contract specifications differ between brokers.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone, date
import math
import threading
from pathlib import Path
from runtime_utils import resolve_project_path, floor_volume, atomic_json_write, process_file_lock, strict_json_read, finite_number, aware_utc
from typing import Any


@dataclass(frozen=True)
class RiskConfig:
    risk_pct: float = 0.50
    max_daily_loss_pct: float = 2.0
    max_spread_price: float = 100.0
    max_spread_bps: float = 15.0
    min_rr: float = 2.0
    min_cost_adjusted_rr: float = 1.80
    slippage_buffer_price: float = 0.0
    min_stop_atr: float = 0.25
    max_stop_atr: float = 4.0
    allowed_grades: tuple[str, ...] = ("A", "B")


@dataclass(frozen=True)
class TradePlan:
    approved: bool
    reason: str
    symbol: str
    side: str
    entry: float
    stop_loss: float
    take_profit: float
    rr: float
    lots: float
    risk_amount: float
    risk_pct: float
    grade: str
    raw_rr: float = 0.0
    cost_adjusted_rr: float = 0.0
    spread_bps: float = 0.0
    stop_distance: float = 0.0
    stop_atr: float | None = None
    score_semantics: str = "ranking_score_not_probability"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _round_down(value: float, step: float) -> float:
    if step <= 0:
        return value
    return floor_volume(value, step)


class RiskManager:
    """Creates conservative plans from already-filtered signals."""
    _state_lock = threading.RLock()

    def __init__(
        self,
        config: RiskConfig | None = None,
        state_path: str | Path = "data/risk_state.json",
    ):
        if config is not None and not isinstance(config, RiskConfig):
            raise ValueError("Risk configuration must be a RiskConfig or None")
        self.config = RiskConfig() if config is None else config
        self.state_path = resolve_project_path(state_path)
        self._day = None
        self._day_start_equity = None
        self._state_error = None
        self._known_anchor = None
        self._load_state()

    def _load_state(self) -> None:
        self._state_error = None
        known = self._known_anchor
        try:
            data = strict_json_read(self.state_path)
            day = date.fromisoformat(data["day"])
            if day.isoformat() != data["day"] or day > datetime.now(timezone.utc).date():
                raise ValueError("Persisted risk-state day is invalid or in the future")
            anchor = data["day_start_equity"]
            if not finite_number(anchor) or anchor <= 0:
                raise ValueError("Persisted day-start equity must be finite and positive, not a boolean")
            anchor = float(anchor)
            if "updated_utc" in data:
                updated = aware_utc(datetime.fromisoformat(data["updated_utc"]), "Risk-state update time")
                if updated > datetime.now(timezone.utc) or updated.date() != day:
                    raise ValueError("Persisted risk-state update chronology is invalid")
            if known is not None and (day < known[0] or (day == known[0] and anchor != known[1])):
                raise ValueError("Known daily risk anchor was replaced or rolled back; review required")
            self._day, self._day_start_equity = day, anchor
            self._known_anchor = (day, anchor)
        except FileNotFoundError:
            if known is not None:
                self._state_error = "Known daily risk state disappeared; refusing automatic reset"
                self._day, self._day_start_equity = known
            else:
                self._day = self._day_start_equity = None
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
            self._day, self._day_start_equity = known if known is not None else (None, None)
            self._state_error = f"{type(exc).__name__}: {str(exc)[:160]}"

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_json_write(self.state_path, {
            "day": self._day.isoformat(),
            "day_start_equity": self._day_start_equity,
            "updated_utc": datetime.now(timezone.utc).isoformat(),
        })
        self._state_error = None
        self._known_anchor = (self._day, self._day_start_equity)

    def _update_day_anchor(self, equity: float) -> None:
        today = datetime.now(timezone.utc).date()
        if self._day != today or self._day_start_equity is None:
            self._day = today
            self._day_start_equity = equity
            self._save_state()

    def build_plan(
        self,
        pattern,
        *,
        symbol: str,
        equity: float,
        spread: float,
        symbol_spec: dict[str, float] | None,
    ) -> TradePlan:
        raw_grade = getattr(pattern, "_grade", "?")
        raw_side = getattr(pattern, "signal", "WATCH")
        valid_identity = (isinstance(symbol, str) and bool(symbol.strip())
                          and isinstance(raw_grade, str) and isinstance(raw_side, str))
        symbol = symbol.strip() if isinstance(symbol, str) else ""
        grade = raw_grade if isinstance(raw_grade, str) else "?"
        side = raw_side if isinstance(raw_side, str) else "WATCH"
        try:
            prices = (pattern.entry, pattern.stop_loss, pattern.take_profit)
            if not all(finite_number(value) for value in prices):
                raise ValueError("Signal prices must be finite real numbers, not strings or booleans")
            entry, stop, target = map(float, prices)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return TradePlan(
                False, "Signal price geometry is missing or not finite real numbers",
                symbol, side, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                grade,
            )
        raw_risk_distance = abs(entry - stop)
        raw_reward_distance = abs(target - entry)
        raw_rr = (
            raw_reward_distance / raw_risk_distance
            if raw_risk_distance > 0 else 0.0
        )
        rr = raw_rr
        spread_bps = 0.0
        stop_distance = abs(entry - stop)
        stop_atr = None

        def reject(reason: str) -> TradePlan:
            diagnostics = (entry, stop, target, rr, raw_rr, spread_bps, stop_distance)
            invalid = any(not finite_number(x) for x in diagnostics) or (stop_atr is not None and not finite_number(stop_atr))
            def safe(value):
                return float(value) if finite_number(value) else 0.0
            if invalid:
                reason += "; non-finite diagnostic fields replaced by zero placeholders"
            return TradePlan(False, reason, symbol, side, safe(entry), safe(stop), safe(target),
                             safe(rr), 0.0, 0.0, 0.0, grade, safe(raw_rr), safe(rr),
                             safe(spread_bps), safe(stop_distance), safe(stop_atr) if stop_atr is not None else None)

        if not valid_identity:
            return reject("Symbol, grade and side identity must be nonblank/typed text")
        if min(entry, stop, target) <= 0:
            return reject("Signal price geometry requires finite positive prices")

        config_numbers = (
            self.config.risk_pct, self.config.max_daily_loss_pct,
            self.config.max_spread_price, self.config.max_spread_bps,
            self.config.min_rr, self.config.min_cost_adjusted_rr,
            self.config.slippage_buffer_price, self.config.min_stop_atr,
            self.config.max_stop_atr,
        )
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                   and math.isfinite(x) for x in config_numbers):
            return reject("Configured risk limits must be finite numbers, not booleans")
        if not all(finite_number(x) for x in (equity, spread)):
            return reject("Risk inputs must be finite numbers, not strings or booleans")
        supplied_rr = getattr(pattern, "rr", raw_rr)
        if not finite_number(supplied_rr) or supplied_rr <= 0:
            return reject("Signal R:R must be a finite positive real number")
        equity, spread = float(equity), float(spread)
        numeric_inputs = (equity, spread, entry, stop, target, raw_rr)
        if not all(math.isfinite(x) for x in numeric_inputs):
            return reject("Risk inputs must be finite numbers")
        if equity <= 0:
            return reject("Missing or invalid account equity")
        if spread < 0:
            return reject("Spread cannot be negative")
        if not math.isfinite(self.config.risk_pct) or not 0 < self.config.risk_pct <= 10:
            return reject("Configured risk percentage must be greater than 0 and no more than 10")
        safety_values = (
            self.config.max_daily_loss_pct,
            self.config.max_spread_price,
            self.config.max_spread_bps,
            self.config.min_rr,
            self.config.min_cost_adjusted_rr,
            self.config.min_stop_atr,
            self.config.max_stop_atr,
        )
        if not all(math.isfinite(float(x)) for x in safety_values):
            return reject("Configured risk limits must be finite")
        if self.config.max_daily_loss_pct <= 0:
            return reject("Daily loss limit must be greater than zero")
        if self.config.max_spread_price < 0 or self.config.max_spread_bps < 0:
            return reject("Spread limits must be non-negative")
        if self.config.min_rr <= 0 or self.config.min_cost_adjusted_rr <= 0:
            return reject("Minimum R:R limits must be greater than zero")
        if (
            self.config.min_stop_atr < 0
            or self.config.max_stop_atr < self.config.min_stop_atr
        ):
            return reject("ATR stop limits are inconsistent")
        allowed_grades = self.config.allowed_grades
        if (
            not isinstance(allowed_grades, (tuple, list, set))
            or not allowed_grades
            or any(
                not isinstance(value, str)
                or value not in {"A", "B", "C", "D"}
                for value in allowed_grades
            )
        ):
            return reject("Allowed grades must contain valid grade labels")
        with self._state_lock, process_file_lock(self.state_path):
            self._load_state()
            if self._state_error:
                return reject(
                    "Risk state is unreadable or invalid; refusing to reset "
                    f"daily limits automatically ({self._state_error})"
                )
            self._update_day_anchor(equity)
            day_start_equity = self._day_start_equity

        drawdown_pct = max(
            0.0,
            (day_start_equity - equity) / day_start_equity * 100,
        )
        if drawdown_pct >= self.config.max_daily_loss_pct:
            return reject(
                f"Daily equity loss {drawdown_pct:.2f}% reached the "
                f"{self.config.max_daily_loss_pct:.2f}% limit"
            )
        if grade not in self.config.allowed_grades:
            return reject(f"Grade {grade} is below the allowed threshold")
        if side not in ("BUY", "SELL"):
            return reject("Signal is not directional")
        spread_bps = (spread / entry * 10_000) if entry > 0 else float("inf")
        if spread > self.config.max_spread_price:
            return reject(
                f"Spread {spread:.2f} exceeds absolute maximum "
                f"{self.config.max_spread_price:.2f}"
            )
        if spread_bps > self.config.max_spread_bps:
            return reject(
                # Round 127 B3 (Round 119 P2): the actual spread is
                # shown with four decimals — at two decimals a
                # 15.002 bps spread was rejected as "Spread 15.00
                # bps exceeds maximum 15.00 bps", self-contradictory
                # on its face.
                f"Spread {spread_bps:.4f} bps exceeds maximum "
                f"{self.config.max_spread_bps:.2f} bps"
            )
        if side == "BUY" and not (stop < entry < target):
            return reject("Invalid BUY geometry: require SL < entry < TP")
        if side == "SELL" and not (target < entry < stop):
            return reject("Invalid SELL geometry: require TP < entry < SL")
        if raw_rr < self.config.min_rr:
            return reject(
                f"Raw R:R {raw_rr:.2f} is below minimum {self.config.min_rr:.2f}"
            )
        slippage = float(self.config.slippage_buffer_price)
        if not math.isfinite(slippage) or slippage < 0:
            return reject("Slippage buffer must be a finite non-negative price")
        execution_cost = spread + 2 * slippage
        stop_distance = raw_risk_distance + execution_cost
        reward_after_cost = raw_reward_distance - execution_cost
        rr = reward_after_cost / stop_distance if stop_distance > 0 else 0.0
        if reward_after_cost <= 0:
            return reject("Spread/slippage consume the entire planned reward")
        if rr < self.config.min_cost_adjusted_rr:
            return reject(
                f"Cost-adjusted R:R {rr:.2f} is below minimum "
                f"{self.config.min_cost_adjusted_rr:.2f} (raw {raw_rr:.2f})"
            )
        setup_atr = getattr(pattern, "setup_atr", None)
        if setup_atr is not None:
            if not finite_number(setup_atr):
                return reject("Setup ATR must be a finite real positive number, not a boolean")
            try:
                setup_atr = float(setup_atr)
            except (TypeError, ValueError, OverflowError):
                return reject("Setup ATR must be finite and positive when supplied")
            if not math.isfinite(setup_atr) or setup_atr <= 0:
                return reject("Setup ATR must be finite and positive when supplied")
            stop_atr = raw_risk_distance / setup_atr
            if stop_atr < self.config.min_stop_atr:
                return reject(
                    f"Stop distance {stop_atr:.2f} ATR is below minimum "
                    f"{self.config.min_stop_atr:.2f} ATR"
                )
            if stop_atr > self.config.max_stop_atr:
                return reject(
                    f"Stop distance {stop_atr:.2f} ATR exceeds maximum "
                    f"{self.config.max_stop_atr:.2f} ATR"
                )
        if not symbol_spec:
            return reject("Broker symbol specification unavailable")

        if not isinstance(symbol_spec, dict):
            return reject("Broker symbol specification is malformed")
        required_keys = ("trade_tick_size", "volume_min", "volume_max", "volume_step")
        tick_value_raw = symbol_spec.get("trade_tick_value", 0.0)
        tick_loss_raw = symbol_spec.get("trade_tick_value_loss", 0.0)
        raw_spec = tuple(symbol_spec.get(key) for key in required_keys) + (tick_value_raw, tick_loss_raw)
        if not all(finite_number(value) for value in raw_spec):
            return reject("Broker symbol specification is malformed: finite numbers required, not strings or booleans")
        if tick_value_raw < 0 or tick_loss_raw < 0:
            return reject("Broker tick values must be non-negative")
        tick_size, volume_min, volume_max, volume_step = map(float, raw_spec[:4])
        tick_value = float(tick_loss_raw if tick_loss_raw > 0 else tick_value_raw)
        broker_values = (tick_size, tick_value, volume_min, volume_max, volume_step)
        if not all(math.isfinite(x) for x in broker_values):
            return reject("Broker tick-value and volume specifications must be finite")
        if min(broker_values) <= 0:
            return reject("Incomplete broker tick-value or volume specification")
        if volume_max < volume_min or volume_step > volume_max or volume_step < 1e-8:
            return reject("Inconsistent broker volume specification")

        risk_budget = equity * self.config.risk_pct / 100
        risk_per_lot = stop_distance / tick_size * tick_value
        if not all(math.isfinite(x) and x > 0 for x in (risk_budget, risk_per_lot)):
            return reject("Invalid stop distance or tick value")

        raw_lots = risk_budget / risk_per_lot
        if not math.isfinite(raw_lots):
            return reject("Derived broker volume is non-finite")
        lots = _round_down(min(raw_lots, volume_max), volume_step)
        published_lots = round(lots, 8)
        if not math.isclose(published_lots, lots, rel_tol=0, abs_tol=1e-12):
            return reject("Broker volume precision exceeds eight decimal places")
        lots = published_lots
        if lots < volume_min:
            return reject(
                f"Minimum lot {volume_min:g} would exceed the "
                f"{self.config.risk_pct:.2f}% risk budget"
            )

        actual_risk = lots * risk_per_lot
        if not math.isfinite(actual_risk) or actual_risk > risk_budget:
            return reject("Published broker volume exceeds risk budget")
        actual_pct = actual_risk / equity * 100
        if not finite_number(actual_pct) or actual_pct <= 0:
            return reject("Derived risk percentage is non-finite or underflowed to zero")
        return TradePlan(
            True,
            "Qualified advisory plan; manual confirmation required",
            symbol,
            side,
            entry,
            stop,
            target,
            rr,
            round(lots, 8),
            actual_risk,
            actual_pct,
            grade,
            raw_rr,
            rr,
            spread_bps,
            stop_distance,
            stop_atr,
        )


def format_trade_plan(plan: TradePlan) -> str:
    if not plan.approved:
        return f"RISK GATE: BLOCKED — {plan.reason}"
    return (
        f"RISK PLAN: {plan.side} {plan.lots:g} lots | "
        f"risk ${plan.risk_amount:.2f} ({plan.risk_pct:.3f}%) | "
        f"cost-adjusted R:R {plan.cost_adjusted_rr:.2f} "
        f"(raw {plan.raw_rr:.2f}) | spread {plan.spread_bps:.2f} bps | "
        f"MANUAL/PAPER ONLY"
    )