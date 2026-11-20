"""Leakage-safe empirical confidence calibration.

Fit only on completed trades from an earlier chronological period.  The
calibrator maps strategy confidence into an observed win probability using
fixed bins and beta-binomial smoothing.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
import json
import math
from pathlib import Path
from runtime_utils import atomic_json_write, finite_number, strict_json_read


@dataclass
class CalibrationBin:
    low: float
    high: float
    wins: int
    total: int
    probability: float


class BinnedCalibrator:
    def __init__(self, edges=(0, 60, 70, 75, 80, 85, 90, 101),
                 prior_wins=1.0, prior_total=2.0):
        try:
            edges = tuple(edges)
        except TypeError as exc:
            raise ValueError("Invalid calibration bins or beta prior") from exc
        if not all(finite_number(x) for x in (*edges, prior_wins, prior_total)):
            raise ValueError("Invalid calibration bins or beta prior")
        if any(float(value) == 0 and value != 0
               for value in (*edges, prior_wins, prior_total)):
            raise ValueError("Calibration controls underflow supported float precision")
        self.edges = tuple(float(x) for x in edges)
        self.prior_wins = float(prior_wins)
        self.prior_total = float(prior_total)
        if (
            len(self.edges) < 2
            or not all(math.isfinite(x) for x in self.edges)
            or any(a >= b for a, b in zip(self.edges, self.edges[1:]))
            or not math.isfinite(self.prior_wins)
            or not math.isfinite(self.prior_total)
            or self.prior_total <= 0
            or not 0 <= self.prior_wins <= self.prior_total
        ):
            raise ValueError("Invalid calibration bins or beta prior")
        self.bins: list[CalibrationBin] = []
        self.fitted_through = None

    @staticmethod
    def _posterior_probability(wins, total, prior_wins, prior_total):
        """Reject unsupported arithmetic, never fabricate a zero posterior."""
        if (not isinstance(wins, int) or isinstance(wins, bool)
                or not isinstance(total, int) or isinstance(total, bool)
                or not 0 <= wins <= total):
            raise ValueError("Invalid bin sample counts")
        try:
            numerator = wins + prior_wins
            denominator = total + prior_total
            if (not finite_number(numerator) or not finite_number(denominator)
                    or numerator < 0 or denominator <= 0):
                raise ValueError("Calibration posterior aggregate is non-finite or invalid")
            probability = numerator / denominator
            if (not finite_number(probability) or not 0 <= probability <= 1
                    or (numerator > 0 and probability == 0)):
                raise ValueError("Calibration posterior exceeds supported probability precision/range")
            return probability
        except (TypeError, OverflowError, ZeroDivisionError) as exc:
            raise ValueError("Calibration posterior arithmetic is unsupported") from exc

    def _validate_model(self):
        """Validate all bins before use/publication; consistency is not authenticity."""
        config = BinnedCalibrator(self.edges, self.prior_wins, self.prior_total)
        if not isinstance(self.bins, list) or len(self.bins) != len(config.edges)-1:
            raise ValueError("Calibration model bins are incomplete or invalid")
        for index, item in enumerate(self.bins):
            try:
                if not isinstance(item, CalibrationBin):
                    raise ValueError("Invalid bin object")
                if not all(finite_number(x) for x in (item.low,item.high,item.probability)):
                    raise ValueError("Bin numbers must be finite real values")
                if (not isinstance(item.wins,int) or isinstance(item.wins,bool)
                    or not isinstance(item.total,int) or isinstance(item.total,bool)
                    or not 0<=item.wins<=item.total):
                    raise ValueError("Invalid bin sample counts")
                probability = self._posterior_probability(item.wins, item.total,
                    config.prior_wins, config.prior_total)
                if (item.low!=config.edges[index] or item.high!=config.edges[index+1]
                    or not math.isfinite(probability) or not 0<=item.probability<=1
                    or abs(item.probability-round(probability,6))>1e-9):
                    raise ValueError("Bin bounds, counts and probability disagree")
            except (AttributeError, TypeError, ValueError, OverflowError, ZeroDivisionError) as exc:
                raise ValueError(f"Calibration model bin is invalid: {exc}") from exc

    @staticmethod
    def _binary_label(value):
        return isinstance(value,bool) or (isinstance(value,int) and value in (0,1))

    def fit(self, rows: list[dict], *, fitted_through=None):
        """Rows require confidence and won. Caller must supply past-only rows."""
        config = BinnedCalibrator(self.edges, self.prior_wins, self.prior_total)
        normalized = []
        for row in rows:
            try:
                if not finite_number(row["confidence"]):
                    raise ValueError("Invalid confidence type")
                confidence = float(row["confidence"])
                won = row["won"]
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("Invalid calibration row") from exc
            if (
                not math.isfinite(confidence)
                or not config.edges[0] <= confidence < config.edges[-1] or not 0 <= confidence <= 100
                or not self._binary_label(won)
            ):
                raise ValueError("Invalid calibration row")
            normalized.append({"confidence": confidence, "won": bool(won)})
        candidate_bins = []
        for low, high in zip(config.edges[:-1], config.edges[1:]):
            selected = [
                r for r in normalized
                if low <= r["confidence"] < high
            ]
            wins = sum(bool(r["won"]) for r in selected)
            total = len(selected)
            probability = self._posterior_probability(
                wins, total, config.prior_wins, config.prior_total
            )
            candidate_bins.append(CalibrationBin(
                low, high, wins, total, round(probability, 6)
            ))
        config.bins = candidate_bins
        config.fitted_through = fitted_through
        config._validate_model()
        # Publish only after every candidate bin passes. This is exception-safe
        # state replacement, not a concurrent-reader transaction or timestamp proof.
        self.edges, self.prior_wins, self.prior_total = (
            config.edges, config.prior_wins, config.prior_total
        )
        self.bins, self.fitted_through = candidate_bins, fitted_through
        return self

    def predict(self, confidence: float) -> float:
        return self.predict_details(confidence)["probability"]

    def predict_details(self, confidence: float) -> dict:
        """Return probability plus the empirical support behind the bin."""
        if not self.bins:
            raise RuntimeError("Calibrator is not fitted")
        if not finite_number(confidence):
            raise ValueError("Calibration confidence must be finite and inside fitted bins")
        self._validate_model()
        value = float(confidence)
        if (
            not math.isfinite(value)
            or not self.edges[0] <= value < self.edges[-1] or not 0 <= value <= 100
        ):
            raise ValueError(
                "Calibration confidence must be finite and inside fitted bins"
            )
        for item in self.bins:
            if item.low <= value < item.high:
                selected = item
                break
        else:  # Defensive: coherent bins must cover the configured interval.
            raise ValueError("Calibration bins do not cover confidence")
        return {
            "probability": selected.probability,
            "samples": selected.total,
            "wins": selected.wins,
            "low": selected.low,
            "high": selected.high,
        }

    def evaluate(self, rows: list[dict], bins: int = 10) -> dict:
        """Out-of-sample Brier, log-loss and expected calibration error."""
        if not isinstance(bins, int) or isinstance(bins, bool) or bins < 1:
            raise ValueError("Reliability-bin count must be a positive integer")
        self._validate_model()
        scored = []
        for row in rows:
            try:
                if not finite_number(row["confidence"]):
                    raise ValueError("Invalid confidence type")
                confidence = float(row["confidence"])
                won = row["won"]
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("Invalid calibration evaluation row") from exc
            if not self._binary_label(won):
                raise ValueError("Invalid calibration evaluation row")
            probability = min(
                1 - 1e-12, max(1e-12, self.predict(confidence))
            )
            outcome = 1.0 if bool(won) else 0.0
            scored.append((probability, outcome))
        if not scored:
            return {"samples": 0, "brier_score": None, "log_loss": None,
                    "expected_calibration_error": None, "reliability": []}
        brier = sum((p - y) ** 2 for p, y in scored) / len(scored)
        log_loss = -sum(
            y * math.log(p) + (1 - y) * math.log(1 - p)
            for p, y in scored
        ) / len(scored)
        reliability = []
        ece = 0.0
        for index in range(bins):
            low = index / bins
            high = (index + 1) / bins
            selected = [
                (p, y) for p, y in scored
                if low <= p < high or (index == bins - 1 and p == 1.0)
            ]
            if not selected:
                continue
            mean_probability = sum(p for p, _ in selected) / len(selected)
            observed_rate = sum(y for _, y in selected) / len(selected)
            weight = len(selected) / len(scored)
            ece += weight * abs(mean_probability - observed_rate)
            reliability.append({
                "low": round(low, 4),
                "high": round(high, 4),
                "samples": len(selected),
                "mean_probability": round(mean_probability, 6),
                "observed_rate": round(observed_rate, 6),
            })
        return {
            "samples": len(scored),
            "brier_score": round(brier, 6),
            "log_loss": round(log_loss, 6),
            "expected_calibration_error": round(ece, 6),
            "reliability": reliability,
        }

    def save(self, path: str | Path) -> None:
        self._validate_model()
        atomic_json_write(path, {
            "edges": self.edges,
            "prior_wins": self.prior_wins,
            "prior_total": self.prior_total,
            "fitted_through": self.fitted_through,
            "bins": [asdict(x) for x in self.bins],
        })

    @classmethod
    def load(cls, path: str | Path):
        data = strict_json_read(path)
        try:
            obj = cls(data["edges"], data["prior_wins"], data["prior_total"])
            obj.fitted_through = data.get("fitted_through")
            rows = data["bins"]
            if not isinstance(rows, list) or len(rows) != len(obj.edges) - 1:
                raise ValueError("Persisted calibration bins are incomplete")
            bins = []
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Persisted calibration bin must be an object")
                item = CalibrationBin(**row)
                if not all(finite_number(x) for x in (item.low, item.high, item.probability)):
                    raise ValueError("Persisted bin values must be finite real numbers")
                bins.append(CalibrationBin(float(item.low), float(item.high),
                    item.wins, item.total, float(item.probability)))
            obj.bins = bins
            obj._validate_model()
            return obj
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Persisted calibration model is invalid: {exc}") from exc
