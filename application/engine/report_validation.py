"""Presentation-boundary checks; no performance calculations or coercion."""
import math
import re
from datetime import datetime, timezone

MAX_SAFE_COUNT = 2**53 - 1


def _number(value, path):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid report metric {path}: finite number required")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f"Invalid report metric {path}: finite number required")


def _count(value, path):
    _number(value, path)
    if value < 0 or value > MAX_SAFE_COUNT or int(value) != value:
        raise ValueError(f"Invalid report metric {path}: non-negative safe integer required")


def _fields(row, prefix, counts, metrics):
    for name in counts:
        if name in row:
            _count(row[name], prefix + name)
    for name in metrics:
        if name in row:
            _number(row[name], prefix + name)
    if 'win_rate' in row:
        _number(row['win_rate'], prefix + 'win_rate')
        if not 0 <= row['win_rate'] <= 100:
            raise ValueError(f"Invalid report metric {prefix}win_rate: expected 0..100")


def validate_report_metrics(report):
    """Validate known present metrics, preserving partial legacy API records.

    Does not authenticate a report, recompute financial consistency, require a
    full report schema, or mutate the caller's object. The UI separately requires
    its complete summary before displaying any performance cards.
    """
    if not isinstance(report, dict):
        raise ValueError('Backtest results must be a JSON object')
    _fields(report, '', ('total_trades', 'total_records', 'wins', 'losses', 'expired', 'breakeven'),
            ('total_r', 'expectancy', 'expectancy_r', 'avg_win_r', 'avg_loss_r', 'max_drawdown_r'))
    if 'max_drawdown_r' in report and report['max_drawdown_r'] < 0:
        raise ValueError('Invalid report metric max_drawdown_r: expected non-negative value')
    if 'profit_factor' in report and report['profit_factor'] is not None:
        _number(report['profit_factor'], 'profit_factor')
        if report['profit_factor'] < 0:
            raise ValueError('Invalid report metric profit_factor: expected non-negative value or null')
    if 'generated' in report and (not isinstance(report['generated'], str) or not report['generated'].strip()):
        raise ValueError('Invalid report generated label')
    for group in ('by_strategy', 'by_type'):
        if group not in report:
            continue
        if not isinstance(report[group], dict):
            raise ValueError(f'Invalid report {group}: object required')
        for name, row in report[group].items():
            if not isinstance(row, dict):
                raise ValueError(f'Invalid report {group} row: object required')
            _fields(row, group + '.' + str(name) + '.', ('total', 'wins', 'losses'), ('total_r', 'avg_r'))
    if 'equity_curve' in report:
        if not isinstance(report['equity_curve'], list):
            raise ValueError('Invalid report equity_curve: array required')
        for row in report['equity_curve']:
            if not isinstance(row, dict) or 'cum_r' not in row:
                raise ValueError('Invalid report equity_curve point')
            _number(row['cum_r'], 'equity_curve.cum_r')
    if report.get('monte_carlo') is not None:
        _simulation(report['monte_carlo'])
    for group in ('regime', 'regime_recommendations'):
        if group in report:
            _regimes(report[group], group)
    _history_coverage(report.get('engine'))
    event_report_consistency(report)
    return report


