"""Persistent lifecycle tracking for Fibonacci/FVG zones.

Only state transitions are emitted as events, preventing duplicate alerts.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from runtime_utils import resolve_project_path, atomic_json_write, strict_json_read, aware_utc, finite_number
import hashlib
import json
import math
from signal_lifecycle import TIMEFRAME_SECONDS


def _atomic_json(path, payload):
    atomic_json_write(path, payload)


def _load(path, default):
    try:
        data = strict_json_read(path)
    except FileNotFoundError:
        return default
    if not isinstance(data.get("zones", {}),dict) or not isinstance(data.get("event_history", []),list):
        raise ValueError("FVG persisted state has invalid zones/history containers")
    for row in data.get("zones",{}).values():
        if not isinstance(row,dict):
            raise ValueError("FVG persisted zone must be an object")
        if (row.get("timeframe") not in TIMEFRAME_SECONDS
            or row.get("direction") not in {"BULLISH", "BEARISH"}
            or row.get("state") not in {"OPEN", "PARTIAL", "FILLED", "INVERTED", "EXPIRED"}
            or not finite_number(row.get("low")) or not finite_number(row.get("high"))
            or not 0 < row["low"] < row["high"]):
            raise ValueError("FVG persisted zone metadata or geometry is invalid")
        times = []
        for key in ("formed_time", "first_seen_utc", "last_seen_utc"):
            try:
                times.append(aware_utc(datetime.fromisoformat(row[key]), "Stored zone time"))
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("FVG persisted zone timestamp is invalid") from exc
        if not times[0] <= times[1] <= times[2]:
            raise ValueError("FVG persisted zone chronology is invalid")
        count = row.get("missing_cycles",0)
        if not isinstance(count,int) or isinstance(count,bool) or count<0:
            raise ValueError("FVG missing-cycle count is invalid")
    if any(not isinstance(row,dict) for row in data.get("event_history",[])):
        raise ValueError("FVG event history rows must be objects")
    return data


def _zone_id(timeframe, row):
    if not finite_number(row.get("low")) or not finite_number(row.get("high")):
        raise ValueError("FVG zone geometry is invalid")
    low, high = float(row["low"]), float(row["high"])
    if (
        not math.isfinite(low) or not math.isfinite(high)
        or low <= 0 or high <= 0 or low >= high
    ):
        raise ValueError("FVG zone geometry is invalid")
    raw=(
        f"{timeframe}|{row.get('type')}|{row.get('formed_time')}|" +
        (f"{low:.2f}|{high:.2f}" if round(low,2)==low and round(high,2)==high
         else f"{low!r}|{high!r}")
    )
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _state(row):
    if row.get("inverted"):
        return "INVERTED"
    return str(row.get("status") or "OPEN").upper()


def update_zone_tracker(packet, state_path="data/fib_fvg_zone_state.json",
                        events_path="data/latest_fib_fvg_events.json",
                        expire_after_cycles=6, now=None):
    if (
        not isinstance(expire_after_cycles, int)
        or isinstance(expire_after_cycles, bool)
        or expire_after_cycles < 1
    ):
        raise ValueError("Zone expiry cycles must be a positive integer")
    now = aware_utc(datetime.now(timezone.utc) if now is None else now, "Zone tracker time")
    payload=packet.to_dict() if hasattr(packet,"to_dict") else (packet or {})
    previous=_load(state_path,{"zones":{},"event_history":[]})
    generated = None
    if "generated_utc" in previous:
        try:
            generated = aware_utc(datetime.fromisoformat(previous["generated_utc"]), "Stored tracker time")
        except (TypeError, ValueError) as exc:
            raise ValueError("FVG persisted generation time is invalid") from exc
        if generated > now:
            raise ValueError("FVG cycle time precedes persisted generation time")
    zones=dict(previous.get("zones") or {})
    if generated is not None and any(aware_utc(datetime.fromisoformat(row["last_seen_utc"]), "Last zone time") > generated for row in zones.values()):
        raise ValueError("FVG observation time exceeds persisted generation time")
    if any(aware_utc(datetime.fromisoformat(row["last_seen_utc"]), "Last zone time") > now for row in zones.values()):
        raise ValueError("FVG cycle time precedes a persisted observation")
    history=list(previous.get("event_history") or [])
    current_ids=set();events=[];assessed_frames=set();observations={}
    timestamp=now.astimezone(timezone.utc).isoformat()

    for timeframe,timeframe_row in (payload.get("timeframes") or {}).items():
        if (timeframe not in TIMEFRAME_SECONDS or not isinstance(timeframe_row, dict)
            or timeframe_row.get("ready") is False
            or not isinstance(timeframe_row.get("fair_value_gaps"), list)):
            continue
        assessed_frames.add(timeframe)
        for row in timeframe_row["fair_value_gaps"]:
            try:
                if not isinstance(row, dict) or row.get("type") not in {"BULLISH", "BEARISH"}:
                    raise ValueError("Invalid FVG metadata")
                formed = aware_utc(datetime.fromisoformat(row.get("formed_time")), "Zone formation time")
                if formed > now or ("inverted" in row and not isinstance(row["inverted"], bool)):
                    raise ValueError("Invalid FVG formation time or inversion flag")
                if _state(row) not in {"OPEN", "PARTIAL", "FILLED", "INVERTED"}:
                    raise ValueError("Invalid FVG state")
                zone_id=_zone_id(timeframe,row)
            except (TypeError, ValueError):
                assessed_frames.discard(timeframe)
                continue
            if zone_id in observations:
                if observations[zone_id] != row:
                    raise ValueError("Conflicting duplicate FVG observations in one cycle")
                continue
            observations[zone_id] = row
            current_ids.add(zone_id)
            new_state=_state(row);old=zones.get(zone_id)
            record={
                "id":zone_id,"timeframe":timeframe,"direction":row.get("type"),
                "low":row.get("low"),"high":row.get("high"),
                "formed_time":row.get("formed_time"),"state":new_state,
                "quality_score":row.get("quality_score"),
                "freshness":row.get("freshness"),"touch_count":row.get("touch_count"),
                "fill_pct":row.get("fill_pct"),
                "inversion_direction":row.get("inversion_direction"),
                "first_seen_utc":old.get("first_seen_utc") if old else timestamp,
                "last_seen_utc":timestamp,"missing_cycles":0,
            }
            if old is None:
                event_type="NEW_ZONE"
            elif old.get("state")!=new_state:
                event_type=f"{old.get('state','UNKNOWN')}_TO_{new_state}"
            else:
                event_type=None
            if event_type:
                event={"event":event_type,"time_utc":timestamp,**record}
                events.append(event);history.append(event)
            zones[zone_id]=record

    for zone_id,record in list(zones.items()):
        if (zone_id in current_ids or record.get("state")=="EXPIRED"
            or record.get("timeframe") not in assessed_frames):
            continue
        record["missing_cycles"]=int(record.get("missing_cycles") or 0)+1
        if record["missing_cycles"]>=expire_after_cycles:
            old_state=record.get("state")
            record["state"]="EXPIRED";record["last_seen_utc"]=timestamp
            event={"event":f"{old_state}_TO_EXPIRED","time_utc":timestamp,**record}
            events.append(event);history.append(event)
        zones[zone_id]=record

    state={
        "generated_utc":timestamp,
        "active_count":sum(row.get("state")!="EXPIRED" for row in zones.values()),
        "zones":zones,"event_history":history[-500:],
    }
    latest={"generated_utc":timestamp,"event_count":len(events),"events":events}
    _atomic_json(state_path,state);_atomic_json(events_path,latest)
    return {"state":state,"latest_events":latest}