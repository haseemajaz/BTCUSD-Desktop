"""Create a portable, AI-readable BTCUSD analysis text package."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from runtime_utils import (
    atomic_json_write, atomic_text_write, resolve_project_path, strict_json_read, strict_json_loads,
    finite_number, aware_utc,
)
from data_manager import (
    TIMEFRAME_MINUTES, assert_usable, inspect_quality, normalize_ohlc,
)
import json
import math
import os
import uuid

from candle_logic import candle_features
from _version import __version__ as _PLATFORM_VERSION  # single source: _version.py


AI_PROMPT = """AI ANALYSIS PROMPT
You are reviewing BTCUSD research data produced from CLOSED candles only.
Use only the values in this file. Do not invent missing prices, indicators,
news, volume, order flow, probabilities, or market events.

Tasks:
1. Summarize the M1, M5, M15, M30, H1, H4, D1, and W1 structure.
2. Identify agreement and conflict between minute, hourly, daily, and weekly candles.
3. Evaluate support/resistance, Fibonacci retracements, extensions and time
   windows, OTE and golden-pocket zones, multi-leg Fib clusters, FVG
   touches/reaction/decay/entry models, nested and stacked FVGs, liquidity
   pools and sweeps, displacement, liquidity voids, inverse FVGs, balanced
   ranges, multi-timeframe clusters, market structure, delivery state,
   volatility, and candles.
4. Evaluate confirmed SMC structure: HH/HL/LH/LL sequences, BOS and CHOCH,
   order blocks, breaker blocks, inducement levels, compression, expansion,
   engulfing, rejection, and close location. Do not treat an unconfirmed swing
   or a block touch as an entry.
5. Evaluate EMA 8/13/21/34/50/100/200, SMA 20/50/200, HMA 21/55, VWMA20,
   session VWAP, slopes, crosses, ribbon compression and pullbacks together
   with RSI 7/14/21, Stochastic RSI, MACD, ADX/DMI, Bollinger/Keltner squeeze,
   ATR regime, centreline events, divergences, and failure swings. Do not use
   one indicator or an overbought/oversold label as a standalone signal.
6. Review the radar candidates, but reject any candidate whose trigger is not
   confirmed or whose higher-timeframe structure conflicts.
7. If a research setup is justified, provide direction, timeframe, conditional
   trigger, invalidation, target 1, target 2, estimated holding horizon, and the
   evidence that would cancel the idea.
8. Clearly distinguish CURRENT SIGNAL, UPCOMING WATCHLIST, and NO-TRADE.
9. Prefer NO-TRADE when evidence is incomplete, stale, contradictory, or the
   reward-to-risk geometry is poor.
10. Use historical FVG research only when its minimum-sample gate is satisfied;
   never treat an insufficient sample as evidence of an edge.
11. State that the result is educational research, not financial advice and not
   a guarantee of profit.

