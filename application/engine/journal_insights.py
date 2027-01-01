"""Journal review helpers (R91 journal; R92 notes/tags/CSV; R93 honesty/by-tag;
R94 by-timeframe rendering + by-session; R95 win/loss streaks).

Pure aggregation over validated paper-trade records. Paper returns are
in R, not money, so every figure here is an R figure; nothing in this
module feeds the scanner, the gates, or any execution path.
"""
import csv
import io
import re
from datetime import date

from runtime_utils import finite_number

OUTCOMES = ("OPEN", "WIN", "LOSS", "INCONCLUSIVE")
TEXT_EXPORT_CAP = 500
NOTE_MAX_LENGTH = 1000
TAG_MAX_COUNT = 8
TAG_MAX_LENGTH = 24
_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9 _-]*$")


def normalize_tags(raw):
    """Validate/normalize journal tags from a comma string or list.
    Returns a list of lowercase tags; raises ValueError on bad input.
    Stored comma-joined; matching is exact per tag, case-insensitive."""
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = raw.split(",")
    elif isinstance(raw, (list, tuple)):
        parts = list(raw)
    else:
        raise ValueError("Invalid journal tags")
    tags = []
    for part in parts:
        if not isinstance(part, str):
            raise ValueError("Invalid journal tags")
        # Round 127 B11 (Round 124 P2h): refuse a control
        # character in a tag part before the whitespace collapse
        # below, which would otherwise turn it into a space.
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F
               or 0x80 <= ord(ch) <= 0x9F for ch in part):
            raise ValueError("Invalid journal tag")
        tag = " ".join(part.strip().lower().split())
        if not tag:
            continue
        if len(tag) > TAG_MAX_LENGTH or not _TAG_RE.match(tag):
            raise ValueError("Invalid journal tag")
        if tag not in tags:
            tags.append(tag)
    if len(tags) > TAG_MAX_COUNT:
        raise ValueError("Too many journal tags")
    return tags


def validate_note(raw):
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError("Invalid journal note")
    # Round 127 B4: normalise CRLF to LF before the control check,
    # so a CRLF multi-line note is accepted where the LF version
    # is. A lone CR is still refused (fail-closed).
    note = raw.strip().replace("\r\n", "\n")
    if len(note) > NOTE_MAX_LENGTH:
        raise ValueError("Journal note is too long")
    # Round 127 B5 (Round 122 P2a, extended Rounds 123/124): the
    # check missed DEL (0x7f) and the C1 range 0x80-0x9f.
    if any((ord(ch) < 0x20 and ch not in "\n\t")
           or ord(ch) == 0x7F or 0x80 <= ord(ch) <= 0x9F
           for ch in note):
        raise ValueError("Journal note contains control characters")
    return note


def trade_tags(trade):
    try:
        return normalize_tags(trade.get("journal_tags") or "")
    except ValueError:
        return []


def _opened_date(trade):
    return str(trade.get("opened_utc", ""))[:10]


def filter_trades(trades, *, query="", setup="", timeframe="",
                  date_from=None, date_to=None, tag=""):
    """Return the subset matching every supplied filter (newest first
    order is preserved from the caller)."""
    needle = query.strip().lower()
    out = []
    for trade in trades:
        if setup and trade.get("pattern") != setup:
            continue
        if timeframe and trade.get("timeframe") != timeframe:
            continue
        if tag and tag not in trade_tags(trade):
            continue
        opened = _opened_date(trade)
        if date_from or date_to:
            # Round 127 B14 (Round 125 P2l): a malformed opened
            # stamp compared lexicographically, so it passed a
            # date_from-only filter and failed a date_to filter.
            # Exclude unparseable stamps from date-filtered views.
            try:
                parse_filter_date(opened, "opened")
            except ValueError:
                continue
        if date_from and opened < date_from:
            continue
        if date_to and opened > date_to:
            continue
        if needle:
            haystack = " ".join(str(trade.get(key, "")) for key in
                                ("id", "symbol", "side", "timeframe",
                                 "pattern", "status", "reason",
                                 "journal_note", "journal_tags")).lower()
            if needle not in haystack:
                continue
        out.append(trade)
    return out