def event_report_consistency(report):
    """Check declared event-model arithmetic without assuming legacy semantics.

    Summary values are rounded by the producer (win rate to .001 and R to
    .000001); check only complete known-model fields. Curve coverage must be
    explicitly recorded before comparing its final point. These checks establish
    internal consistency, not provenance, strategy validity, or broker fills.
    """
    status = {'summary': 'not_checked', 'curve': 'not_checked'}
    engine = report.get('engine')
    if not isinstance(engine, dict) or engine.get('name') != 'chronological_event_backtester':
        return status
    if report.get('win_rate_denominator') != 'all completed outcomes including breakeven':
        return status
    names = ('total_trades','wins','losses','breakeven','expired','win_rate','total_r','expectancy')
    if not all(name in report for name in names):
        return status
    for name in ('total_trades','wins','losses','breakeven','expired'):
        _count(report[name], name)
    for name in ('win_rate','total_r','expectancy'):
        _number(report[name], name)
    n, wins, losses, flat = (report[k] for k in ('total_trades','wins','losses','breakeven'))
    if report['expired'] != 0 or wins + losses + flat != n:
        raise ValueError('Event report outcome counts are inconsistent')
    expected_win_rate = wins / n * 100 if n else 0.0
    expected_return = report['total_r'] / n if n else 0.0
    if not math.isclose(report['win_rate'], expected_win_rate, rel_tol=1e-12, abs_tol=0.000501):
        raise ValueError('Event report win rate is inconsistent with outcome counts')
    if not math.isclose(report['expectancy'], expected_return, rel_tol=1e-12, abs_tol=0.0000011):
        raise ValueError('Event report expectancy is inconsistent with total R')
    if not n and report['total_r'] != 0:
        raise ValueError('Empty event report has a nonzero total R')
    status['summary'] = 'checked'
    if all(k in report for k in ('equity_curve','equity_curve_total_points','equity_curve_truncated')):
        curve, total, truncated = report['equity_curve'], report['equity_curve_total_points'], report['equity_curve_truncated']
        _count(total, 'equity_curve_total_points')
        if not isinstance(curve, list) or type(truncated) is not bool or total != n or len(curve) > total or truncated != (len(curve) < total):
            raise ValueError('Event report curve coverage is inconsistent')
        if n and not curve:
            raise ValueError('Event report curve has no final point')
        if curve:
            if not isinstance(curve[-1], dict) or 'cum_r' not in curve[-1]:
                raise ValueError('Invalid final event report curve point')
            _number(curve[-1]['cum_r'], 'equity_curve final cum_r')
            if not math.isclose(curve[-1]['cum_r'], report['total_r'], rel_tol=1e-12, abs_tol=0.0000011):
                raise ValueError('Event report final curve value is inconsistent with total R')
        status['curve'] = 'checked'
    return status

def _simulation(mc):
    if not isinstance(mc, dict):
        raise ValueError('Invalid simulation: object required')
    for name in ('n_simulations', 'n_trades', 'historical_trades', 'block_size'):
        if name in mc:
            _count(mc[name], 'monte_carlo.' + name)
            if name != 'historical_trades' and mc[name] < 1:
                raise ValueError('Invalid simulation count: ' + name)
    values = []
    for name in ('p5', 'p25', 'p50', 'p75', 'p95'):
        if name in mc:
            _number(mc[name], 'monte_carlo.' + name)
            if mc[name] < 0:
                raise ValueError('Invalid simulation percentile: negative balance')
            values.append(mc[name])
    if values != sorted(values):
        raise ValueError('Invalid simulation percentile order')
    for name in ('prob_profit', 'prob_terminal_half_loss', 'prob_ruin',
                 'max_drawdown_pct_p50', 'max_drawdown_pct_p95'):
        if name in mc:
            _number(mc[name], 'monte_carlo.' + name)
            if not 0 <= mc[name] <= 100:
                raise ValueError('Invalid simulation percentage: ' + name)
    for name in ('method', 'model_limits'):
        if name in mc and (not isinstance(mc[name], str) or not mc[name].strip()):
            raise ValueError('Invalid simulation text: ' + name)
    if 'sample_curves' in mc:
        curves = mc['sample_curves']
        if not isinstance(curves, list):
            raise ValueError('Invalid simulation paths: array required')
        length = None
        for curve in curves:
            if not isinstance(curve, list) or not curve or (length is not None and len(curve) != length):
                raise ValueError('Invalid simulation paths: complete rectangular arrays required')
            length = len(curve)
            for value in curve:
                _number(value, 'monte_carlo.sample_curves')
                if value < 0:
                    raise ValueError('Invalid simulation path: negative balance')


