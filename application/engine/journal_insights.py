"""Read-only journal review helpers (Round 91, Bundle A).

Pure aggregation over validated paper-trade records. Paper returns are
in R, not money, so every figure here is an R figure; nothing in this
module feeds the scanner, the gates, or any execution path.
"""
from datetime import date

from runtime_utils import finite_number

OUTCOMES = ("OPEN", "WIN", "LOSS", "INCONCLUSIVE")
TEXT_EXPORT_CAP = 500


def _opened_date(trade):
    return str(trade.get("opened_utc", ""))[:10]


def filter_trades(trades, *, query="", setup="", timeframe="",
                  date_from=None, date_to=None):
    """Return the subset matching every supplied filter (newest first
    order is preserved from the caller)."""
    needle = query.strip().lower()
    out = []
    for trade in trades:
        if setup and trade.get("pattern") != setup:
            continue
        if timeframe and trade.get("timeframe") != timeframe:
            continue
        opened = _opened_date(trade)
        if date_from and opened < date_from:
            continue
        if date_to and opened > date_to:
            continue
        if needle:
            haystack = " ".join(str(trade.get(key, "")) for key in
                                ("id", "symbol", "side", "timeframe",
                                 "pattern", "status", "reason")).lower()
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
        "count": len(trades),
        "counts": counts,
        "decided": decided,
        "win_rate": (counts["WIN"] / decided * 100.0) if decided else None,
        "total_r": total_r,
        "avg_r": (total_r / decided) if decided else None,
        "avg_win_r": (sum(win_r) / len(win_r)) if win_r else None,
        "avg_loss_r": (sum(loss_r) / len(loss_r)) if loss_r else None,
        "by_setup": _group(trades, "pattern"),
        "by_outcome": _group(trades, "status"),
        "by_timeframe": _group(trades, "timeframe"),
    }


def _fmt_r(value):
    return "—" if value is None else f"{value:+.2f}R"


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
        "",
        "By setup:",
    ]
    for row in summary["by_setup"]:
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
