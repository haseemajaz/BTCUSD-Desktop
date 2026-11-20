"""Strict saved-console evidence boundaries, not live publication authorization."""
from runtime_utils import strict_json_read, resolve_project_path, finite_number
from live_safety import evidence_freshness


def read_saved_packet(path, *, as_of=None):
    packet = strict_json_read(resolve_project_path(path))
    gate = evidence_freshness(packet, as_of=as_of)
    if not gate["ready"]:
        raise ValueError(gate["reason"])
    note = ("SAVED SNAPSHOT — not verified live scanner/broker readiness. "
            f"Generated UTC: {packet['generated_utc']} | age {gate['age_seconds']:.1f}s")
    return packet, note


def show_saved(label, path, renderer, *, as_of=None):
    """Build the complete body before printing; no partial positive evidence."""
    try:
        packet, note = read_saved_packet(path, as_of=as_of)
        body = renderer(packet)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        print(f"{label} unavailable: {exc}")
        return 1
    print(note)
    print(body, end="")
    return 0


def _object(value, label):
    if not isinstance(value, dict):
        raise ValueError(label + " must be an object")
    return value


def _number(row, name, *, nullable=False, low=None, high=None):
    value = row.get(name)
    if nullable and value is None:
        return
    if not finite_number(value) or (low is not None and value < low) or (high is not None and value > high):
        raise ValueError("Invalid saved metric: " + name)


def _text(row, names, *, required=False):
    for name in names:
        if required or name in row:
            if not isinstance(row.get(name), str) or (required and not row[name].strip()):
                raise ValueError("Invalid saved text: " + name)


def _text_list(row, name):
    value = row.get(name, [])
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError("Invalid saved text list: " + name)


def validate_intelligence(packet):
    _object(packet, "Intelligence packet")
    for name in ('composite_score','technical_score','pattern_score','derivatives_score','microstructure_score'):
        _number(packet, name)
    for name in ('confidence','agreement_score','data_quality'):
        _number(packet, name, low=0, high=100)
    _number(packet, 'advisory_risk_multiplier', low=0)
    for name in ('options_score','funding_rate_8h','oi_change_pct_24h','perp_basis_bps',
                 'book_imbalance','taker_buy_sell_ratio','cross_venue_dispersion_bps'):
        _number(packet, name, nullable=True)
    _text(packet, ('bias','psychology','risk_state','market_regime','decision_state',
                   'recommended_posture','public_sources','options_regime'))
    if packet.get('options_metrics') is not None:
        _object(packet['options_metrics'], 'Options metrics')
    for name in ('reasons','warnings','invalidation','missing_inputs'):
        _text_list(packet, name)
    scenarios = packet.get('scenarios', [])
    if not isinstance(scenarios, list):
        raise ValueError('Saved scenarios must be an array')
    for row in scenarios:
        _object(row, 'Saved scenario')
        _text(row, ('name','direction','conditions','invalidation'))
    quality = _object(packet.get('layer_quality', {}), 'Layer quality')
    for name in quality:
        _number(quality, name, low=0, high=100)
    frames = _object(packet.get('mt5_timeframes', {}), 'Intelligence timeframes')
    for row in frames.values():
        _object(row, 'Intelligence timeframe')
        _number(row, 'score')
        for name in ('return_5_pct','return_20_pct','atr_pct','volume_z'):
            _number(row, name, nullable=True)


def validate_radar(packet):
    _object(packet, 'Radar packet')
    rows = packet.get('candidates')
    if not isinstance(rows, list):
        raise ValueError('Saved radar candidates must be an array')
    for row in rows:
        _object(row, 'Radar candidate')
        _text(row, ('setup','timeframe','direction','stage'), required=True)
        _text(row, ('estimated_window','candle_bias'))
        _number(row, 'readiness', low=0, high=100)
        for name in ('trigger','invalidation','target1','target2'):
            _number(row, name)
            if row[name] <= 0:
                raise ValueError('Invalid saved radar price: ' + name)
        for name in ('blockers','reasons'):
            _text_list(row, name)


def validate_matrix(packet):
    _object(packet, 'Candle matrix')
    _number(packet, 'consensus_score', low=-100, high=100)
    for name in ('coverage_pct','alignment_pct'):
        _number(packet, name, low=0, high=100)
    _text(packet, ('consensus_bias',), required=True)
    frames = _object(packet.get('frames'), 'Candle matrix frames')
    for row in frames.values():
        _object(row, 'Candle matrix frame')
        _number(row, 'score', low=-100, high=100)
        _text(row, ('bias','trend'))
        for name in ('body_pct','upper_wick_pct','lower_wick_pct'):
            _number(row, name, nullable=True, low=0, high=100)
        _text_list(row, 'matched_patterns')