def _regimes(group, name):
    if not isinstance(group, dict):
        raise ValueError('Invalid ' + name + ': object required')
    for row in group.values():
        if isinstance(row, str):
            if not row.strip():
                raise ValueError('Invalid recorded regime label')
            continue  # Legacy recorded label, not a numeric measurement.
        if not isinstance(row, dict):
            raise ValueError('Invalid regime row')
        for field in ('regime', 'description'):
            if field in row and (not isinstance(row[field], str) or
                                 (field == 'regime' and not row[field].strip())):
                raise ValueError('Invalid recorded regime text: ' + field)
        for field in ('adx', 'confidence_adj'):
            if field in row:
                _number(row[field], name + '.' + field)
                if field == 'adx' and not 0 <= row[field] <= 100:
                    raise ValueError('Invalid recorded ADX: expected 0..100')
        for field in ('best', 'avoid', 'best_strategies', 'avoid_strategies'):
            if field in row and (not isinstance(row[field], list) or
                                not all(isinstance(item, str) for item in row[field])):
                raise ValueError('Invalid regime strategy list: ' + field)


_COVERAGE_TIMEFRAMES = frozenset(('M1','M5','M15','M30','H1','H4','D1','W1'))


def _coverage_instant(value):
    if not isinstance(value, str) or not re.fullmatch(
        r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})', value
    ):
        raise ValueError('Invalid history coverage timestamp')
    try:
        return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError('Invalid history coverage timestamp') from exc


def _history_coverage(engine):
    """Check known present metadata; do not invent absent legacy coverage."""
    if engine is None:
        return
    if not isinstance(engine, dict):
        raise ValueError('Invalid report engine metadata')
    if 'history_coverage' not in engine:
        return
    coverage=engine['history_coverage']
    if not isinstance(coverage, dict):
        raise ValueError('Invalid history coverage')
    if 'complete' in coverage and type(coverage['complete']) is not bool:
        raise ValueError('Invalid history coverage complete flag')
    for name in ('warmup_bars','requested_bars_per_timeframe'):
        if name in coverage:
            _count(coverage[name],'history_coverage.'+name)
            if coverage[name]<1:raise ValueError('Invalid history coverage count: '+name)
    requested=coverage.get('requested_timeframes')
    if 'requested_timeframes' in coverage and (not isinstance(requested,list) or not requested or
            any(not isinstance(tf,str) or tf not in _COVERAGE_TIMEFRAMES for tf in requested) or len(set(requested))!=len(requested)):
        raise ValueError('Invalid requested history timeframes')
    for name in ('loaded_timeframes','skipped_timeframes'):
        if name in coverage and (not isinstance(coverage[name],dict) or any(tf not in _COVERAGE_TIMEFRAMES for tf in coverage[name])):
            raise ValueError('Invalid history coverage map: '+name)
    loaded=coverage.get('loaded_timeframes',{})
    skipped=coverage.get('skipped_timeframes',{})
    for row in loaded.values():
        if not isinstance(row,dict):raise ValueError('Invalid loaded history row')
        if 'bars' in row:
            _count(row['bars'],'history_coverage.bars')
            if row['bars']<1 or ('warmup_bars' in coverage and row['bars']<=coverage['warmup_bars']):
                raise ValueError('Invalid loaded history bar count')
        for name in ('first_bar_utc','last_bar_utc'):
            if name in row:_coverage_instant(row[name])
        if 'first_bar_utc' in row and 'last_bar_utc' in row and _coverage_instant(row['first_bar_utc'])>_coverage_instant(row['last_bar_utc']):
            raise ValueError('Reversed loaded history bounds')
    if any(not isinstance(reason,str) or not reason.strip() for reason in skipped.values()):
        raise ValueError('Invalid skipped history reason')
    if set(loaded)&set(skipped):raise ValueError('Overlapping history coverage')
    if requested is not None:
        if (set(loaded)|set(skipped))-set(requested):raise ValueError('Unrequested history timeframe')
        if 'loaded_timeframes' in coverage and coverage.get('complete') is True and set(loaded)!=set(requested):
            raise ValueError('Incomplete loaded history marked complete')
        if 'loaded_timeframes' in coverage and 'skipped_timeframes' in coverage and (set(loaded)|set(skipped))!=set(requested):
            raise ValueError('Missing requested history disposition')
    if coverage.get('complete') is True and skipped:raise ValueError('Skipped history marked complete')
    if all(name in coverage for name in ('complete','requested_timeframes','loaded_timeframes','skipped_timeframes')) and coverage['complete'] is not (not skipped):
        raise ValueError('Contradictory history completeness')
