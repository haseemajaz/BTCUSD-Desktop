"""Human-readable, eligibility-checked saved Bitcoin intelligence."""
import io
from console_packets import show_saved, validate_intelligence


def render_intelligence(d):
    validate_intelligence(d)
    output = io.StringIO()
    def emit(*args, **kwargs):
        print(*args, file=output, **kwargs)
    emit("="*70)
    emit("BTCUSD SUPER AGENT - LATEST BITCOIN INTELLIGENCE")
    emit("="*70)
    emit(f"Time       : {d.get('generated_utc')}")
    emit(f"Bias       : {d.get('bias')}  | Confidence: {d.get('confidence')}%  | Score: {d.get('composite_score'):+}")
    emit(f"Psychology : {d.get('psychology')}  | Risk: {d.get('risk_state')}")
    emit(f"Regime     : {d.get('market_regime')}  | Decision: {d.get('decision_state')}")
    emit(f"Agreement  : {d.get('agreement_score')}%  | Advisory risk: {d.get('advisory_risk_multiplier')}x")
    emit(f"Data       : {d.get('public_sources')}  | Quality: {d.get('data_quality')}%")
    options=d.get("options_score")
    options_text="n/a" if options is None else f"{options:+}"
    emit(f"Components : Technical {d.get('technical_score'):+} | Patterns {d.get('pattern_score'):+} | Derivatives {d.get('derivatives_score'):+} | Microstructure {d.get('microstructure_score'):+} | Options {options_text}")
    emit(f"Funding    : {d.get('funding_rate_8h')}  | OI 24h: {d.get('oi_change_pct_24h')}%  | Basis: {d.get('perp_basis_bps')} bps")
    emit(f"Book       : {d.get('book_imbalance')}  | Taker B/S: {d.get('taker_buy_sell_ratio')}  | Dispersion: {d.get('cross_venue_dispersion_bps')} bps")
    emit(f"Options    : {d.get('options_regime')}  | {d.get('options_metrics') or {}}")
    emit("\nPOSTURE")
    emit("- "+str(d.get("recommended_posture")))
    for title,key in [("REASONS","reasons"),("WARNINGS","warnings"),("INVALIDATION","invalidation")]:
        emit("\n"+title)
        rows=d.get(key) or []
        if not rows: emit("- None")
        for x in rows: emit("- "+str(x))
    emit("\nSCENARIO PLAN")
    for row in d.get("scenarios") or []:
        emit(f"- {row.get('name')} / {row.get('direction')}: {row.get('conditions')}")
        emit(f"  Invalidation: {row.get('invalidation')}")
    emit("\nLAYER QUALITY")
    for name,value in (d.get("layer_quality") or {}).items():
        emit(f"- {name}: {value}%")
    missing=d.get("missing_inputs") or []
    emit("Missing optional inputs: "+(", ".join(missing) if missing else "None"))
    emit("\nTIMEFRAMES")
    for tf,row in (d.get("mt5_timeframes") or {}).items():
        emit(f"- {tf}: score {row.get('score'):+} | 5-bar {row.get('return_5_pct')}% | 20-bar {row.get('return_20_pct')}% | ATR {row.get('atr_pct')}% | volume z {row.get('volume_z')}")
    return output.getvalue()


def main():
    return show_saved('Intelligence snapshot', 'data/latest_intelligence.json', render_intelligence)


if __name__ == '__main__':
    raise SystemExit(main())