def _group(trades, key):
    buckets = {}
    for trade in trades:
        name = str(trade.get(key, "") or "—")
        bucket = buckets.setdefault(name, {"name": name, "count": 0,
                                           "wins": 0, "losses": 0,
                                           "total_r": 0.0})
        bucket["count"] += 1
        if trade.get("status") == "WIN":
            bucket["wins"] += 1
        elif trade.get("status") == "LOSS":
            bucket["losses"] += 1
        if finite_number(trade.get("pnl_r")):
            bucket["total_r"] += float(trade["pnl_r"])
    rows = []
    for bucket in buckets.values():
        decided = bucket["wins"] + bucket["losses"]
        rows.append({
            **bucket,
            "decided": decided,
            "win_rate": (bucket["wins"] / decided * 100.0) if decided else None,
            "avg_r": (bucket["total_r"] / decided) if decided else None,
        })
    rows.sort(key=lambda row: (-row["count"], row["name"]))
    return rows


def _group_by_tag(trades):
    """Per-tag aggregates. A multi-tag trade counts under each of
    its tags (labelled as such in the UI), so tag counts can sum
    to more than the trade count."""
    buckets = {}
    for trade in trades:
        for tag in trade_tags(trade):
            bucket = buckets.setdefault(tag, {"name": tag, "count": 0,
                                              "wins": 0, "losses": 0,
                                              "total_r": 0.0})
            bucket["count"] += 1
            if trade.get("status") == "WIN":
                bucket["wins"] += 1
            elif trade.get("status") == "LOSS":
                bucket["losses"] += 1
            if finite_number(trade.get("pnl_r")):
                bucket["total_r"] += float(trade["pnl_r"])
    rows = []
    for bucket in buckets.values():
        decided = bucket["wins"] + bucket["losses"]
        rows.append({
            **bucket,
            "decided": decided,
            "win_rate": (bucket["wins"] / decided * 100.0) if decided else None,
            "avg_r": (bucket["total_r"] / decided) if decided else None,
        })
    rows.sort(key=lambda row: (-row["count"], row["name"]))
    return rows


# Killzone windows (UTC), mirroring signal_filter.KILLZONES and the
# dashboard session clock: Asian 00-02, London 07-09, New York 12-14.
SESSION_WINDOWS = (("Asian (00-02 UTC)", 0, 2),
                   ("London (07-09 UTC)", 7, 9),
                   ("New York (12-14 UTC)", 12, 14))
OUTSIDE_SESSION = "Outside windows (UTC)"


def session_name(opened_utc):
    """Killzone window for an opened_utc stamp, or the explicit
    outside-windows bucket. Windows never overlap, so a trade lands
    in at most one window by construction."""
    text = str(opened_utc or "")
    hour = None
    if len(text) >= 13 and text[10] in ("T", " "):
        try:
            hour = int(text[11:13])
        except ValueError:
            hour = None
    if hour is not None and 0 <= hour <= 23:
        for name, start, end in SESSION_WINDOWS:
            if start <= hour < end:
                return name
    return OUTSIDE_SESSION


def _group_by_session(trades):
    buckets = {}
    for trade in trades:
        name = session_name(trade.get("opened_utc"))
        bucket = buckets.setdefault(name, {"name": name, "count": 0,
                                           "wins": 0, "losses": 0,
                                           "total_r": 0.0})
        bucket["count"] += 1
        if trade.get("status") == "WIN":
            bucket["wins"] += 1
        elif trade.get("status") == "LOSS":
            bucket["losses"] += 1
        if finite_number(trade.get("pnl_r")):
            bucket["total_r"] += float(trade["pnl_r"])
    order = [name for name, _s, _e in SESSION_WINDOWS] + [OUTSIDE_SESSION]
    rows = []
    for name in order:
        bucket = buckets.get(name)
        if bucket is None:
            continue
        decided = bucket["wins"] + bucket["losses"]
        rows.append({
            **bucket,
            "decided": decided,
            "win_rate": (bucket["wins"] / decided * 100.0) if decided else None,
            "avg_r": (bucket["total_r"] / decided) if decided else None,
        })
    return rows


