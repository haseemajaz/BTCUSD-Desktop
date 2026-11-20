"""Validated, reproducible OHLC data snapshots."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import csv
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile
import numpy as np
import pandas as pd
from runtime_utils import (finite_number, aware_utc, process_file_lock, strict_json_read,
                           atomic_json_write, atomic_text_write, strict_csv_rows)


TIMEFRAME_MINUTES = {
    "M1": 1, "M5": 5, "M15": 15, "M30": 30,
    "H1": 60, "H4": 240, "D1": 1440, "W1": 10080,
}


@dataclass(frozen=True)
class DataQuality:
    rows: int
    start: str
    end: str
    duplicates: int
    missing_intervals: int
    irregular_intervals: int
    nonfinite_prices: int
    nonpositive_prices: int
    invalid_ohlc: int
    timezone: str


def normalize_ohlc(df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame):
        raise ValueError("OHLC input must be a DataFrame")
    rename = {}
    for col in df.columns:
        if not isinstance(col, str):
            raise ValueError("OHLC column names must be strings")
        low = col.lower()
        if low in {"open", "high", "low", "close", "volume", "spread"}:
            rename[col] = low.title()
    out = df.rename(columns=rename).copy()
    if out.columns.duplicated().any():
        raise ValueError("OHLC columns collide after normalization")
    required = ["Open", "High", "Low", "Close"]
    missing = [c for c in required if c not in out.columns]
    if missing:
        raise ValueError(f"Missing OHLC columns: {missing}")
    if not isinstance(out.index, pd.DatetimeIndex):
        raise ValueError("DataFrame index must be a DatetimeIndex")
    if out.index.tz is None:
        raise ValueError("DatetimeIndex must be timezone-aware")
    if out.index.hasnans:
        raise ValueError("DatetimeIndex contains missing timestamps")
    if not out.index.is_monotonic_increasing:
        raise ValueError("DatetimeIndex must already be chronological")
    return out


def read_ohlc_csv(path):
    """Parse a single file-byte snapshot, preserving order and aware instants."""
    return _parse_ohlc_csv(Path(path).read_bytes().decode("utf-8-sig"))


def _parse_ohlc_csv(text):
    with io.StringIO(text, newline="") as handle:
        reader = strict_csv_rows(handle, "OHLC CSV")
        header = next(reader, [])
        records = []
        for row_number, fields in enumerate(reader, 2):
            if fields and len(fields) != len(header):
                raise ValueError(f"CSV row {row_number} has incorrect width")
            if fields:
                records.append(fields)
    if not header or any(not name.strip() for name in header):
        raise ValueError("CSV column headers must be non-empty")
    lowered = [name.strip().lower() for name in header]
    if len(lowered) != len(set(lowered)):
        raise ValueError("CSV contains duplicate/colliding column names")
    df = pd.read_csv(io.StringIO(text))
    if len(df) != len(records):
        raise ValueError("CSV parser row count disagrees with validated records")
    # Bind zero-loss checks to the original tokens. This includes arbitrary
    # numeric-inferred spread columns without treating text annotations as data.
    for column_index, column in enumerate(df.columns):
        series = df[column]
        if (not pd.api.types.is_numeric_dtype(series.dtype)
                or pd.api.types.is_bool_dtype(series.dtype)):
            continue
        for row_index, decoded in enumerate(series):
            if pd.isna(decoded) or decoded != 0:
                continue
            raw = records[row_index][column_index].strip()
            try:
                exact = Decimal(raw)
                if exact != 0:
                    raise ValueError(
                        f"CSV row {row_index + 2} column {column!r} loses nonzero numeric evidence into zero"
                    )
            except InvalidOperation as exc:
                raise ValueError("CSV zero token is outside supported decimal syntax/range") from exc
    df.columns = [name.strip() for name in df.columns]
    lookup = {name.lower(): name for name in df.columns}
    time_columns = [lookup[key] for key in ("time", "datetime", "date", "timestamp") if key in lookup]
    if len(time_columns) != 1:
        raise ValueError("CSV requires exactly one time, datetime, date, or timestamp column")
    time_col = time_columns[0]
    instants = []
    for row_number, raw in enumerate(df[time_col], 2):
        try:
            instant = pd.Timestamp(raw)
            if pd.isna(instant) or instant.tzinfo is None or instant.utcoffset() is None:
                raise ValueError("missing timezone")
            instants.append(instant.tz_convert("UTC"))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"CSV row {row_number} requires a valid timezone-aware timestamp") from exc
    df = df.drop(columns=[time_col])
    df.index = pd.DatetimeIndex(instants, tz="UTC", name=time_col)
    return normalize_ohlc(df)


def inspect_quality(df: pd.DataFrame, timeframe: str) -> DataQuality:
    df = normalize_ohlc(df)
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    duplicates = int(df.index.duplicated().sum())
    unique = df[~df.index.duplicated(keep="first")]
    expected = pd.Timedelta(TIMEFRAME_MINUTES[timeframe], unit='min')
    diffs = unique.index.to_series().diff().dropna()
    ratios = [float(x / expected) for x in diffs]
    irregular = int(sum(
        not math.isclose(ratio, round(ratio), abs_tol=1e-9)
        for ratio in ratios
    ))
    missing_intervals = int(sum(
        max(0, math.floor(ratio + 1e-9) - 1) for ratio in ratios
    ))
    prices = unique[["Open", "High", "Low", "Close"]].apply(
        lambda column: column.map(lambda value: float(value) if finite_number(value) else math.nan)
    )
    finite_rows = np.isfinite(prices.to_numpy()).all(axis=1)
    nonfinite = int((~finite_rows).sum())
    nonpositive = int((
        (prices <= 0).any(axis=1) & finite_rows
    ).sum())
    invalid = int((
        (
            prices["High"] < prices[["Open", "Close", "Low"]].max(axis=1)
        )
        | (
            prices["Low"] > prices[["Open", "Close", "High"]].min(axis=1)
        )
    )[finite_rows].sum())
    return DataQuality(
        rows=len(df),
        start=str(df.index.min()),
        end=str(df.index.max()),
        duplicates=duplicates,
        missing_intervals=missing_intervals,
        irregular_intervals=irregular,
        nonfinite_prices=nonfinite,
        nonpositive_prices=nonpositive,
        invalid_ohlc=invalid,
        timezone=str(df.index.tz),
    )


def assert_usable(quality: DataQuality, *, allow_missing=0) -> None:
    if (
        not isinstance(allow_missing, int)
        or isinstance(allow_missing, bool)
        or allow_missing < 0
    ):
        raise ValueError("allow_missing must be a non-negative integer")
    failures = []
    if quality.rows < 1:
        failures.append("no price rows")
    if quality.duplicates:
        failures.append(f"{quality.duplicates} duplicate timestamps")
    if quality.missing_intervals > allow_missing:
        failures.append(f"{quality.missing_intervals} missing intervals")
    if quality.irregular_intervals:
        failures.append(f"{quality.irregular_intervals} off-grid intervals")
    if quality.nonfinite_prices:
        failures.append(f"{quality.nonfinite_prices} non-finite price rows")
    if quality.nonpositive_prices:
        failures.append(f"{quality.nonpositive_prices} nonpositive rows")
    if quality.invalid_ohlc:
        failures.append(f"{quality.invalid_ohlc} invalid OHLC rows")
    if failures:
        raise ValueError("Data quality failure: " + "; ".join(failures))


def _validate_snapshot_volume(df):
    if "Volume" in df.columns and any(
            not finite_number(value) or value < 0 for value in df["Volume"].tolist()):
        raise ValueError("Snapshot volume must be finite real and nonnegative")


def write_snapshot(df: pd.DataFrame, timeframe: str, directory) -> dict:
    df = normalize_ohlc(df)
    quality = inspect_quality(df, timeframe)
    assert_usable(quality)
    _validate_snapshot_volume(df)
    text = df.to_csv(index_label="time")
    # Preflight the exact serialized bytes through the reader before creating
    # locks/directories or replacing a previously usable snapshot pair.
    represented = _parse_ohlc_csv(text)
    represented_quality = inspect_quality(represented, timeframe)
    assert_usable(represented_quality)
    _validate_snapshot_volume(represented)
    _assert_snapshot_quality(represented_quality, asdict(quality))
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    directory = Path(directory).resolve()
    with process_file_lock(directory / f"{timeframe}.snapshot"):
        # One lock spans both publications. A crash/failure between them can
        # still leave a mismatched pair; verified readers reject that pair.
        atomic_text_write(directory / f"{timeframe}.csv", text)
        manifest = {
            "schema_version": 1,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "timeframe": timeframe, "sha256": digest,
            "quality": asdict(quality), "file": f"{timeframe}.csv",
        }
        atomic_json_write(directory / f"{timeframe}.manifest.json", manifest)
    return manifest


def _assert_snapshot_quality(actual, reported):
    """Same metadata consistency contract before publication and after load."""
    for key, value in asdict(actual).items():
        if key == "timezone":
            continue  # Source zones normalize to UTC on read.
        if key in {"start", "end"}:
            consistent = pd.Timestamp(reported[key]).tz_convert("UTC") == pd.Timestamp(value).tz_convert("UTC")
        else:
            consistent = reported[key] == value
        if not consistent:
            raise ValueError(f"Snapshot quality mismatch: {key}")


def _validate_snapshot_manifest(manifest, timeframe):
    if (type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1
            or manifest.get("timeframe") != timeframe
            or manifest.get("file") != f"{timeframe}.csv"
            or not isinstance(manifest.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", manifest["sha256"])):
        raise ValueError(f"Snapshot manifest is invalid for {timeframe}")
    try:
        aware_utc(datetime.fromisoformat(manifest["created_utc"]), "Snapshot creation timestamp")
        quality = manifest["quality"]
        if not isinstance(quality, dict):
            raise ValueError("Snapshot quality must be an object")
        numeric = [key for key in DataQuality.__dataclass_fields__ if key not in {"start", "end", "timezone"}]
        if any(type(quality[key]) is not int or quality[key] < 0 for key in numeric):
            raise ValueError("Snapshot quality counts must be nonnegative integers")
        for key in ("start", "end"):
            aware_utc(datetime.fromisoformat(quality[key]), f"Snapshot quality {key}")
        if not isinstance(quality["timezone"], str) or not quality["timezone"].strip():
            raise ValueError("Snapshot quality timezone must be non-empty text")
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"Snapshot manifest metadata is invalid: {exc}") from exc


def load_snapshot(directory, timeframe: str, *, verify=True) -> pd.DataFrame:
    if not isinstance(timeframe, str) or timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    if not isinstance(verify, bool):
        raise ValueError("Snapshot verify must be an actual boolean")
    directory = Path(directory).resolve()
    with process_file_lock(directory / f"{timeframe}.snapshot"):
        manifest = strict_json_read(directory / f"{timeframe}.manifest.json")
        _validate_snapshot_manifest(manifest, timeframe)
        path = (directory / manifest["file"]).resolve()
        try:
            path.relative_to(directory)
        except ValueError as exc:
            raise ValueError("Snapshot path escapes its directory") from exc
        content = path.read_bytes()
        if verify and hashlib.sha256(content).hexdigest() != manifest["sha256"]:
            raise ValueError(f"Snapshot hash mismatch for {timeframe}")
        # Parse exactly the bytes that were hashed; never reopen the pathname.
        df = _parse_ohlc_csv(content.decode("utf-8-sig"))
        actual = inspect_quality(df, timeframe)
        assert_usable(actual)
        _validate_snapshot_volume(df)
        if verify:
            _assert_snapshot_quality(actual, manifest["quality"])
        return df
