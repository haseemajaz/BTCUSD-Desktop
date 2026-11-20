"""Recorded desktop display eligibility; never publication/order authorization."""
from runtime_utils import aware_utc, finite_number
from signal_lifecycle import TIMEFRAME_SECONDS, qualify_live_pattern

_MISSING = object()

def filter_display_signals(results, *, bid, ask, as_of):
    """Recheck known lifecycle claims; retain unclaimed legacy rows as unverified.

    Returned rows are the original recorded objects, not rebased executable copies.
    The caller must supply its detached frame and an already freshness-gated quote.
    """
    as_of = aware_utc(as_of, 'Desktop lifecycle evaluation time')
    if (not all(finite_number(value) and value > 0 for value in (bid,ask)) or ask < bid):
        raise ValueError('Desktop lifecycle quote is invalid')
    if not isinstance(results, dict):
        raise ValueError('Desktop signals must be a timeframe map')
    kept = {};summary = {'checked':0,'legacy_unverified':0,'withheld':0,'rejections':[]}
    for timeframe, rows in results.items():
        if (not isinstance(timeframe,str) or timeframe not in TIMEFRAME_SECONDS
                or not isinstance(rows,(list,tuple))):
            raise ValueError('Desktop signals require supported timeframe sequences')
        kept[timeframe] = []
        for pattern in rows:
            reason = None;status = 'INVALID'
            if getattr(pattern,'timeframe',None) != timeframe:
                reason = 'Pattern timeframe disagrees with its batch label'
            else:
                claim = getattr(pattern,'_lifecycle',_MISSING)
                if claim is _MISSING:
                    kept[timeframe].append(pattern);summary['legacy_unverified'] += 1
                    continue
                if (not isinstance(claim,dict) or claim.get('accepted') is not True
                        or claim.get('status') != 'ACTIONABLE'):
                    reason = 'Recorded lifecycle claim is denied or malformed'
                elif not finite_number(getattr(pattern,'_setup_entry',None)) or pattern._setup_entry <= 0:
                    reason = 'Original setup entry is missing or invalid'
                else:
                    qualified, decision = qualify_live_pattern(pattern,bid=bid,ask=ask,as_of=as_of)
                    if qualified is not None and decision.get('accepted') is True:
                        kept[timeframe].append(pattern);summary['checked'] += 1
                        continue
                    status = decision.get('status','INVALID')
                    reason = decision.get('reason','Lifecycle eligibility unavailable')
            summary['withheld'] += 1
            name = getattr(pattern,'name','')
            summary['rejections'].append({'pattern':name if isinstance(name,str) else '',
                'timeframe':timeframe,'status':status,'reason':reason})
    return kept,summary
