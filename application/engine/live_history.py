"""Live-only contiguous history selection; research validation stays strict.

Never fabricate bars or join indicator history across a detected gap. An old
integral gap may be left behind only by taking its newest contiguous suffix and
warming indicators from that suffix alone. Malformed/off-grid rows fail closed.
"""
from dataclasses import asdict
from datetime import datetime, timezone
from runtime_utils import aware_utc
import numpy as np
import pandas as pd
from data_manager import TIMEFRAME_MINUTES, normalize_ohlc, inspect_quality, assert_usable

LIVE_MIN_BARS = 200


def prepare_live_history(df, timeframe, *, min_bars=LIVE_MIN_BARS, as_of=None):
    if timeframe not in TIMEFRAME_MINUTES:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    if not isinstance(min_bars, int) or isinstance(min_bars, bool) or min_bars < LIVE_MIN_BARS:
        raise ValueError("Live history warm-up must be an integer of at least 200 bars")
    if as_of is not None:
        as_of = aware_utc(as_of, "Live history evaluation time")
    report = {"timeframe": timeframe, "accepted": False, "status": "UNAVAILABLE",
              "min_bars": min_bars, "source_rows": 0, "usable_rows": 0,
              "dropped_rows": 0, "missing_intervals": 0, "gap_count": 0,
              "gap_locations": [], "reason": "Broker returned no usable closed candles"}
    if df is None:
        return None, report
    try:
        normalized = normalize_ohlc(df)
        quality = inspect_quality(normalized, timeframe)
        report.update(source_rows=quality.rows, missing_intervals=quality.missing_intervals,
                      source_quality=asdict(quality))
        # Permit missing intervals only during inspection. All other source
        # defects are rejected, including defects before an old gap.
        assert_usable(quality, allow_missing=quality.missing_intervals)
        if "Volume" in normalized.columns:
            volume = pd.to_numeric(normalized["Volume"], errors="coerce").to_numpy(dtype=float)
            if not np.isfinite(volume).all() or (volume < 0).any():
                raise ValueError("Volume must be finite and nonnegative")
        step = pd.Timedelta(TIMEFRAME_MINUTES[timeframe], unit='min')
        positions = [i for i in range(1, len(normalized))
                     if normalized.index[i] - normalized.index[i-1] != step]
        gaps = [{"before": str(normalized.index[i-1]), "after": str(normalized.index[i]),
                 "missing_intervals": int((normalized.index[i]-normalized.index[i-1]) / step)-1}
                for i in positions]
        cut = positions[-1] if positions else 0
        suffix = normalized.iloc[cut:].copy()
        report.update(gap_count=len(gaps), gap_locations=gaps[-20:],
                      dropped_rows=cut, usable_rows=len(suffix),
                      segment_start=str(suffix.index[0]), segment_end=str(suffix.index[-1]))
        # Enforce the ordinary strict gate on the actual selected analysis data.
        assert_usable(inspect_quality(suffix, timeframe))
        if len(suffix) < min_bars:
            report.update(status="WARMING_UP", reason=(
                f"Newest contiguous closed history has {len(suffix)}/{min_bars} bars; "
                "signals blocked until enough valid history is available"))
            return None, report
        if as_of is not None:
            close_time = suffix.index[-1] + step
            close_age = (pd.Timestamp(as_of)-close_time).total_seconds()
            report.update(evaluated_utc=as_of.isoformat(), latest_close_time=str(close_time),
                          latest_close_age_seconds=close_age, freshness_limit_seconds=step.total_seconds()+2)
            if close_age < 0:
                report.update(status="NOT_CLOSED", reason="Newest candle nominal close is after evaluation time")
                return None, report
            if close_age > step.total_seconds()+2:
                report.update(status="STALE", reason="Newest closed history is more than one timeframe interval old")
                return None, report
        report.update(accepted=True, status="CONTIGUOUS_SUFFIX" if cut else "READY",
                      reason=(f"Using {len(suffix)} contiguous closed bars; excluded {cut} pre-gap rows"
                              if cut else f"{len(suffix)} contiguous closed bars validated"))
        return suffix, report
    except (TypeError, ValueError, OverflowError) as exc:
        report.update(status="INVALID", reason=str(exc))
        return None, report