Return a concise decision summary first, followed by detailed reasoning and a
timeframe-by-timeframe table.
"""


def _shape(row):
    feature=candle_features(row)
    labels=[]
    if feature["body_pct"]<=0.10: labels.append("DOJI")
    if feature["body_pct"]>=0.80: labels.append("MARUBOZU_STYLE")
    if feature["lower_pct"]>=0.55: labels.append("LOWER_WICK_REJECTION")
    if feature["upper_pct"]>=0.55: labels.append("UPPER_WICK_REJECTION")
    if not labels: labels.append("STANDARD_BODY")
    return {
        "direction":"BULLISH" if feature["bullish"] else "BEARISH" if feature["bearish"] else "NEUTRAL",
        "body_pct":round(feature["body_pct"]*100,2),
        "upper_wick_pct":round(feature["upper_pct"]*100,2),
        "lower_wick_pct":round(feature["lower_pct"]*100,2),
        "shape":"+".join(labels),
    }


def _candles(df, limit=100):
    if (
        not isinstance(limit, int) or isinstance(limit, bool) or limit < 1
    ):
        raise ValueError("candle export limit must be a positive integer")
    rows=[]
    for timestamp,row in df.tail(limit).iterrows():
        item={
            "time":str(timestamp),"open":float(row["Open"]),
            "high":float(row["High"]),"low":float(row["Low"]),
            "close":float(row["Close"]),
            "volume":float(row.get("Volume",0)),
        }
        item.update(_shape(row))
        rows.append(item)
    return rows


def _signal_rows(filtered):
    rows=[]
    for timeframe,patterns in (filtered or {}).items():
        if timeframe not in TIMEFRAME_MINUTES:
            raise ValueError(f"Unsupported signal timeframe: {timeframe}")
        for pattern in patterns:
            try:
                confidence=float(pattern.confidence)
                entry=float(pattern.entry)
                stop=float(pattern.stop_loss)
                target=float(pattern.take_profit)
                rr=float(pattern.rr)
                levels=[float(x) for x in getattr(pattern,"key_levels",[])]
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError("Signal export contains malformed numeric data") from exc
            signal=str(getattr(pattern,"signal","")).upper()
            timestamp=getattr(pattern,"timestamp",None)
            coherent=(
                stop < entry < target if signal=="BUY"
                else target < entry < stop if signal=="SELL" else False
            )
            if (
                not all(math.isfinite(x) and x > 0
                        for x in (entry,stop,target))
                or not math.isfinite(confidence) or not 0 <= confidence <= 100
                or not math.isfinite(rr) or rr <= 0
                or not all(math.isfinite(x) and x > 0 for x in levels)
                or not coherent
                or not isinstance(timestamp,datetime)
                or timestamp.tzinfo is None
            ):
                raise ValueError("Signal export contains invalid geometry, score, or time")
            rows.append({
                "timeframe":timeframe,"name":pattern.name,"signal":signal,
                "confidence":round(confidence,1),
                "entry":round(entry,2),
                "stop_loss":round(stop,2),
                "take_profit":round(target,2),
                "rr":rr,"notes":str(pattern.notes),
                "key_levels":[round(x,2) for x in levels],
                "closed_candle_time":timestamp.astimezone(timezone.utc).isoformat(),
            })
    return rows


def build_export_snapshot(*,symbol,df_map,filtered,intelligence,radar,
                          candle_matrix,fib_fvg,public_snapshot=None,
                          fib_fvg_tracker=None,fib_fvg_research=None,
                          smc_price_action=None,ma_rsi=None):
    if not isinstance(symbol,str) or not symbol.strip():
        raise ValueError("symbol must be a non-empty string")
    if not isinstance(df_map,dict) or not df_map:
        raise ValueError("df_map must contain at least one timeframe")
    frames={}
    for tf,df in df_map.items():
        if df is None:
            continue
        if tf not in TIMEFRAME_MINUTES:
            raise ValueError(f"Unsupported export timeframe: {tf}")
        normalized=normalize_ohlc(df)
        assert_usable(inspect_quality(normalized,tf))
        frames[tf]=_candles(normalized,100)
    if not frames:
        raise ValueError("No usable candle frames were provided")
    daily=frames.get("D1") or []
    return {
        "schema_version":"3.2.0-btc","platform_version":_PLATFORM_VERSION,
        "generated_utc":datetime.now(timezone.utc).isoformat(),
        "symbol":symbol,"closed_candles_only":True,
        "timeframes":list(frames),"last_closed_daily_candle":daily[-1] if daily else None,
        "candles":frames,"signals":_signal_rows(filtered),
        "intelligence":intelligence.to_dict() if hasattr(intelligence,"to_dict") else intelligence,
        "radar":radar.to_dict() if hasattr(radar,"to_dict") else radar,
        "candle_matrix":candle_matrix.to_dict() if hasattr(candle_matrix,"to_dict") else candle_matrix,
        "fib_fvg":fib_fvg.to_dict() if hasattr(fib_fvg,"to_dict") else fib_fvg,
        "fib_fvg_tracker":fib_fvg_tracker or {},
        "fib_fvg_research":fib_fvg_research or {},
        "smc_price_action":(
            smc_price_action.to_dict()
            if hasattr(smc_price_action,"to_dict") else (smc_price_action or {})
        ),
        "ma_rsi":ma_rsi.to_dict() if hasattr(ma_rsi,"to_dict") else (ma_rsi or {}),
        "public_data":public_snapshot or {},
    }


def save_export_snapshot(snapshot,path="data/latest_ai_export_source.json"):
    atomic_json_write(path,snapshot)


def validate_export_snapshot(snapshot):
    """Validate the renderer's nested contract before any destination is created.

    Empty/availability-only diagnostic snapshots remain supported. This is not
    authentication, current-signal eligibility, or a full analysis-packet schema.
    """
    if not isinstance(snapshot, dict):
        raise ValueError("AI export snapshot must be an object")
    try:
        json.dumps(snapshot, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("AI export snapshot must contain finite JSON data") from exc
    candles = snapshot.get("candles")
    if candles is None:
        candles = {}
    if not isinstance(candles, dict):
        raise ValueError("AI export candles must be an object keyed by timeframe")

    def validate_row(row, label):
        required = {"time", "open", "high", "low", "close", "volume",
                    "direction", "body_pct", "upper_wick_pct", "lower_wick_pct", "shape"}
        if not isinstance(row, dict) or not required.issubset(row):
            raise ValueError(f"AI export {label} has missing or malformed candle fields")
        try:
            aware_utc(datetime.fromisoformat(row["time"]), "Export candle time")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"AI export {label} requires a timezone-aware candle time") from exc
        if not all(finite_number(row[k]) and row[k] > 0
                   for k in ("open", "high", "low", "close")):
            raise ValueError(f"AI export {label} has invalid candle prices")
        if not (row["low"] <= min(row["open"], row["close"])
                <= max(row["open"], row["close"]) <= row["high"]):
            raise ValueError(f"AI export {label} has invalid OHLC geometry")
        if not finite_number(row["volume"]) or row["volume"] < 0:
            raise ValueError(f"AI export {label} has invalid volume")
        if not all(finite_number(row[k]) and 0 <= row[k] <= 100
                   for k in ("body_pct", "upper_wick_pct", "lower_wick_pct")):
            raise ValueError(f"AI export {label} has invalid candle percentages")
        if (not isinstance(row["direction"], str)
                or row["direction"] not in {"BULLISH", "BEARISH", "NEUTRAL"}
                or not isinstance(row["shape"], str) or not row["shape"].strip()):
            raise ValueError(f"AI export {label} has invalid candle labels")

    for tf, rows in candles.items():
        if tf not in TIMEFRAME_MINUTES or not isinstance(rows, list):
            raise ValueError("AI export candle frames must be supported timeframes with row arrays")
        for i, row in enumerate(rows):
            validate_row(row, f"{tf} row {i}")
    daily = snapshot.get("last_closed_daily_candle")
    if daily is not None:
        validate_row(daily, "last closed daily candle")


def render_text(snapshot):
    validate_export_snapshot(snapshot)
    lines=[
        "BTCUSD SUPER AGENT — COMPLETE AI ANALYSIS EXPORT",
        "="*88,
        f"Generated UTC: {snapshot.get('generated_utc')}",
        f"Symbol: {snapshot.get('symbol')} | Closed candles only: {snapshot.get('closed_candles_only')}",
        "Research/shadow mode only. This file does not authorize automatic or live orders.",
        "",AI_PROMPT,"","="*88,"EXECUTIVE ANALYSIS PACKETS","="*88,
    ]
    if 'ready' in snapshot and snapshot['ready'] is not True:
        lines[2:2] = ["PUBLICATION STATUS: UNAVAILABLE",
                      "Diagnostic snapshot only; do not infer a current signal from this file.", ""]
    for name in ("history_quality","history_signal_gate","intelligence","candle_matrix","radar","fib_fvg",
                 "fib_fvg_tracker","fib_fvg_research","smc_price_action",
                 "ma_rsi","signals","public_data"):
        lines.extend([
            "",name.upper(),"-"*88,
            json.dumps(snapshot.get(name),indent=2,ensure_ascii=False,allow_nan=False),
        ])
    lines.extend(["","LAST CLOSED D1 CANDLE","-"*88,
                  json.dumps(snapshot.get("last_closed_daily_candle"),indent=2,
                             allow_nan=False)])
    order=("M1","M5","M15","M30","H1","H4","D1","W1")
    for timeframe in order:
        rows=(snapshot.get("candles") or {}).get(timeframe)
        if not rows: continue
        lines.extend(["",f"{timeframe} — {len(rows)} MOST RECENT CLOSED CANDLES",
                      "-"*88,
                      "time | open | high | low | close | volume | direction | body% | upper_wick% | lower_wick% | shape"])
        for row in rows:
            lines.append(
                f"{row['time']} | {row['open']} | {row['high']} | {row['low']} | "
                f"{row['close']} | {row['volume']} | {row['direction']} | "
                f"{row['body_pct']} | {row['upper_wick_pct']} | "
                f"{row['lower_wick_pct']} | {row['shape']}"
            )
    lines.extend(["","END OF EXPORT","Do not treat AI output as a guaranteed trade or financial advice."])
    return "\n".join(lines)+"\n"


def desktop_directory():
    home=Path.home()
    candidates=[]
    user_profile=os.environ.get("USERPROFILE")
    one_drive=os.environ.get("OneDrive")
    if user_profile: candidates.append(Path(user_profile)/"Desktop")
    if one_drive: candidates.append(Path(one_drive)/"Desktop")
    candidates.append(home/"Desktop")
    for candidate in candidates:
        if candidate.exists() and candidate.is_dir():
            return candidate
    candidates[0].mkdir(parents=True,exist_ok=True)
    return candidates[0]


def export_latest_to_desktop(source_path="data/latest_ai_export_source.json",
                             output_directory=None, *, snapshot=None):
    if snapshot is None:
        source=resolve_project_path(source_path)
        if not source.exists():
            raise FileNotFoundError("No export snapshot yet. Start the scanner and wait for a complete cycle.")
        snapshot=strict_json_read(source)
    # Own a strict copy before creating directories or publishing anything.
    try:
        snapshot=strict_json_loads(json.dumps(snapshot, allow_nan=False))
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("AI export snapshot must contain finite JSON data") from exc
    text=render_text(snapshot)
    destination=Path(output_directory) if output_directory else desktop_directory()
    destination.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path=destination/f"BTCUSD_AI_Complete_Analysis_{stamp}_{uuid.uuid4().hex}.txt"
    atomic_text_write(path,text)
    return path
