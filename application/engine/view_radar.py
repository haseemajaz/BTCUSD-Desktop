"""Independent saved radar/matrix views; never live trade authorization."""
import io
from console_packets import show_saved, validate_radar, validate_matrix


def render_radar(radar):
    validate_radar(radar)
    output = io.StringIO()
    def emit(*args, **kwargs):
        print(*args, file=output, **kwargs)
    emit("="*82)
    emit("BTCUSD SUPER AGENT — UPCOMING TRADE RADAR")
    emit("="*82)
    emit("WATCHLIST ONLY — every setup still requires its trigger and all safety gates.\n")
    rows=radar.get("candidates") or []
    if not rows:
        emit("No radar candidates yet. Start scanner.py and wait for a complete cycle.")
    for index,row in enumerate(rows,1):
        blockers=row.get("blockers") or []
        emit(
            f"{index:>2}. [{row.get('stage')}] {row.get('direction')} "
            f"{row.get('timeframe')} — {row.get('setup')} "
            f"({float(row.get('readiness',0)):.0f}% ready)"
        )
        emit(
            f"    Trigger {row.get('trigger'):,.2f} | Invalidation "
            f"{row.get('invalidation'):,.2f} | T1 {row.get('target1'):,.2f} | "
            f"T2 {row.get('target2'):,.2f}"
        )
        emit(f"    Window: {row.get('estimated_window')} | Candle: {row.get('candle_bias')}")
        if blockers:
            emit("    BLOCKERS: "+"; ".join(blockers))
        emit("    Why: "+"; ".join(row.get("reasons") or []))
        emit()
    
    return output.getvalue()


def render_matrix(matrix):
    validate_matrix(matrix)
    output = io.StringIO()
    def emit(*args, **kwargs):
        print(*args, file=output, **kwargs)
    emit(f"Candle consensus: {matrix['consensus_bias']} {matrix['consensus_score']:+.1f} | "
         f"coverage {matrix['coverage_pct']:.0f}% | alignment {matrix['alignment_pct']:.0f}%")
    emit("ALL-TIMEFRAME CLOSED-CANDLE MATRIX")
    for tf,row in (matrix.get("frames") or {}).items():
        patterns=", ".join(row.get("matched_patterns") or []) or "none"
        emit(
            f"- {tf:<3} {row.get('bias','?'):<8} {float(row.get('score',0)):+6.1f} "
            f"| trend {row.get('trend')} | body {row.get('body_pct')}% "
            f"| upper/lower wick {row.get('upper_wick_pct')}%/{row.get('lower_wick_pct')}% "
            f"| patterns: {patterns}"
        )
    return output.getvalue()


def main():
    radar = show_saved('Radar snapshot', 'data/latest_radar.json', render_radar)
    matrix = show_saved('Candle matrix snapshot', 'data/latest_candle_matrix.json', render_matrix)
    return int(bool(radar or matrix))


if __name__ == '__main__':
    raise SystemExit(main())
