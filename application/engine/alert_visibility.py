"""Alert & webhook visibility (Round 93 Bundle A; R95 filtering).

The scanner is a separate process from the web server, so the
webhook delivery log used to die with it and the hash-chained audit
log had no reader. This module persists delivery outcomes to a
bounded file under the data dir and summarises allowlisted audit
events for display. Entries carry time/outcome/status/kind only —
never the webhook URL, a token, or any account data. Read-only
display data: nothing here feeds alerts, gates, or execution.
"""
import json
import math
from datetime import datetime
from pathlib import Path

from runtime_utils import atomic_text_write, process_file_lock

DELIVERY_LOG_FILENAME = "webhook_deliveries.jsonl"
DELIVERY_LOG_CAP = 200          # persisted entries kept (bounded file)
DELIVERY_READ_BYTES = 262144    # bounded tail read
OUTCOMES = ("delivered", "http_error", "network_error", "invalid_url",
            "throttled", "dropped_queue_full", "dropped_closed")
KINDS = ("alert", "test")

# Audit event types that describe alert decisions. Health snapshots,
# intelligence packets and history-quality reports are deliberately
# excluded: this is an alert history, not a raw payload dump.
ALERT_EVENT_TYPES = ("signal_decision", "paper_admission",
                     "entry_lifecycle_block", "candle_matrix_block",
                     "vote_block", "drift_quarantine", "news_block")


def clean_delivery_entry(raw):
    """Allowlisted delivery entry or None. Any extra field (a URL, a
    token, a payload) is dropped, never echoed back."""
    if not isinstance(raw, dict):
        return None
    outcome = raw.get("outcome")
    kind = raw.get("kind")
    stamp = raw.get("time_utc")
    status = raw.get("http_status")
    if outcome not in OUTCOMES or kind not in KINDS:
        return None
    if not isinstance(stamp, str) or len(stamp) > 40:
        return None
    try:
        datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if status is not None and (type(status) is not int
                               or not 100 <= status <= 599):
        return None
    return {"time_utc": stamp, "kind": kind, "outcome": outcome,
            "http_status": status}


def append_delivery_entry(path, entry, *, cap=DELIVERY_LOG_CAP):
    """Append one entry to the bounded persisted log. When the file
    grows past ``cap`` lines it is rewritten to the newest ``cap``
    (valid entries only), so the file stays bounded forever."""
    clean = clean_delivery_entry(entry)
    if clean is None:
        raise ValueError("Invalid webhook delivery entry")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(clean, separators=(",", ":")) + "\n"
    with process_file_lock(path):
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        # Round 94: tail-bounded cap check. A tampered/oversized file
        # is never re-read whole on append; the newest tail window is
        # enough to decide and to self-heal to the cap.
        size = path.stat().st_size
        window = max(DELIVERY_READ_BYTES, cap * 512)
        with path.open("rb") as handle:
            truncated = size > window
            if truncated:
                handle.seek(size - window)
                handle.readline()  # drop the partial first line
            text = handle.read().decode("utf-8", errors="replace")
        lines = text.splitlines()
        if truncated or len(lines) > cap:
            kept = []
            for raw_line in lines:
                try:
                    parsed = clean_delivery_entry(json.loads(raw_line))
                except ValueError:
                    parsed = None
                if parsed is not None:
                    kept.append(json.dumps(parsed, separators=(",", ":")))
            atomic_text_write(path, "\n".join(kept[-cap:]) + "\n")
    return clean


def read_delivery_log(path, *, limit=50):
    """Bounded tail of the persisted log, oldest first. Corrupt lines
    are counted and skipped, never fatal and never echoed."""
    if type(limit) is not int or not 1 <= limit <= DELIVERY_LOG_CAP:
        raise ValueError("Invalid delivery log limit")
    path = Path(path)
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return {"exists": False, "entries": [], "corrupt_lines": 0,
                "last": None}
    with path.open("rb") as handle:
        if size > DELIVERY_READ_BYTES:
            handle.seek(size - DELIVERY_READ_BYTES)
            handle.readline()  # drop the partial first line
        text = handle.read().decode("utf-8", errors="replace")
    entries = []
    corrupt = 0
    for raw_line in text.splitlines():
        if not raw_line.strip():
            continue
        try:
            parsed = clean_delivery_entry(json.loads(raw_line))
        except ValueError:
            parsed = None
        if parsed is None:
            corrupt += 1
        else:
            entries.append(parsed)
    entries = entries[-limit:]
    return {"exists": True, "entries": entries, "corrupt_lines": corrupt,
            "last": entries[-1] if entries else None}


