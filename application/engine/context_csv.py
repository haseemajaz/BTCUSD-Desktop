"""Shared point-in-time ingestion for optional analyst-supplied context CSVs."""
from datetime import datetime, timedelta
from pathlib import Path
import math
from decimal import Decimal, InvalidOperation
from numbers import Real
from runtime_utils import aware_utc, finite_number, strict_csv_rows


def context_max_age(hours):
    if not finite_number(hours) or hours <= 0:
        raise ValueError("Context maximum age must be a finite positive number")
    try:
        age = timedelta(hours=float(hours))
        if age <= timedelta(0):
            raise ValueError("Context maximum age is below datetime precision")
        return age
    except (OverflowError, ValueError) as exc:
        raise ValueError("Context maximum age is outside supported duration precision/range") from exc


def optional_number(value):
    """Finite scalar evidence, never a coerced boolean or underflowed zero.

    Invalid optional metrics remain unavailable; older rows are not backfilled.
    Real/Decimal scalars and numeric CSV text remain supported.
    """
    if isinstance(value, bool) or not isinstance(value, (str, Real, Decimal)):
        return None
    try:
        if isinstance(value, str):
            if not value.strip():
                return None
            exact = Decimal(value.strip())
        else:
            exact = value
        parsed = float(value)
        if not math.isfinite(parsed) or (parsed == 0 and exact != 0):
            return None
        return parsed
    except (TypeError, ValueError, OverflowError, InvalidOperation):
        return None


def latest_context_row(path, as_of, max_age):
    """Validate file structure; ignore bad/future timestamps, never backfill fields.

    Conflicting records at the selected UTC instant reject instead of allowing
    file order to select an arbitrary value. Earlier or future conflicts are not
    consulted when they are outside this point-in-time selection.
    """
    cutoff = aware_utc(as_of, "as_of")
    path = Path(path)
    if not path.exists():
        return None
    candidates = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = strict_csv_rows(handle, "Context CSV")
        header = next(reader, [])
        header = [name.strip() for name in header]
        if (not header or any(not name for name in header)
                or len(header) != len(set(header)) or "time_utc" not in header):
            raise ValueError("Context CSV requires unique non-empty headers and time_utc")
        for line, fields in enumerate(reader, 2):
            if not fields:
                continue
            if len(fields) != len(header):
                raise ValueError(f"Context CSV row {line} has incorrect width")
            row = dict(zip(header, (field.strip() for field in fields), strict=True))
            try:
                when = aware_utc(datetime.fromisoformat(
                    row["time_utc"].replace("Z", "+00:00")), "Context timestamp")
            except ValueError:
                continue
            if when <= cutoff:
                candidates.append((when, row))
    if not candidates:
        return None
    selected = max(when for when, _ in candidates)
    if cutoff-selected > max_age:
        return None
    rows = [row for when, row in candidates if when == selected]
    identity = {k:v for k,v in rows[0].items() if k != "time_utc"}
    if any({k:v for k,v in row.items() if k != "time_utc"} != identity for row in rows[1:]):
        raise ValueError("Conflicting context observations at selected UTC timestamp")
    return selected, rows[0]


def normalize_context_record(record, metric_names):
    """Normalize immutable context evidence at its public construction boundary.

    Optional bad metrics are unavailable, as in CSV ingestion; identity errors
    reject the record. This does not establish freshness or provider provenance.
    """
    when = aware_utc(record.time_utc, "Context timestamp")
    if not isinstance(record.source, str):
        raise ValueError("Context source must be text")
    object.__setattr__(record, "time_utc", when)
    for name in metric_names:
        object.__setattr__(record, name, optional_number(getattr(record, name)))
