"""Backtest run history (Round 93 Bundle D).

Bounded summaries of completed runs beside the existing results
file, so two runs can be compared instead of each run overwriting
the last. Read-only over stored summaries: run execution,
validation, and readiness semantics are untouched. A corrupt
history file degrades to empty-with-note and never blocks results.
Only allowlisted provenance/metric fields are stored — no trade
records, no account data.
"""
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from runtime_utils import atomic_json_write, process_file_lock, strict_json_loads

HISTORY_FILENAME = "backtest_run_history.json"
HISTORY_CAP = 50

METRIC_FIELDS = ("total_trades", "wins", "losses", "win_rate",
                 "total_r", "avg_win_r", "avg_loss_r", "profit_factor",
                 "expectancy_r", "max_drawdown_r",
                 "average_holding_bars", "adequate_sample")
PARAM_FIELDS = ("requested_timeframes", "requested_bars_per_timeframe",
                "warmup_bars", "spread_price_units",
                "slippage_price_units", "commission_per_lot_per_side",
                "next_bar_entry", "same_bar_policy", "bar_price_basis")


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def _text(value, cap=120):
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())[:cap].strip()
    return text or None


def summarize_run(results, *, recorded_utc=None):
    """Allowlisted summary of one completed run's results dict."""
    if not isinstance(results, dict):
        raise ValueError("Backtest results must be an object")
    engine = results.get("engine") if isinstance(
        results.get("engine"), dict) else {}
    coverage = engine.get("history_coverage") if isinstance(
        engine.get("history_coverage"), dict) else {}
    metrics = {}
    for field in METRIC_FIELDS:
        value = results.get(field)
        metrics[field] = value if isinstance(value, bool) else _number(value)
    params = {}
    for field in PARAM_FIELDS:
        value = coverage.get(field, engine.get(field))
        if isinstance(value, list):
            params[field] = [_text(item, 8) for item in value
                             if _text(item, 8)][:8]
        elif isinstance(value, bool):
            params[field] = value
        elif isinstance(value, (int, float)):
            params[field] = _number(value)
        else:
            params[field] = _text(value)
    stamp = recorded_utc or datetime.now(timezone.utc).isoformat(
        timespec="seconds")
    summary = {
        "recorded_utc": _text(stamp, 40),
        "generated_utc": _text(results.get("generated"), 40),
        "engine": _text(engine.get("name")) or "unknown",
        "data_fingerprint": _text(engine.get("data_fingerprint"), 128),
        "metrics": metrics,
        "params": params,
    }
    digest = hashlib.sha256(json.dumps(
        summary, sort_keys=True, default=str).encode()).hexdigest()
    summary["run_id"] = digest[:16]
    return summary


def _clean_stored(raw):
    """Re-validate a stored summary through the same allowlist."""
    if not isinstance(raw, dict):
        return None
    try:
        metrics = raw.get("metrics") if isinstance(
            raw.get("metrics"), dict) else {}
        params = raw.get("params") if isinstance(
            raw.get("params"), dict) else {}
        rebuilt = {
            "generated": raw.get("generated_utc"),
            "engine": {"name": raw.get("engine"),
                       "data_fingerprint": raw.get("data_fingerprint"),
                       "history_coverage": params, **params},
            **metrics,
        }
        return summarize_run(rebuilt, recorded_utc=raw.get("recorded_utc"))
    except (ValueError, TypeError):
        return None


def load_history(path):
    """(runs newest-first, note). Missing file is an empty history;
    corrupt content degrades to empty-with-note, never an exception
    that could block the results view."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], ""
    except OSError as exc:
        return [], f"Run history unreadable: {type(exc).__name__}"
    try:
        payload = strict_json_loads(text, require_object=False)
    except ValueError:
        return [], "Run history file is corrupt; showing no stored runs."
    if not isinstance(payload, list):
        return [], "Run history file is corrupt; showing no stored runs."
    runs = []
    dropped = 0
    for raw in payload:
        clean = _clean_stored(raw)
        if clean is None:
            dropped += 1
        else:
            runs.append(clean)
    note = (f"{dropped} stored run(s) were invalid and skipped."
            if dropped else "")
    return list(reversed(runs[-HISTORY_CAP:])), note


def record_run(path, results, *, recorded_utc=None):
    """Append one completed run, bounded to HISTORY_CAP. A corrupt
    existing file is replaced by the new history (the read path has
    already reported it); recording never raises into the caller
    unless the write itself fails."""
    summary = summarize_run(results, recorded_utc=recorded_utc)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with process_file_lock(path):
        existing, _note = load_history(path)
        runs = list(reversed(existing))  # back to oldest-first
        runs.append(summary)
        atomic_json_write(path, runs[-HISTORY_CAP:])
    return summary
