"""Quarantine strategies whose completed paper results materially degrade."""

from __future__ import annotations

from dataclasses import dataclass
import math
from datetime import datetime, timezone
from trade_ledger import validate_paper_record
from runtime_utils import finite_number


@dataclass(frozen=True)
class DriftDecision:
    quarantined: bool
    sample_size: int
    expectancy_r: float | None
    win_rate: float | None
    reason: str


class DriftMonitor:
    def __init__(self, ledger, min_trades=20, min_expectancy_r=-0.10,
                 min_win_rate=25.0):
        self.ledger = ledger
        self.min_trades = min_trades
        self.min_expectancy = min_expectancy_r
        self.min_win_rate = min_win_rate

    def evaluate(self, pattern_name) -> DriftDecision:
        if (
            not isinstance(self.min_trades, int)
            or isinstance(self.min_trades, bool) or self.min_trades < 1
            or not finite_number(self.min_expectancy)
            or not finite_number(self.min_win_rate)
            or not 0 <= float(self.min_win_rate) <= 100
        ):
            return DriftDecision(
                True, 0, None, None,
                "Quarantined: drift-monitor configuration is invalid",
            )
        if not isinstance(pattern_name, str) or not pattern_name.strip():
            return DriftDecision(
                True, 0, None, None,
                "Quarantined: pattern name is invalid",
            )
        with self.ledger._lock:
            rows = self.ledger.db.execute(
                "SELECT * FROM trades WHERE pattern=?",
                (pattern_name,),
            ).fetchall()
        n = sum(row["status"] in {"WIN", "LOSS"} for row in rows)
        values = []
        as_of = datetime.now(timezone.utc)
        try:
            for row in rows:
                validate_paper_record(row, as_of=as_of)
                if row["status"] not in {"WIN", "LOSS"}:
                    continue
                value = float(row["pnl_r"])
                if (not math.isfinite(value) or (row["status"] == "WIN" and value <= 0)
                    or (row["status"] == "LOSS" and value >= 0)):
                    raise ValueError("Invalid completed outcome")
                values.append(value)
        except (TypeError, ValueError, OverflowError):
            return DriftDecision(True, n, None, None,
                                 "Quarantined: completed outcome data is invalid")
        if n < self.min_trades:
            return DriftDecision(False, n, None, None,
                                 f"Need {self.min_trades-n} more outcomes")
        try:
            expectancy = math.fsum(value/n for value in values)
            win_rate = 100.0*sum(value > 0 for value in values)/n
        except OverflowError:
            expectancy = win_rate = math.nan
        if not math.isfinite(expectancy) or not math.isfinite(win_rate):
            return DriftDecision(True, n, None, None,
                                 "Quarantined: completed outcome aggregate is non-finite")
        quarantined = (
            expectancy < self.min_expectancy or win_rate < self.min_win_rate
        )
        reason = (
            f"Quarantined: expectancy={expectancy:.3f}R, WR={win_rate:.1f}%"
            if quarantined else
            f"Healthy: expectancy={expectancy:.3f}R, WR={win_rate:.1f}%"
        )
        return DriftDecision(quarantined, n, expectancy, win_rate, reason)