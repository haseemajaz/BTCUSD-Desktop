"""Shared per-cycle scan core — One Engine, Round 76 Step 3.

The server scanner loop and the standalone scanner loop grew as two
copies of one pipeline. This module owns the part that is genuinely the
same in both: the per-timeframe detector pass (scan_all + playbooks,
plus caller-supplied extra detectors) and the entry-candidate partition
that follows it. Everything around it — publication, persistence, GUI,
voting, routing — stays with the owning loop, as do the two loops'
different error policies:

  * strict=True (server): a detector failure aborts the cycle with a
    ValueError naming the timeframe, exactly as the inline code did.
  * strict=False (standalone scanner): the exception propagates to the
    loop's own failure handling, exactly as before.

The standalone scanner imports this module LOCALLY inside its loop: its
class is exec'd in isolation by test harnesses with a restricted
namespace, so it may only rely on builtins and self at module scope of
the class body (the same constraint that keeps its prints as print()).
"""
from __future__ import annotations

from patterns import scan_all
from playbook_strategies import detect_playbooks
from signal_lifecycle import partition_entry_candidates

__all__ = ["scan_timeframes", "partition_entry_candidates"]


def scan_timeframes(frames, *, detectors=None, extra_detectors=(), min_bars=0,
                    strict=False, error_text=None):
    """Run the detector pass over {timeframe: DataFrame|None}.

    Frames that are None or shorter than min_bars map to an empty list.
    extra_detectors are callables (df, tf) -> list appended per timeframe
    (the standalone scanner's bitcoin-native and Asian-session studies).
    `detectors` lets each loop pass its OWN module-level (scan_all,
    detect_playbooks) bindings — tests patch those names in the owning
    module's namespace, and that patchability is part of the contract.
    """
    if detectors is None:
        detectors = (scan_all, detect_playbooks)
    base_scan, playbook_scan = detectors
    results = {}
    for tf, df in frames.items():
        if df is None or (min_bars and len(df) < min_bars):
            results[tf] = []
            continue
        try:
            found = base_scan(df, tf) + playbook_scan(df, tf)
            for extra in extra_detectors:
                found = found + extra(df, tf)
        except Exception as exc:
            if strict:
                detail = error_text(exc) if error_text else str(exc)
                raise ValueError(
                    f"Pattern detection failed on {tf}: {detail}") from exc
            raise
        results[tf] = found
    return results
