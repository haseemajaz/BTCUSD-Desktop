"""Optional, point-in-time Bitcoin options context.

The loader accepts analyst-verified CSV observations. Missing or stale rows
disable the options layer; values are never guessed or forward-filled.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
import csv
import math
from context_csv import context_max_age, latest_context_row, optional_number, normalize_context_record


def _number(value):
    return optional_number(value)


@dataclass(frozen=True)
class OptionsContext:
    time_utc: datetime
    atm_iv_30d_pct: float | None = None
    iv_rank_1y_pct: float | None = None
    put_call_oi_ratio: float | None = None
    skew_25d_pct: float | None = None
    front_expiry_oi_pct: float | None = None
    max_pain: float | None = None
    source: str = ""

    def __post_init__(self):
        normalize_context_record(self, (
            "atm_iv_30d_pct", "iv_rank_1y_pct", "put_call_oi_ratio",
            "skew_25d_pct", "front_expiry_oi_pct", "max_pain",
        ))
        for name in ("atm_iv_30d_pct", "put_call_oi_ratio"):
            value = getattr(self, name)
            if value is not None and value < 0:
                object.__setattr__(self, name, None)
        for name in ("iv_rank_1y_pct", "front_expiry_oi_pct"):
            value = getattr(self, name)
            if value is not None and not 0 <= value <= 100:
                object.__setattr__(self, name, None)
        if self.max_pain is not None and self.max_pain <= 0:
            object.__setattr__(self, "max_pain", None)

    def to_dict(self):
        row = asdict(self)
        row["time_utc"] = self.time_utc.isoformat()
        return row


class OptionsContextFeed:
    def __init__(self, path="data/options_context.csv", max_age_hours=36.0):
        self.path = Path(path)
        self.max_age = context_max_age(max_age_hours)

    def latest(self, as_of: datetime) -> OptionsContext | None:
        selected = latest_context_row(self.path, as_of, self.max_age)
        if selected is None:
            return None
        ts, row = selected
        atm_iv = _number(row.get("atm_iv_30d_pct"))
        iv_rank = _number(row.get("iv_rank_1y_pct"))
        put_call = _number(row.get("put_call_oi_ratio"))
        front_oi = _number(row.get("front_expiry_oi_pct"))
        max_pain = _number(row.get("max_pain"))
        return OptionsContext(
            time_utc=ts,
            atm_iv_30d_pct=atm_iv,
            iv_rank_1y_pct=iv_rank,
            put_call_oi_ratio=put_call,
            skew_25d_pct=_number(row.get("skew_25d_pct")),
            front_expiry_oi_pct=front_oi,
            max_pain=max_pain,
            source=row.get("source", ""),
        )