def _clean_text(value, cap=160):
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())[:cap].strip()
    return text or None


def _clean_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


ALERT_SIDES = ("BUY", "SELL")
ALERT_TIMEFRAMES = ("M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1")


def summarize_audit_events(rows, *, limit=50, event_type="", side="",
                           timeframe=""):
    """Newest-first allowlisted alert summaries from verified audit
    rows. Only named scalar fields survive; nested payloads (vote
    internals, matrices, trade plans) never reach the API.

    Round 95: optional filters over allowlisted fields only
    (event type / side / timeframe), validated here so a bad
    filter is a caller error, never a silent unfiltered read.
    Filtering applies before the limit, so limit counts matches."""
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("Invalid alert history limit")
    if event_type and event_type not in ALERT_EVENT_TYPES:
        raise ValueError("Invalid alert event type filter")
    if side and side not in ALERT_SIDES:
        raise ValueError("Invalid alert side filter")
    if timeframe and timeframe not in ALERT_TIMEFRAMES:
        raise ValueError("Invalid alert timeframe filter")
    out = []
    for row in reversed(rows):
        if not isinstance(row, dict):
            continue
        row_type = row.get("event_type")
        if row_type not in ALERT_EVENT_TYPES:
            continue
        if event_type and row_type != event_type:
            continue
        entry = {
            "time_utc": _clean_text(row.get("event_time_utc"), 40),
            "event_type": row_type,
            "pattern": _clean_text(row.get("pattern") or row.get("name")),
            "timeframe": _clean_text(row.get("timeframe"), 8),
            "side": _clean_text(row.get("side") or row.get("signal"), 8),
            "grade": _clean_text(row.get("grade"), 4),
            "ranking_score": _clean_number(row.get("ranking_score")),
            "reason": None,
        }
        reason = _clean_text(row.get("reason"))
        if reason is None:
            for nested_key in ("vote", "drift", "portfolio_risk"):
                nested = row.get(nested_key)
                if isinstance(nested, dict):
                    reason = _clean_text(nested.get("reason"))
                    if reason:
                        break
        entry["reason"] = reason
        if side and entry["side"] != side:
            continue
        if timeframe and entry["timeframe"] != timeframe:
            continue
        if row_type == "paper_admission":
            trade_id = row.get("trade_id")
            entry["trade_id"] = trade_id if type(trade_id) is int else None
            admission = row.get("portfolio_risk")
            entry["admitted"] = bool(trade_id) and (
                not isinstance(admission, dict)
                or admission.get("allowed") is not False)
        out.append(entry)
        if len(out) >= limit:
            break
    return out


def _csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def format_delivery_csv(data):
    """CSV of the allowlisted delivery log (Round 94). Explicit row
    count up top; formula-safe text cells; no URL exists to leak."""
    import csv
    import io
    entries = data.get("entries", []) if isinstance(data, dict) else []
    buffer = io.StringIO()
    buffer.write("# BTCUSD webhook deliveries (allowlisted outcomes; "
                 f"the webhook URL is never stored): {len(entries)} "
                 "entries, oldest first.\n")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("time_utc", "kind", "outcome", "http_status"))
    for entry in entries:
        writer.writerow([_csv_cell(entry.get(key)) for key in
                         ("time_utc", "kind", "outcome", "http_status")])
    return buffer.getvalue()


ALERT_CSV_FIELDS = ("time_utc", "event_type", "pattern", "timeframe",
                    "side", "grade", "ranking_score", "reason")


def format_alert_history_csv(alerts, *, verified_rows=None, filters=None):
    """CSV of allowlisted alert summaries (Round 94). Same fields
    the panel shows; explicit row count; formula-safe."""
    import csv
    import io
    rows = alerts if isinstance(alerts, list) else []
    buffer = io.StringIO()
    verified = (f" from {verified_rows} verified audit rows"
                if type(verified_rows) is int else "")
    active = ""
    if isinstance(filters, dict):
        parts = [f"{key}={value}" for key, value in filters.items()
                 if value]
        if parts:
            active = "; filters: " + ", ".join(parts)
    buffer.write("# BTCUSD alert history (allowlisted decisions from "
                 f"the verified audit chain): {len(rows)} alerts"
                 f"{verified}{active}, newest first.\n")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(ALERT_CSV_FIELDS)
    for alert in rows:
        writer.writerow([_csv_cell(alert.get(key))
                         for key in ALERT_CSV_FIELDS])
    return buffer.getvalue()