def _streaks(trades):
    """Current/longest win/loss streaks (Round 95). Decided trades
    only, chronological by opened stamp then id: OPEN and
    INCONCLUSIVE break nothing and count for nothing (stated in
    the UI strip), so an open trade never ends a streak."""
    decided = [t for t in trades if t.get("status") in ("WIN", "LOSS")]
    decided.sort(key=lambda t: (str(t.get("opened_utc", "")),
                                t.get("id") if type(t.get("id")) is int
                                else 0))
    longest = {"WIN": 0, "LOSS": 0}
    run_outcome = None
    run_length = 0
    for trade in decided:
        outcome = trade["status"]
        run_length = run_length + 1 if outcome == run_outcome else 1
        run_outcome = outcome
        longest[outcome] = max(longest[outcome], run_length)
    return {
        "current_outcome": run_outcome,
        "current_count": run_length,
        "longest_win": longest["WIN"],
        "longest_loss": longest["LOSS"],
        "decided": len(decided),
    }


def summarize(trades):
    """Aggregate a filtered journal set. Win rate and averages use
    decided (WIN/LOSS) trades only; OPEN and INCONCLUSIVE never count
    as wins or losses."""
    counts = {outcome: 0 for outcome in OUTCOMES}
    total_r = 0.0
    win_r = []
    loss_r = []
    for trade in trades:
        status = trade.get("status")
        if status in counts:
            counts[status] += 1
        if finite_number(trade.get("pnl_r")):
            value = float(trade["pnl_r"])
            total_r += value
            if status == "WIN":
                win_r.append(value)
            elif status == "LOSS":
                loss_r.append(value)
    decided = counts["WIN"] + counts["LOSS"]
    return {
        "r_distribution": _r_distribution(trades),
        "count": len(trades),
        "counts": counts,
        "decided": decided,
        "win_rate": (counts["WIN"] / decided * 100.0) if decided else None,
        "total_r": total_r,
        "avg_r": (total_r / decided) if decided else None,
        "avg_win_r": (sum(win_r) / len(win_r)) if win_r else None,
        "avg_loss_r": (sum(loss_r) / len(loss_r)) if loss_r else None,
        "by_setup": _group(trades, "pattern"),
        "by_tag": _group_by_tag(trades),
        "by_outcome": _group(trades, "status"),
        "by_timeframe": _group(trades, "timeframe"),
        "by_session": _group_by_session(trades),
        "streaks": _streaks(trades),
    }


R_BUCKETS = (("<-2R", None, -2.0), ("-2..-1R", -2.0, -1.0),
             ("-1..0R", -1.0, 0.0), ("0..1R", 0.0, 1.0),
             ("1..2R", 1.0, 2.0), ("≥2R", 2.0, None))


def _r_distribution(trades):
    """Decided-trade R histogram. Buckets are [low, high); the outer
    buckets are open-ended. Empty input yields zero counts, honestly."""
    buckets = [{"label": label, "low": low, "high": high, "count": 0}
               for label, low, high in R_BUCKETS]
    for trade in trades:
        if trade.get("status") not in ("WIN", "LOSS"):
            continue
        if not finite_number(trade.get("pnl_r")):
            continue
        value = float(trade["pnl_r"])
        for bucket in buckets:
            if (bucket["low"] is None or value >= bucket["low"]) and \
                    (bucket["high"] is None or value < bucket["high"]):
                bucket["count"] += 1
                break
    return buckets


def _fmt_r(value):
    return "—" if value is None else f"{value:+.2f}R"


def _streak_line(streaks):
    """One honest streak line for the text export (Round 95)."""
    if not streaks.get("decided"):
        return ("Streaks (decided only; open/inconclusive ignored): "
                "no decided trades yet.")
    outcome = streaks.get("current_outcome")
    word = "win" if outcome == "WIN" else "loss"
    count = streaks.get("current_count") or 0
    return (f"Streaks (decided only; open/inconclusive ignored): "
            f"current {count} {word}{'s' if count != 1 else ''}, "
            f"longest {streaks.get('longest_win', 0)} wins / "
            f"{streaks.get('longest_loss', 0)} losses.")


