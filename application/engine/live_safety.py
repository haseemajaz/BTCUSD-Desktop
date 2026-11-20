"""Dependency-free live quote and in-process publication readiness gates."""
from datetime import datetime, timezone
import time
import math
from runtime_utils import aware_utc, finite_number


def validate_live_quote(tick, *, as_of=None, max_age=30):
    now = aware_utc(datetime.now(timezone.utc) if as_of is None else as_of, 'Quote evaluation time')
    if not finite_number(max_age) or max_age <= 0:
        raise ValueError('Quote age limit must be finite and positive')
    result={'accepted':False,'age_seconds':None,'reason':'Broker quote unavailable or malformed'}
    if not isinstance(tick,dict) or not tick:
        return result
    bid,ask=tick.get('bid'),tick.get('ask')
    if not all(finite_number(x) and x>0 for x in (bid,ask)) or ask<bid:
        return {**result,'reason':'Broker bid/ask geometry is invalid'}
    if 'mid' in tick and (not finite_number(tick['mid']) or not bid<=tick['mid']<=ask):
        return {**result,'reason':'Broker mid price is invalid'}
    if 'spread' in tick and (not finite_number(tick['spread']) or tick['spread']<0):
        return {**result,'reason':'Broker spread is invalid'}
    if 'spread' in tick:
        width = ask - bid
        # Allow subtraction residue at the quote precision, not a tolerance
        # proportional to nominal BTC price. A zero-width quote requires zero.
        tolerance = 2 * max(math.ulp(float(bid)), math.ulp(float(ask)))
        if ((width == 0 and tick['spread'] != 0)
            or not math.isclose(tick['spread'], width, rel_tol=1e-12, abs_tol=tolerance)):
            return {**result,'reason':'Broker spread disagrees with bid/ask'}
    try:
        observed=aware_utc(tick.get('time'),'Broker quote time')
    except ValueError as exc:
        return {**result,'reason':str(exc)}
    age=(now-observed).total_seconds()
    return {**result,'accepted':-2<=age<=max_age,'age_seconds':age,
            'reason':'Fresh broker quote' if -2<=age<=max_age else 'Broker quote is stale or future-dated'}


def publication_readiness(snapshot, *, max_age=24, clock=None):
    if not finite_number(max_age) or max_age<=0:
        raise ValueError('Publication age limit must be finite and positive')
    observed=snapshot.get('last_success_monotonic')
    now=time.monotonic() if clock is None else clock
    age=None
    if finite_number(observed) and observed>0 and finite_number(now):
        age=now-observed
    try:
        quote_time=aware_utc(datetime.fromisoformat(snapshot.get('quote_time_utc')),'Published quote time')
        quote_age=(datetime.now(timezone.utc)-quote_time).total_seconds()
    except (TypeError,ValueError):
        quote_age=None
    ready=(snapshot.get('connected') is True and snapshot.get('publication_state')=='READY'
           and age is not None and 0<=age<=max_age and quote_age is not None and -2<=quote_age<=30)
    return {'ready':ready,'age_seconds':age,'quote_age_seconds':quote_age,
            'phase':snapshot.get('publication_state','STARTING'),
            'reason':'Recent completed analysis cycle and broker quote' if ready else
                     'Current analysis or sampled quote is unavailable, incomplete, disconnected, or stale'}


def evidence_freshness(payload, *, as_of=None, max_age=30, historical=False):
    """Combine timestamp eligibility with optional explicit packet availability."""
    if not finite_number(max_age) or max_age<=0 or not isinstance(historical,bool):
        raise ValueError('Evidence age/role controls are invalid')
    if not isinstance(payload,dict):
        return {'ready':False,'age_seconds':None,'role':'historical_research' if historical else 'live_analysis',
                'reason':'Evidence packet must be an object'}
    now=aware_utc(datetime.now(timezone.utc) if as_of is None else as_of,'Evidence evaluation time')
    try:
        generated=aware_utc(datetime.fromisoformat(payload.get('generated_utc')),'Evidence generated time')
    except (TypeError,ValueError):
        return {'ready':False,'age_seconds':None,'role':'historical_research' if historical else 'live_analysis',
                'reason':'Missing or invalid timezone-aware generated_utc'}
    age=(now-generated).total_seconds()
    available = 'ready' not in payload or payload['ready'] is True
    ready=available and age>=-2 and (historical or age<=max_age)
    if not available:
        reason = ('Packet explicitly unavailable; timestamp freshness does not authorize current analysis'
                  if payload['ready'] is False else 'Packet ready flag must be literal true when provided')
    else:
        reason = ('Timestamped historical research, not a live quote' if historical and ready else
                  'Recent generated packet' if ready else 'Packet timestamp is stale or future-dated')
    return {'ready':ready,'age_seconds':age,'role':'historical_research' if historical else 'live_analysis',
            'reason':reason}