def capture_feed_identity(feed):
    """Native feeds expose generation/revision; legacy adapters get symbol checks only."""
    reader = getattr(feed, "snapshot_identity", None)
    if reader is None:
        return ("symbol_only", getattr(feed, "symbol", None))
    if not callable(reader):
        raise ValueError("Broker feed identity reader is invalid")
    value = reader()
    if (not isinstance(value, tuple) or len(value) != 3
        or any(not isinstance(n, int) or isinstance(n, bool) or n < 0 for n in value[:2])
        or not isinstance(value[2], str) or not value[2].strip()):
        raise ValueError("Broker feed identity metadata is invalid")
    return ("native", *value)


def require_feed_identity(feed, expected):
    if capture_feed_identity(feed) != expected:
        raise ValueError("Broker feed identity changed during analysis; retry with fresh quote and histories")


def collect_live_histories(feed, timeframes, *, bars=500, min_bars=LIVE_MIN_BARS, as_of=None):
    """Isolate invalid histories per timeframe, not as terminal reconnect errors."""
    if as_of is not None:
        as_of = aware_utc(as_of, "Live history collection time")
    if (not isinstance(bars, int) or isinstance(bars, bool) or not 1<=bars<=100_000
        or not isinstance(min_bars,int) or isinstance(min_bars,bool) or min_bars<LIVE_MIN_BARS):
        raise ValueError("Live history bar limits are invalid")
    if (not isinstance(timeframes,(list,tuple)) or not timeframes
        or any(not isinstance(tf,str) or tf not in TIMEFRAME_MINUTES for tf in timeframes)
        or len(set(timeframes))!=len(timeframes)):
        raise ValueError("Live timeframes must be a nonempty unique supported list")
    frames, reports, sources = {}, {}, {}
    identity = capture_feed_identity(feed)
    def changed_batch():
        return {}, {tf: {"timeframe": tf, "accepted": False, "status": "FEED_CHANGED",
            "source_rows": 0, "usable_rows": 0, "min_bars": min_bars,
            "reason": "Broker feed identity changed during history collection; entire batch discarded"}
            for tf in timeframes}
    for timeframe in timeframes:
        try:
            source = feed.get_ohlcv(timeframe, bars=bars)
        except (ValueError, TypeError, OverflowError) as exc:
            reports[timeframe] = {"timeframe": timeframe, "accepted": False,
                "status": "INVALID", "reason": f"Broker candle decoding failed: {exc}",
                "source_rows": 0, "usable_rows": 0, "min_bars": min_bars}
        else:
            sources[timeframe] = source
        if capture_feed_identity(feed) != identity:
            return changed_batch()
    as_of = datetime.now(timezone.utc) if as_of is None else as_of
    for timeframe in timeframes:
        if timeframe in reports:
            continue
        frame, report = prepare_live_history(sources[timeframe], timeframe, min_bars=min_bars, as_of=as_of)
        reports[timeframe] = report
        if frame is not None:
            frames[timeframe] = frame
    if capture_feed_identity(feed) != identity:
        return changed_batch()
    return frames, reports


def history_signal_gate(reports):
    blocked = [tf for tf, report in reports.items() if not report.get("accepted")]
    return {"blocked": bool(blocked) or not bool(reports), "blocked_timeframes": blocked,
            "reason": ("Incomplete configured history; signals blocked: " + ", ".join(blocked)
                       if blocked else "All configured histories passed contiguous warm-up"
                       if reports else "No history quality reports; signals blocked")}


def frame_fingerprint(df):
    """Hash all validated candle rows, so middle-row revisions refresh caches."""
    import hashlib
    return hashlib.sha256(pd.util.hash_pandas_object(df,index=True).to_numpy().tobytes()).hexdigest()