def format_journal_text(trades, summary, filters, *, cap=TEXT_EXPORT_CAP):
    """Plain-text export of the filtered view (allowlisted fields only:
    no broker identity/context, no raw events)."""
    lines = [
        "BTCUSD Desktop — paper journal review (simulated, R only)",
        f"Exported trades: {min(len(trades), cap)} of {len(trades)} matching",
        "Filters: " + ", ".join(
            f"{key}={value or 'any'}" for key, value in filters.items()),
        f"Decided: {summary['decided']}  Wins: {summary['counts']['WIN']}  "
        f"Losses: {summary['counts']['LOSS']}  Open: {summary['counts']['OPEN']}  "
        f"Inconclusive: {summary['counts']['INCONCLUSIVE']}",
        "Win rate: " + ("—" if summary["win_rate"] is None
                         else f"{summary['win_rate']:.1f}%")
        + f"  Total: {_fmt_r(summary['total_r'])}"
        + f"  Avg/decided: {_fmt_r(summary['avg_r'])}",
        _streak_line(summary.get("streaks") or {}),
        "",
        "By setup:",
    ]
    for row in summary["by_setup"]:
        rate = "—" if row["win_rate"] is None else f"{row['win_rate']:.0f}%"
        lines.append(f"  {row['name']}: n={row['count']} decided={row['decided']} "
                     f"win%={rate} total={_fmt_r(row['total_r'])} "
                     f"avg={_fmt_r(row['avg_r'])}")
    if summary.get("by_tag"):
        lines.append("By tag (multi-tag trades count under each tag):")
        for row in summary["by_tag"]:
            rate = "—" if row["win_rate"] is None else f"{row['win_rate']:.0f}%"
            lines.append(f"  {row['name']}: n={row['count']} decided={row['decided']} "
                         f"win%={rate} total={_fmt_r(row['total_r'])} "
                         f"avg={_fmt_r(row['avg_r'])}")
    for title, key in (("By timeframe:", "by_timeframe"),
                       ("By session (opened, UTC):", "by_session")):
        if summary.get(key):
            lines.append(title)
            for row in summary[key]:
                rate = "—" if row["win_rate"] is None else f"{row['win_rate']:.0f}%"
                lines.append(f"  {row['name']}: n={row['count']} decided={row['decided']} "
                             f"win%={rate} total={_fmt_r(row['total_r'])} "
                             f"avg={_fmt_r(row['avg_r'])}")
    lines += ["", "Trades (newest first):"]
    for trade in trades[:cap]:
        lines.append(
            f"#{trade.get('id')} {str(trade.get('opened_utc', ''))[:19]} "
            f"{trade.get('symbol')} {trade.get('side')} {trade.get('timeframe')} "
            f"{trade.get('pattern')} entry={trade.get('entry')} "
            f"sl={trade.get('sl')} tp={trade.get('tp')} "
            f"{trade.get('status')} {_fmt_r(trade.get('pnl_r') if finite_number(trade.get('pnl_r')) else None)}")
        tags = trade_tags(trade)
        if tags:
            lines.append("    tags: " + ", ".join(tags))
        note = str(trade.get("journal_note") or "").strip()
        if note:
            lines.append("    note: " + note.replace("\n", " / "))
    if len(trades) > cap:
        lines.append(f"… truncated at {cap} trades; narrow the filters for a full export.")
    lines.append("Quote-sampled simulation; not account P&L or profitability evidence.")
    return "\n".join(lines) + "\n"


def parse_filter_date(value, label):
    """Strict YYYY-MM-DD or None; raises ValueError otherwise."""
    if value in (None, ""):
        return None
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError(f"Invalid {label} date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {label} date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"Invalid {label} date")
    return value


CSV_FIELDS = ("id", "opened_utc", "closed_utc", "symbol", "side",
              "timeframe", "pattern", "entry", "sl", "tp", "status",
              "exit_price", "pnl_r", "reason", "journal_tags",
              "journal_note")


def format_journal_csv(trades, *, cap=TEXT_EXPORT_CAP):
    """CSV export of the filtered view (allowlisted fields only).
    Spreadsheet formula injection is neutralised with a leading
    apostrophe on text cells starting with = + - @ or tab/CR."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_FIELDS)
    for trade in trades[:cap]:
        row = []
        for key in CSV_FIELDS:
            value = trade.get(key)
            if value is None:
                row.append("")
            elif isinstance(value, str):
                if value[:1] in ("=", "+", "-", "@", "\t", "\r"):
                    value = "'" + value
                row.append(value)
            else:
                row.append(value)
        writer.writerow(row)
    if len(trades) > cap:
        # Round 93: never truncate silently — an archived journal
        # must not look complete when it is not.
        writer.writerow([
            f"# TRUNCATED: exported {cap} of {len(trades)} matching "
            "trades; narrow the filters for a full export."])
    return buffer.getvalue()
