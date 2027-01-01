"""Backtest run history (Round 93 Bundle D; Round 94 robustness/export).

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
import re
from datetime import datetime, timezone
from pathlib import Path

from runtime_utils import atomic_json_write, process_file_lock, strict_json_loads

HISTORY_FILENAME = "backtest_run_history.json"
HISTORY_CAP = 50
# Round 94: load bound. Fifty allowlisted summaries are tens of KB;
# anything near this size is junk or tampering, not history.
HISTORY_MAX_BYTES = 1024 * 1024

METRIC_FIELDS = ("total_trades", "wins", "losses", "win_rate",
                 "total_r", "avg_win_r", "avg_loss_r", "profit_factor",
                 "expectancy_r", "max_drawdown_r",
                 "average_holding_bars", "adequate_sample")
_RUN_ID_RE = re.compile(r"^[0-9a-f]{16}(-[0-9]+)?$")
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
        # Round 94: only adequate_sample is legitimately boolean;
        # a boolean metric (total_trades: true) is rejected to None.
        if field == "adequate_sample":
            metrics[field] = value if isinstance(value, bool) else None
        else:
            metrics[field] = _number(value)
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
        clean = summarize_run(rebuilt, recorded_utc=raw.get("recorded_utc"))
        # Round 127 B1 (Round 114 P2, widened by Round 125 P2k):
        # out-of-range metrics load verbatim from a hand-edited
        # history file. Clamp them to None at load — counts must
        # be non-negative integers, win_rate in [0, 1],
        # profit_factor and average_holding_bars non-negative.
        # max_drawdown_r is NOT clamped: drawdown is
        # equity_r - peak, so a negative value is the convention.
        # total_r / avg_win_r / avg_loss_r / expectancy_r carry no
        # range (they are legitimately negative), and
        # adequate_sample is already boolean-gated by summarize_run.
        clean_metrics = clean["metrics"]
        for field in ("total_trades", "wins", "losses"):
            value = clean_metrics[field]
            if not isinstance(value, int) or isinstance(value, bool) \
                    or value < 0:
                clean_metrics[field] = None
        value = clean_metrics["win_rate"]
        if value is None or value < 0 or value > 1:
            clean_metrics["win_rate"] = None
        for field in ("profit_factor", "average_holding_bars"):
            value = clean_metrics[field]
            if value is None or value < 0:
                clean_metrics[field] = None
        # Round 127 B10 (Round 124 P2g): a non-list
        # requested_timeframes survives summarize_run with its type
        # changed (a str stays a str, an int stays an int). Drop it
        # to None at load; only a list is a params value.
        if "requested_timeframes" in params and not isinstance(
                params["requested_timeframes"], list):
            clean["params"]["requested_timeframes"] = None
        stored_id = raw.get("run_id")
        if isinstance(stored_id, str) and _RUN_ID_RE.match(stored_id):
            clean["run_id"] = stored_id
        return clean
    except (ValueError, TypeError):
        return None


def load_history(path):
    """(runs newest-first, note). Missing file is an empty history;
    corrupt content degrades to empty-with-note, never an exception
    that could block the results view."""
    path = Path(path)
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return [], ""
    except OSError as exc:
        return [], f"Run history unreadable: {type(exc).__name__}"
    if size > HISTORY_MAX_BYTES:
        return [], (f"Run history file is oversized ({size} bytes, "
                    f"limit {HISTORY_MAX_BYTES}); showing no stored runs.")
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
    # Round 94: validate only the newest HISTORY_CAP entries; older
    # overflow is reported accurately instead of re-validating junk.
    overflow = max(0, len(payload) - HISTORY_CAP)
    runs = []
    dropped = 0
    for raw in payload[-HISTORY_CAP:]:
        clean = _clean_stored(raw)
        if clean is None:
            dropped += 1
        else:
            runs.append(clean)
    notes = []
    if overflow:
        notes.append(f"{overflow} older stored run(s) beyond the "
                     f"{HISTORY_CAP}-run bound were not loaded.")
    if dropped:
        notes.append(f"{dropped} stored run(s) were invalid and skipped.")
    return list(reversed(runs)), " ".join(notes)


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
        # Round 94: identical same-second runs share a content digest;
        # make the stored id unique with an explicit suffix instead of
        # silently deduping a real second run.
        taken = {run.get("run_id") for run in runs}
        if summary["run_id"] in taken:
            suffix = 2
            while f"{summary['run_id']}-{suffix}" in taken:
                suffix += 1
            summary = {**summary, "run_id": f"{summary['run_id']}-{suffix}"}
        runs.append(summary)
        atomic_json_write(path, runs[-HISTORY_CAP:])
    return summary


def clear_history(path):
    """Remove all stored run summaries; return how many were stored.
    Bounded load first, so an oversized/corrupt file reports 0 and is
    replaced with an empty history."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with process_file_lock(path):
        existing, _note = load_history(path)
        atomic_json_write(path, [])
    return len(existing)


def _csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


HISTORY_CSV_FIELDS = ("run_id", "recorded_utc", "generated_utc", "engine",
                      "data_fingerprint") + METRIC_FIELDS


def format_history_csv(runs):
    """CSV of stored summaries (allowlisted fields, explicit count,
    formula-safe). Research evidence, not profitability proof."""
    import csv
    import io
    rows = runs if isinstance(runs, list) else []
    buffer = io.StringIO()
    buffer.write("# BTCUSD backtest run history (stored summaries; "
                 f"research evidence, not profitability proof): "
                 f"{len(rows)} runs, newest first.\n")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(HISTORY_CSV_FIELDS)
    for run in rows:
        metrics = run.get("metrics") if isinstance(
            run.get("metrics"), dict) else {}
        writer.writerow([_csv_cell(run.get(key) if key in run
                                   else metrics.get(key))
                         for key in HISTORY_CSV_FIELDS])
    return buffer.getvalue()


def format_history_json(runs, note=""):
    """JSON export of stored summaries with explicit count."""
    rows = runs if isinstance(runs, list) else []
    return json.dumps({
        "format": "BTCUSD backtest run history",
        "exported_runs": len(rows),
        "note": note,
        "model": "Stored run summaries (allowlisted metrics and "
                 "provenance); research evidence, not profitability proof.",
        "runs": rows,
    }, indent=2) + "\n"
