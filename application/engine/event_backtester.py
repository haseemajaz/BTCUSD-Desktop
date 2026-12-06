"""Chronological event backtester with next-bar entries and trading costs."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Callable
import math
import random
from collections import Counter
from datetime import datetime, timezone
import pandas as pd
from signal_lifecycle import entry_policy
from runtime_utils import aware_utc, finite_number, finite_sum, finite_float


@dataclass(frozen=True)
class BacktestConfig:
    warmup_bars: int = 250
    max_hold_bars: int = 48
    min_confidence: float = 72.0
    min_calibrated_probability: float = 0.0
    spread: float = 0.30
    slippage: float = 0.05
    commission_per_lot_per_side: float = 0.0
    lot_size: float = 0.01
    contract_size: float = 100.0
    allow_overlap: bool = False
    conservative_same_bar: bool = True
    level_policy: str = "preserve"  # preserve signal levels or reanchor distances
    spread_column: str | None = None  # optional price-unit spread per bar
    max_spread: float | None = None
    min_calibration_samples: int = 0
    bar_price_basis: str = "mid"  # "mid" for neutral OHLC, "bid" for MT5 charts


@dataclass
class EventTrade:
    signal_time: object
    entry_time: object
    exit_time: object
    side: str
    pattern: str
    confidence: float
    calibrated_probability: float | None
    entry: float
    stop_loss: float
    take_profit: float
    exit_price: float
    exit_reason: str
    holding_bars: int
    pnl_cash: float
    pnl_r: float
    spread_entry: float
    spread_exit: float
    estimated_cost_cash: float

    def to_dict(self):
        return asdict(self)


def _required_columns(df):
    if not isinstance(df, pd.DataFrame):
        raise ValueError("OHLC input must be a DataFrame")
    if not isinstance(df.index, pd.DatetimeIndex):
        raise ValueError("OHLC index must be a DatetimeIndex")
    if df.index.tz is None:
        raise ValueError("OHLC index must be timezone-aware")
    if df.index.hasnans:
        raise ValueError("OHLC index contains missing timestamps")
    if not df.columns.is_unique:
        raise ValueError("OHLC input contains duplicate column labels")
    required = {"Open", "High", "Low", "Close"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"Missing OHLC columns: {sorted(missing)}")
    if not df.index.is_monotonic_increasing:
        raise ValueError("OHLC index must be chronological")
    if df.index.has_duplicates:
        raise ValueError("OHLC index contains duplicates")
    intervals = df.index.to_series().diff().dropna()
    if len(intervals) and intervals.nunique() != 1:
        raise ValueError("OHLC index must use a constant chronological interval")
    # Validate the exact values handed to the detector, never a coerced copy.
    ohlc = df[["Open", "High", "Low", "Close"]]
    if ohlc.empty:
        raise ValueError("OHLC data is empty")
    if not all(
        ohlc[column].map(finite_number).all()
        for column in ohlc.columns
    ):
        raise ValueError("OHLC data contains non-finite or non-numeric real prices")
    if (ohlc <= 0).any(axis=None):
        raise ValueError("OHLC data contains non-positive prices")
    invalid_geometry = (
        (ohlc["High"] < ohlc[["Open", "Close"]].max(axis=1))
        | (ohlc["Low"] > ohlc[["Open", "Close"]].min(axis=1))
        | (ohlc["High"] < ohlc["Low"])
    )
    if invalid_geometry.any():
        raise ValueError("OHLC data contains invalid candle geometry")


def validate_backtest_config(cfg, df=None):
    """Validate controls and optional spread-column presence without a fold."""
    try:
        numeric_nonnegative = (
            cfg.spread, cfg.slippage, cfg.commission_per_lot_per_side,
        )
        numeric_positive = (cfg.lot_size, cfg.contract_size)
        if (
            not isinstance(cfg.warmup_bars, int) or isinstance(cfg.warmup_bars, bool)
            or cfg.warmup_bars < 2
            or not isinstance(cfg.max_hold_bars, int)
            or isinstance(cfg.max_hold_bars, bool) or cfg.max_hold_bars < 1
            or not isinstance(cfg.min_calibration_samples, int)
            or isinstance(cfg.min_calibration_samples, bool)
            or cfg.min_calibration_samples < 0
            or not isinstance(cfg.allow_overlap, bool)
            or not isinstance(cfg.conservative_same_bar, bool)
            or not finite_number(cfg.min_confidence)
            or not 0 <= float(cfg.min_confidence) <= 100
            or not finite_number(cfg.min_calibrated_probability)
            or not 0 <= float(cfg.min_calibrated_probability) <= 1
            or not all(finite_number(x) and x >= 0
                       for x in numeric_nonnegative)
            or not all(finite_number(x) and x > 0
                       for x in numeric_positive)
            or cfg.level_policy not in ("preserve", "reanchor")
            or cfg.bar_price_basis not in ("mid", "bid")
            or (
                cfg.spread_column is not None
                and (
                    not isinstance(cfg.spread_column, str)
                    or not cfg.spread_column.strip()
                )
            )
            or (
                cfg.max_spread is not None
                and (
                    not finite_number(cfg.max_spread)
                    or float(cfg.max_spread) < 0
                )
            )
        ):
            raise ValueError("Invalid event-backtest configuration")
    except AttributeError as exc:
        raise ValueError("Invalid event-backtest configuration object") from exc
    controls = (cfg.min_confidence, cfg.min_calibrated_probability,
                *numeric_nonnegative, *numeric_positive)
    if cfg.max_spread is not None:
        controls += (cfg.max_spread,)
    for value in controls:
        finite_float(value, "Event-backtest configuration control")
    if df is not None and cfg.spread_column is not None and cfg.spread_column not in df.columns:
        raise ValueError(f"Configured spread column is missing: {cfg.spread_column}")


class EventBacktester:
    def __init__(self, config: BacktestConfig | None = None, calibrator=None):
        self.config = BacktestConfig() if config is None else config
        self.calibrator = calibrator
        self.rejections = Counter()

    def _select(self, patterns, decision_time):
        eligible = []
        for pattern in patterns:
            # Real detector objects carry a pattern type. Lightweight unit-test
            # doubles do not, so execution-model tests remain independent.
            if hasattr(pattern, "ptype"):
                policy, _ = entry_policy(pattern)
                if policy != "CONFIRMED_MARKET":
                    self.rejections["context_not_entry"] += 1
                    continue
            if pattern.signal not in ("BUY", "SELL"):
                continue
            try:
                if not finite_number(pattern.confidence):
                    raise ValueError("Confidence must be a finite real number")
                confidence = float(pattern.confidence)
            except (AttributeError, TypeError, ValueError, OverflowError):
                self.rejections["invalid_confidence"] += 1
                continue
            if (
                not math.isfinite(confidence) or not 0 < confidence <= 100
                or confidence < self.config.min_confidence
            ):
                if not math.isfinite(confidence) or not 0 < confidence <= 100:
                    self.rejections["invalid_confidence"] += 1
                continue
            try:
                prices = (pattern.entry, pattern.stop_loss, pattern.take_profit)
                if any(not finite_number(x) for x in prices):
                    raise ValueError("Signal prices must be finite real numbers")
                original_entry, original_stop, original_target = map(float, prices)
                geometry = (original_stop < original_entry < original_target if pattern.signal == "BUY"
                            else original_target < original_entry < original_stop)
                if not all(math.isfinite(x) and x > 0 for x in (original_entry, original_stop, original_target)) or not geometry:
                    raise ValueError("Invalid original geometry")
                if not isinstance(pattern.name, str) or not pattern.name.strip():
                    raise ValueError("Invalid strategy identity")
            except (AttributeError, TypeError, ValueError, OverflowError):
                self.rejections["invalid_signal_geometry"] += 1
                continue
            calibration_samples = None
            if self.calibrator is not None:
                if self._calibration_cutoff > decision_time:
                    raise ValueError("Calibration chronology leaks future training into a decision")
                if hasattr(self.calibrator, "predict_details"):
                    details = self.calibrator.predict_details(pattern.confidence)
                    calibrated = details["probability"]
                    calibration_samples = details["samples"]
                    if (not isinstance(calibration_samples, int) or isinstance(calibration_samples, bool)
                        or calibration_samples < 0):
                        raise ValueError("Calibration support must be a non-negative integer")
                else:
                    calibrated = self.calibrator.predict(pattern.confidence)
            else:
                calibrated = None
            if calibrated is not None:
                try:
                    if not finite_number(calibrated):
                        raise ValueError("Calibration probability must be a finite real number")
                    calibrated = float(calibrated)
                except (TypeError, ValueError, OverflowError):
                    self.rejections["invalid_calibration"] += 1
                    continue
                if not math.isfinite(calibrated) or not 0 <= calibrated <= 1:
                    self.rejections["invalid_calibration"] += 1
                    continue
            if self.config.min_calibration_samples > 0 and calibration_samples is None:
                self.rejections["unknown_calibration_support"] += 1
                continue
            if (
                calibration_samples is not None
                and calibration_samples < self.config.min_calibration_samples
            ):
                self.rejections["insufficient_calibration_samples"] += 1
                continue
            if (
                self.config.min_calibrated_probability > 0
                and (calibrated is None or calibrated < self.config.min_calibrated_probability)
            ):
                continue
            eligible.append((pattern, calibrated))
        if not eligible:
            return None, None
        return max(eligible, key=lambda item: float(item[0].confidence))

    def run(self, df: pd.DataFrame, signal_fn: Callable, *,
            signal_start_time=None) -> list[EventTrade]:
        """Call signal_fn(history) at bar close; enter only at next bar open."""
        _required_columns(df)
        cfg = self.config
        validate_backtest_config(cfg, df)
        if self.calibrator is None and (cfg.min_calibrated_probability > 0 or cfg.min_calibration_samples > 0):
            raise ValueError("Configured calibration thresholds require a calibrator")
        self._calibration_cutoff = None
        if self.calibrator is not None:
            try:
                cutoff = getattr(self.calibrator, "fitted_through", None)
                if cutoff is None:
                    raise ValueError("Missing cutoff")
                cutoff = pd.Timestamp(cutoff)
                if pd.isna(cutoff):
                    raise ValueError("Missing cutoff")
                self._calibration_cutoff = aware_utc(cutoff, "fitted_through")
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Calibrator fitted_through must be a valid timezone-aware availability cutoff") from exc
        if signal_start_time is not None and (
            not isinstance(signal_start_time, (datetime, pd.Timestamp))
            or signal_start_time.tzinfo is None
        ):
            raise ValueError("signal_start_time must be timezone-aware")
        trades = []
        self.rejections.clear()
        next_available = cfg.warmup_bars - 1
        last_signal_index = len(df) - 2

        for signal_i in range(cfg.warmup_bars - 1, last_signal_index + 1):
            if not cfg.allow_overlap and signal_i < next_available:
                continue
            history = df.iloc[:signal_i + 1]
            if signal_start_time is not None and df.index[signal_i] < signal_start_time:
                continue
            pattern, calibrated = self._select(signal_fn(history), df.index[signal_i + 1])
            if pattern is None:
                continue
            trade, exit_i = self._simulate_trade(df, signal_i, pattern, calibrated)
            if trade is None:
                continue
            trades.append(trade)
            if not cfg.allow_overlap:
                next_available = exit_i + 1
        return trades

    def _simulate_trade(self, df, signal_i, pattern, calibrated):
        cfg = self.config
        if cfg.bar_price_basis not in ("mid", "bid"):
            raise ValueError("bar_price_basis must be 'mid' or 'bid'")
        entry_i = signal_i + 1
        side = pattern.signal
        mid_open = float(df["Open"].iloc[entry_i])
        entry_spread = self._spread_at(df, entry_i)
        if entry_spread is None:
            return None, entry_i
        if cfg.max_spread is not None and entry_spread > cfg.max_spread:
            self.rejections["spread_above_limit"] += 1
            return None, entry_i
        original_risk = abs(float(pattern.entry) - float(pattern.stop_loss))
        original_reward = abs(float(pattern.take_profit) - float(pattern.entry))
        if original_risk <= 0 or original_reward <= 0:
            raise ValueError(f"Invalid levels for pattern {pattern.name}")

        if side == "BUY":
            entry = mid_open + (
                entry_spread if cfg.bar_price_basis == "bid"
                else entry_spread / 2
            ) + cfg.slippage
            if cfg.level_policy == "preserve":
                stop = float(pattern.stop_loss)
                target = float(pattern.take_profit)
            else:
                stop = mid_open - original_risk
                target = mid_open + original_reward
        else:
            entry = mid_open - (
                0.0 if cfg.bar_price_basis == "bid"
                else entry_spread / 2
            ) - cfg.slippage
            if cfg.level_policy == "preserve":
                stop = float(pattern.stop_loss)
                target = float(pattern.take_profit)
            else:
                stop = mid_open + original_risk
                target = mid_open - original_reward
        if cfg.level_policy not in ("preserve", "reanchor"):
            raise ValueError("level_policy must be 'preserve' or 'reanchor'")
        if (side == "BUY" and not (stop < entry < target)) or (
            side == "SELL" and not (target < entry < stop)
        ):
            self.rejections["stale_or_invalid_next_open_geometry"] += 1
            return None, entry_i

        last_i = min(len(df) - 1, entry_i + cfg.max_hold_bars - 1)
        exit_i = last_i
        reason = "TIME"
        exit_mid = float(df["Close"].iloc[last_i])

        exit_spread = entry_spread
        for i in range(entry_i, last_i + 1):
            row = df.iloc[i]
            opn, high, low = map(float, (row["Open"], row["High"], row["Low"]))
            exit_spread = self._spread_at(df, i, required_for_open_trade=True)
            # Stop/target levels are executable prices, not mid-price proxies.
            offset = (0.0 if side == "BUY" else exit_spread) if cfg.bar_price_basis == "bid" else (
                -exit_spread / 2 if side == "BUY" else exit_spread / 2)
            opn, high, low = opn + offset, high + offset, low + offset
            if side == "BUY":
                if opn <= stop:
                    exit_mid, reason, exit_i = opn, "STOP_GAP", i
                    break
                if opn >= target:
                    exit_mid, reason, exit_i = target, "TARGET_GAP", i
                    break
                hit_stop, hit_target = low <= stop, high >= target
            else:
                if opn >= stop:
                    exit_mid, reason, exit_i = opn, "STOP_GAP", i
                    break
                if opn <= target:
                    exit_mid, reason, exit_i = target, "TARGET_GAP", i
                    break
                hit_stop, hit_target = high >= stop, low <= target

            if hit_stop and hit_target:
                exit_mid = stop if cfg.conservative_same_bar else target
                reason = "STOP_SAME_BAR" if cfg.conservative_same_bar else "TARGET_SAME_BAR"
                exit_i = i
                break
            if hit_stop:
                exit_mid, reason, exit_i = stop, "STOP", i
                break
            if hit_target:
                exit_mid, reason, exit_i = target, "TARGET", i
                break

        if reason == "TIME":
            offset = (0.0 if side == "BUY" else exit_spread) if cfg.bar_price_basis == "bid" else (
                -exit_spread / 2 if side == "BUY" else exit_spread / 2)
            exit_mid += offset

        if side == "BUY":
            exit_price = exit_mid - cfg.slippage
            gross_price = exit_price - entry
        else:
            exit_price = exit_mid + cfg.slippage
            gross_price = entry - exit_price

        gross_cash = gross_price * cfg.contract_size * cfg.lot_size
        commission = 2 * cfg.commission_per_lot_per_side * cfg.lot_size
        pnl_cash = gross_cash - commission
        actual_risk = abs(entry - stop)
        planned_risk_cash = actual_risk * cfg.contract_size * cfg.lot_size
        pnl_r = pnl_cash / planned_risk_cash if planned_risk_cash else math.nan
        spread_cost = (
            entry_spread if side == "BUY" else exit_spread
        ) if cfg.bar_price_basis == "bid" else (
            entry_spread + exit_spread
        ) / 2
        estimated_cost_cash = (
            spread_cost + 2 * cfg.slippage
        ) * cfg.contract_size * cfg.lot_size + commission
        accounting = (entry, stop, target, exit_price, gross_cash, commission,
                      pnl_cash, planned_risk_cash, pnl_r, estimated_cost_cash)
        if not all(math.isfinite(x) for x in accounting) or min(entry, stop, target, exit_price, planned_risk_cash) <= 0:
            raise ValueError("Simulated accounting contains non-finite or non-positive values")
        published_entry, published_stop, published_target = (round(x, 8) for x in (entry, stop, target))
        if not (published_stop < published_entry < published_target if side == "BUY"
                else published_target < published_entry < published_stop):
            raise ValueError("Simulated price precision collapses trade geometry")
        return EventTrade(
            signal_time=df.index[signal_i],
            entry_time=df.index[entry_i],
            exit_time=df.index[exit_i],
            side=side,
            pattern=pattern.name,
            confidence=float(pattern.confidence),
            calibrated_probability=calibrated,
            entry=round(entry, 8),
            stop_loss=round(stop, 8),
            take_profit=round(target, 8),
            exit_price=round(exit_price, 8),
            exit_reason=reason,
            holding_bars=exit_i - entry_i + 1,
            pnl_cash=round(pnl_cash, 6),
            pnl_r=round(pnl_r, 6),
            spread_entry=round(entry_spread, 8),
            spread_exit=round(exit_spread, 8),
            estimated_cost_cash=round(estimated_cost_cash, 6),
        ), exit_i

    def _spread_at(self, df, index, *, required_for_open_trade=False):
        cfg = self.config
        value = cfg.spread
        if cfg.spread_column:
            try:
                raw = df[cfg.spread_column].iloc[index]
                if not finite_number(raw):
                    raise ValueError("Spread must be a finite real price, not a coerced value")
                candidate = finite_float(raw, "Dynamic spread")
            except (TypeError, ValueError, KeyError, OverflowError):
                self.rejections["invalid_dynamic_spread"] += 1
                if required_for_open_trade:
                    raise ValueError("Invalid spread during an open trade; research run aborted") from None
                return None
            if not math.isfinite(candidate) or candidate < 0:
                self.rejections["invalid_dynamic_spread"] += 1
                if required_for_open_trade:
                    raise ValueError("Invalid spread during an open trade; research run aborted")
                return None
            value = candidate
        value = finite_float(value, "Spread")
        if not math.isfinite(value) or value < 0:
            raise ValueError("spread must be a finite non-negative price value")
        return value


def _wilson_interval(wins, total, z=1.959963984540054):
    if not total:
        return None
    p = wins / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
    return [round(max(0.0, center - margin), 6),
            round(min(1.0, center + margin), 6)]


def _bootstrap_mean_interval(values, samples=1000, seed=17):
    if not values or samples <= 0:
        return None
    rng = random.Random(seed)
    means = []
    block_size = max(1, min(len(values), round(math.sqrt(len(values)))))
    for _ in range(samples):
        draw = []
        while len(draw) < len(values):
            start = rng.randrange(len(values))
            draw.extend(
                values[(start + offset) % len(values)]
                for offset in range(block_size)
            )
        draw = draw[:len(values)]
        means.append(finite_sum(draw, "Bootstrap sampled R aggregate") / len(draw))
    means.sort()
    low = means[max(0, int(0.025 * samples) - 1)]
    high = means[min(samples - 1, int(0.975 * samples))]
    return [round(low, 6), round(high, 6)]


def summarize(trades: list[EventTrade], *, bootstrap_samples=1000,
              minimum_sample_size=30) -> dict:
    if (
        not isinstance(bootstrap_samples, int)
        or isinstance(bootstrap_samples, bool)
        or bootstrap_samples < 1
        or not isinstance(minimum_sample_size, int)
        or isinstance(minimum_sample_size, bool)
        or minimum_sample_size < 1
    ):
        raise ValueError("Summary sample settings must be positive integers")
    if not all(finite_number(t.pnl_r) for t in trades):
        raise ValueError("Trade results contain non-finite or invalid R values")
    pnl = [finite_float(t.pnl_r, "Trade results R") for t in trades]
    if not all(math.isfinite(value) for value in pnl):
        raise ValueError("Trade results contain non-finite R values")
    for trade in trades:
        values = (trade.pnl_cash, trade.estimated_cost_cash, trade.confidence,
                  trade.entry, trade.stop_loss, trade.take_profit, trade.exit_price,
                  trade.spread_entry, trade.spread_exit)
        if not all(finite_number(x) for x in values):
            raise ValueError("Trade metadata contains non-finite or non-numeric values")
        if ((trade.pnl_cash>0 and trade.pnl_r<0) or (trade.pnl_cash<0 and trade.pnl_r>0)):
            raise ValueError("Trade cash P&L and R signs disagree")
        if not isinstance(trade.exit_reason,str) or not trade.exit_reason.strip():
            raise ValueError("Trade exit reason must be a non-empty string")
        if not 0 <= trade.confidence <= 100 or min(trade.entry, trade.stop_loss, trade.take_profit, trade.exit_price) <= 0:
            raise ValueError("Trade metadata has invalid prices or confidence")
        if min(trade.estimated_cost_cash, trade.spread_entry, trade.spread_exit) < 0:
            raise ValueError("Trade costs or spread are negative")
        geometry = ((trade.side == "BUY" and trade.stop_loss < trade.entry < trade.take_profit)
                    or (trade.side == "SELL" and trade.take_profit < trade.entry < trade.stop_loss))
        if not geometry or not isinstance(trade.pattern, str) or not trade.pattern.strip():
            raise ValueError("Trade direction, geometry, or identity is invalid")
        if not isinstance(trade.holding_bars, int) or not finite_number(trade.holding_bars) or trade.holding_bars < 1:
            raise ValueError("Trade holding bars are invalid")
        try:
            signal, entry, exit_time = (aware_utc(pd.Timestamp(x), "Trade timestamp")
                                       for x in (trade.signal_time, trade.entry_time, trade.exit_time))
            if not signal < entry <= exit_time:
                raise ValueError("Trade chronology is invalid")
        except (TypeError, ValueError) as exc:
            raise ValueError("Trade chronology must contain valid aware timestamps") from exc
    trades = sorted(trades, key=lambda trade: aware_utc(pd.Timestamp(trade.exit_time), "Exit time"))
    pnl = [finite_float(t.pnl_r, "Trade results R") for t in trades]
    wins = [x for x in pnl if x > 0]
    losses = [x for x in pnl if x < 0]
    flats = [x for x in pnl if x == 0]
    gross_win = finite_sum(wins, "Gross winning R")
    gross_loss = abs(finite_sum(losses, "Gross losing R"))
    profit_factor = gross_win/gross_loss if gross_loss else None
    if profit_factor is not None and not math.isfinite(profit_factor):
        raise ValueError("Profit factor is non-finite")
    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    for value in pnl:
        equity = finite_sum((equity, value), "Cumulative R")
        peak = max(peak, equity)
        drawdown = peak - equity
        if not math.isfinite(drawdown):
            raise ValueError("Drawdown is non-finite")
        max_dd = max(max_dd, drawdown)
    calibrated = []
    for trade in trades:
        if trade.calibrated_probability is None:
            continue
        probability = trade.calibrated_probability
        if not finite_number(probability) or not 0 <= probability <= 1:
            raise ValueError("Trade calibration probability must be finite and bounded")
        calibrated.append((probability, 1.0 if trade.pnl_r > 0 else 0.0))
    calibration = None
    if calibrated:
        brier = sum((p - y) ** 2 for p, y in calibrated) / len(calibrated)
        log_loss = -sum(
            y * math.log(min(1-1e-12, max(1e-12, p))) +
            (1-y) * math.log(min(1-1e-12, max(1e-12, 1-p)))
            for p, y in calibrated
        ) / len(calibrated)
        ece = 0.0
        bins = []
        for index in range(10):
            low, high = index / 10, (index + 1) / 10
            selected = [
                (p, y) for p, y in calibrated
                if low <= p < high or (index == 9 and p == 1.0)
            ]
            if not selected:
                continue
            mean_p = sum(p for p, _ in selected) / len(selected)
            observed = sum(y for _, y in selected) / len(selected)
            ece += len(selected) / len(calibrated) * abs(mean_p - observed)
            bins.append({
                "low": low, "high": high, "samples": len(selected),
                "mean_probability": round(mean_p, 6),
                "observed_rate": round(observed, 6),
            })
        calibration = {
            "samples": len(calibrated),
            "brier_score": round(brier, 6),
            "log_loss": round(log_loss, 6),
            "expected_calibration_error": round(ece, 6),
            "reliability": bins,
        }
    by_strategy = {}
    for trade in trades:
        item = by_strategy.setdefault(trade.pattern, {
            "total": 0, "wins": 0, "total_r": 0.0,
        })
        item["total"] += 1
        item["wins"] += int(trade.pnl_r > 0)
        item["total_r"] = finite_sum((item["total_r"], trade.pnl_r), "Strategy cumulative R")
    for item in by_strategy.values():
        item["win_rate"] = round(item["wins"] / item["total"] * 100, 1)
        item["total_r"] = round(item["total_r"], 3)
        item["avg_r"] = round(item["total_r"] / item["total"], 3)
    by_strategy = dict(sorted(
        by_strategy.items(),
        key=lambda pair: (pair[1]["total_r"], pair[1]["total"]),
        reverse=True,
    ))
    cumulative = 0.0
    equity_curve = []
    for index, trade in enumerate(trades, 1):
        cumulative = finite_sum((cumulative, trade.pnl_r), "Equity cumulative R")
        equity_curve.append({
            "bar": index,
            "cum_r": round(cumulative, 6),
            "outcome": "win" if trade.pnl_r > 0 else "loss" if trade.pnl_r < 0 else "flat",
        })
    average_win = finite_sum(wins) / len(wins) if wins else 0.0
    average_loss = finite_sum(losses) / len(losses) if losses else 0.0
    return {
        "generated": datetime.now(timezone.utc).isoformat(),
        "timestamp_semantics": "bar opening indices, not exact intrabar fill times",
        "equity_order_semantics": "exit-bar timestamps; equal timestamps retain input order",
        "trades": len(trades),
        "total_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "breakeven": len(flats),
        "win_rate_denominator": "all completed outcomes including breakeven",
        "expired": 0,
        "win_rate": round(len(wins) / len(trades) * 100, 3) if trades else 0,
        "expectancy_r": round(finite_sum(pnl) / len(pnl), 6) if pnl else 0,
        "expectancy": round(finite_sum(pnl) / len(pnl), 6) if pnl else 0,
        "profit_factor": round(profit_factor, 6) if profit_factor is not None else None,
        "total_r": round(finite_sum(pnl), 6),
        "avg_win_r": round(average_win, 6),
        "avg_loss_r": round(average_loss, 6),
        "max_drawdown_r": round(max_dd, 6),
        "win_rate_95pct_interval": _wilson_interval(len(wins), len(trades)),
        "expectancy_r_95pct_bootstrap": _bootstrap_mean_interval(
            pnl, bootstrap_samples
        ),
        "adequate_sample": len(trades) >= minimum_sample_size,
        "minimum_sample_size": minimum_sample_size,
        "average_holding_bars": (
            round(finite_sum(t.holding_bars / len(trades) for t in trades), 3)
            if trades else 0
        ),
        "estimated_cost_cash": round(
            finite_sum((t.estimated_cost_cash for t in trades), "Estimated cash costs"), 6
        ),
        "exit_reasons": dict(sorted(Counter(t.exit_reason for t in trades).items())),
        "calibration": calibration,
        "by_strategy": by_strategy,
        "by_type": {},
        "equity_curve": equity_curve[-200:],
        "equity_curve_total_points": len(equity_curve),
        "equity_curve_truncated": len(equity_curve) > 200,
        "trade_records": [trade.to_dict() for trade in trades[-100:]],
        "trade_records_total": len(trades),
        "trade_records_truncated": len(trades) > 100,
    }


def _equity_risk_fraction(initial_balance, risk_pct):
    """Shared precision gate after callers validate real, positive controls."""
    fraction = float(risk_pct) / 100
    if fraction == 0 or float(initial_balance) * fraction == 0:
        raise ValueError("Simulation risk underflows supported equity precision")
    return fraction


def _compound_equity(balance, risk_fraction, result_r):
    """Compound validated finite R, preserve zero, and absorb bankruptcy."""
    change = balance * risk_fraction * result_r
    next_balance = balance + change
    if not math.isfinite(change) or not math.isfinite(next_balance):
        raise ValueError("Simulated derived equity is non-finite")
    if balance > 0 and result_r != 0 and (change == 0 or next_balance == balance):
        raise ValueError("Simulation nonzero return is lost at supported equity precision")
    return max(0.0, next_balance)


def block_bootstrap_equity(
    trades: list[EventTrade], *, n_trades=100, n_simulations=1000,
    initial_balance=10000.0, risk_pct=1.0, block_size=None, seed=23,
):
    """Resample R streaks with an explicit integer seed and representable equity."""
    if (
        not isinstance(n_trades, int) or isinstance(n_trades, bool)
        or n_trades < 1
        or not isinstance(n_simulations, int) or isinstance(n_simulations, bool)
        or n_simulations < 1
        or not isinstance(seed, int) or isinstance(seed, bool) or not finite_number(seed)
        or not finite_number(initial_balance) or initial_balance <= 0
        or not finite_number(risk_pct) or not 0 < risk_pct <= 100
        or (
            block_size is not None
            and (
                not isinstance(block_size, int)
                or isinstance(block_size, bool) or block_size < 1
            )
        )
    ):
        raise ValueError("Invalid block-bootstrap configuration")
    risk_fraction = _equity_risk_fraction(initial_balance, risk_pct)
    trades = list(trades)
    if any(hasattr(trade, "exit_time") for trade in trades):
        if not all(hasattr(trade, "exit_time") for trade in trades):
            raise ValueError("Bootstrap event timestamps are incomplete")
        try:
            trades.sort(key=lambda trade: aware_utc(pd.Timestamp(trade.exit_time), "Bootstrap exit time"))
        except (TypeError, ValueError) as exc:
            raise ValueError("Bootstrap exit timestamps must be valid and timezone-aware") from exc
    try:
        if not all(finite_number(trade.pnl_r) for trade in trades):
            raise ValueError("Non-finite trade return")
        returns = [finite_float(trade.pnl_r, "Bootstrap trade R") for trade in trades]
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Bootstrap trade results are non-finite or invalid") from exc
    if not all(math.isfinite(value) for value in returns):
        raise ValueError("Bootstrap trade results must all be finite")
    if not returns:
        return None
    block_size = int(block_size or max(1, round(math.sqrt(len(returns)))))
    block_size = max(1, min(block_size, len(returns)))
    rng = random.Random(seed)
    curves = []
    max_drawdowns = []
    for _ in range(int(n_simulations)):
        sampled = []
        while len(sampled) < n_trades:
            start = rng.randrange(len(returns))
            sampled.extend(
                returns[(start + offset) % len(returns)]
                for offset in range(block_size)
            )
        balance = float(initial_balance)
        peak = balance
        maximum_drawdown = 0.0
        curve = [balance]
        for result_r in sampled[:n_trades]:
            balance = _compound_equity(balance, risk_fraction, result_r)
            peak = max(peak, balance)
            if peak:
                maximum_drawdown = max(
                    maximum_drawdown, (peak - balance) / peak * 100
                )
            curve.append(balance)
        curves.append(curve)
        max_drawdowns.append(maximum_drawdown)
    final = sorted(curve[-1] for curve in curves)
    drawdowns = sorted(max_drawdowns)

    def percentile(values, probability):
        index = min(len(values) - 1, max(0, round((len(values) - 1) * probability)))
        return values[index]

    terminal_half_loss = round(
        sum(value / float(initial_balance) < 0.5 for value in final) / len(final) * 100, 1
    )
    sample_indices = [
        round(index * (len(curves) - 1) / 9) for index in range(10)
    ]
    return {
        "method": "moving-block bootstrap of observed R sequence",
        "seed": seed,
        "n_simulations": len(curves),
        "n_trades": n_trades,
        "historical_trades": len(returns),
        "block_size": block_size,
        "initial_balance": initial_balance,
        "risk_pct": risk_pct,
        "p5": round(percentile(final, 0.05), 2),
        "p25": round(percentile(final, 0.25), 2),
        "p50": round(percentile(final, 0.50), 2),
        "p75": round(percentile(final, 0.75), 2),
        "p95": round(percentile(final, 0.95), 2),
        "prob_profit": round(
            sum(value > initial_balance for value in final) / len(final) * 100, 1
        ),
        "prob_terminal_half_loss": terminal_half_loss,
        "prob_ruin": terminal_half_loss,
        "prob_ruin_semantics": "legacy alias: terminal balance <50% of initial, not bankruptcy or an intrapath barrier",
        "max_drawdown_pct_p50": round(percentile(drawdowns, 0.50), 2),
        "max_drawdown_pct_p95": round(percentile(drawdowns, 0.95), 2),
        "sample_curves": [
            [round(value, 2) for value in curves[index][:51]]
            for index in sample_indices
        ],
    }