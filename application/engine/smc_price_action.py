"""Closed-candle Smart Money Concepts and price-action research map.

The module describes confirmed structure and developing zones.  It never
authorizes execution and intentionally avoids unconfirmed swing points.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from runtime_utils import atomic_json_write
import math

import pandas as pd

from candle_logic import candle_features


TF_WEIGHT = {"M1":1,"M5":2,"M15":3,"M30":4,"H1":5,"H4":7,"D1":9,"W1":11}


@dataclass(frozen=True)
class SMCPriceActionPacket:
    generated_utc: str
    timeframes: dict
    mtf_structure: dict
    summary: dict
    note: str

    def to_dict(self):
        return asdict(self)


def _atr(df):
    close=df["Close"].astype(float)
    high=df["High"].astype(float)
    low=df["Low"].astype(float)
    tr=pd.concat([high-low,(high-close.shift()).abs(),
                  (low-close.shift()).abs()],axis=1).max(axis=1)
    value=float(tr.rolling(14).mean().iloc[-1])
    return value if math.isfinite(value) and value>0 else float(close.iloc[-1])*0.001


def _confirmed_swings(df,order=3,limit=24):
    recent=df.tail(240)
    highs=recent["High"].astype(float);lows=recent["Low"].astype(float)
    rows=[]
    for i in range(order,len(recent)-order):
        left_high=highs.iloc[i-order:i]
        right_high=highs.iloc[i+1:i+order+1]
        left_low=lows.iloc[i-order:i]
        right_low=lows.iloc[i+1:i+order+1]
        # Require a strict local extreme on both sides.  The prior >=/<= test
        # labelled every bar in a flat plateau as both a swing high and low.
        if highs.iloc[i]>left_high.max() and highs.iloc[i]>right_high.max():
            rows.append({
                "kind":"HIGH","price":round(float(highs.iloc[i]),2),
                "time":str(recent.index[i]),
                "confirmed_time":str(recent.index[i+order]),"position":i,
            })
        if lows.iloc[i]<left_low.min() and lows.iloc[i]<right_low.min():
            rows.append({
                "kind":"LOW","price":round(float(lows.iloc[i]),2),
                "time":str(recent.index[i]),
                "confirmed_time":str(recent.index[i+order]),"position":i,
            })
    rows.sort(key=lambda row:row["position"])
    # Collapse consecutive same-kind pivots to the more extreme one.
    collapsed=[]
    for row in rows:
        if collapsed and collapsed[-1]["kind"]==row["kind"]:
            more_extreme=(row["price"]>=collapsed[-1]["price"]
                          if row["kind"]=="HIGH"
                          else row["price"]<=collapsed[-1]["price"])
            if more_extreme:collapsed[-1]=row
        else:collapsed.append(row)
    return collapsed[-limit:]


def _structure_state(swings):
    highs=[row for row in swings if row["kind"]=="HIGH"]
    lows=[row for row in swings if row["kind"]=="LOW"]
    if len(highs)<2 or len(lows)<2:
        return {"trend":"INSUFFICIENT","high_sequence":"UNKNOWN",
                "low_sequence":"UNKNOWN","last_swing_high":highs[-1] if highs else None,
                "last_swing_low":lows[-1] if lows else None}
    high_delta=highs[-1]["price"]-highs[-2]["price"]
    low_delta=lows[-1]["price"]-lows[-2]["price"]
    high_sequence="HH" if high_delta>0 else "LH" if high_delta<0 else "EH"
    low_sequence="HL" if low_delta>0 else "LL" if low_delta<0 else "EL"
    trend=("BULLISH" if high_sequence=="HH" and low_sequence=="HL" else
           "BEARISH" if high_sequence=="LH" and low_sequence=="LL" else
           "TRANSITION")
    return {
        "trend":trend,"high_sequence":high_sequence,"low_sequence":low_sequence,
        "last_swing_high":highs[-1],"previous_swing_high":highs[-2],
        "last_swing_low":lows[-1],"previous_swing_low":lows[-2],
    }


def _structure_events(df,swings):
    recent=df.tail(240)
    closes=recent["Close"].astype(float)
    events=[]
    prior_bias="NEUTRAL"
    for swing in swings:
        try:
            confirmed_pos=recent.index.get_loc(pd.Timestamp(swing["confirmed_time"]))
        except (KeyError,TypeError):
            continue
        future=closes.iloc[confirmed_pos+1:]
        if swing["kind"]=="HIGH":
            crossed=future[future>float(swing["price"])]
            direction="BULLISH"
        else:
            crossed=future[future<float(swing["price"])]
            direction="BEARISH"
        if crossed.empty:continue
        break_time=crossed.index[0]
        event_type="CHOCH" if prior_bias not in ("NEUTRAL",direction) else "BOS"
        events.append({
            "type":event_type,"direction":direction,
            "broken_level":swing["price"],"swing_time":swing["time"],
            "break_time":str(break_time),
            "close_price":round(float(closes.loc[break_time]),2),
            "age_bars":len(recent)-1-recent.index.get_loc(break_time),
        })
        prior_bias=direction
    # One event per break candle/direction/level, newest first.
    unique={}
    for row in events:
        unique[(row["direction"],row["broken_level"],row["break_time"])]=row
    return sorted(unique.values(),key=lambda row:row["break_time"],reverse=True)[:12]


def _order_blocks(df,events,atr):
    recent=df.tail(240)
    rows=[]
    for event in events:
        try:break_pos=recent.index.get_loc(pd.Timestamp(event["break_time"]))
        except (KeyError,TypeError):continue
        direction=event["direction"]
        start=max(0,break_pos-10)
        candidates=[]
        for i in range(start,break_pos):
            row=recent.iloc[i]
            opposite=(float(row["Close"])<float(row["Open"])
                      if direction=="BULLISH"
                      else float(row["Close"])>float(row["Open"]))
            if opposite:candidates.append(i)
        if not candidates:continue
        pos=candidates[-1];candle=recent.iloc[pos]
        body_low=min(float(candle["Open"]),float(candle["Close"]))
        body_high=max(float(candle["Open"]),float(candle["Close"]))
        wick_low=float(candle["Low"]);wick_high=float(candle["High"])
        future=recent.iloc[break_pos+1:]
        touched=future[(future["High"].astype(float)>=body_low)&
                       (future["Low"].astype(float)<=body_high)]
        if direction=="BULLISH":
            invalidated=bool(len(future) and (future["Close"].astype(float)<wick_low).any())
        else:
            invalidated=bool(len(future) and (future["Close"].astype(float)>wick_high).any())
        breaker=False;breaker_direction=None
        if invalidated:
            breaker=True
            breaker_direction="BEARISH" if direction=="BULLISH" else "BULLISH"
        age=len(recent)-1-pos
        impulse=abs(float(recent["Close"].iloc[break_pos])-float(candle["Close"]))/max(atr,1e-9)
        quality=max(0,min(100,48+min(30,impulse*10)+
                          (12 if event["type"]=="CHOCH" else 6)-
                          min(25,age*0.35)-min(15,len(touched)*3)))
        rows.append({
            "type":"BREAKER_BLOCK" if breaker else "ORDER_BLOCK",
            "direction":breaker_direction or direction,
            "origin_direction":direction,
            "formed_time":str(recent.index[pos]),
            "event_type":event["type"],"event_time":event["break_time"],
            "body_low":round(body_low,2),"body_high":round(body_high,2),
            "wick_low":round(wick_low,2),"wick_high":round(wick_high,2),
            "midpoint":round((body_low+body_high)/2,2),
            "touch_count":len(touched),"mitigated":bool(len(touched)),
            "invalidated":invalidated,"age_bars":age,
            "quality_score":round(quality,1),
        })
    rows.sort(key=lambda row:(row["invalidated"] and row["type"]!="BREAKER_BLOCK",
                              -row["quality_score"],row["age_bars"]))
    return rows[:16]


def _price_action(df,atr):
    row=df.iloc[-1];prev=df.iloc[-2]
    f=candle_features(row);p=candle_features(prev)
    recent_ranges=(df["High"].astype(float)-df["Low"].astype(float)).tail(20)
    current_range=float(recent_ranges.iloc[-1])
    median_range=float(recent_ranges.median())
    close_location=(f["close"]-f["low"])/max(f["range"],1e-9)
    inside=f["high"]<p["high"] and f["low"]>p["low"]
    outside=f["high"]>p["high"] and f["low"]<p["low"]
    bull_engulf=p["bearish"] and f["bullish"] and f["open"]<=p["close"] and f["close"]>=p["open"]
    bear_engulf=p["bullish"] and f["bearish"] and f["open"]>=p["close"] and f["close"]<=p["open"]
    nr7=current_range<=float(recent_ranges.tail(7).min())
    compression_count=0
    for i in range(len(df)-1,max(0,len(df)-7),-1):
        current=df.iloc[i];prior=df.iloc[i-1]
        if float(current["High"])<float(prior["High"]) and float(current["Low"])>float(prior["Low"]):
            compression_count+=1
        else:break
    rejection=("LOWER_WICK_REJECTION" if f["lower_pct"]>=0.55 else
               "UPPER_WICK_REJECTION" if f["upper_pct"]>=0.55 else "NONE")
    regime=("EXPANSION" if current_range>=median_range*1.45 and f["body_pct"]>=0.60 else
            "COMPRESSION" if nr7 or inside or compression_count else "NORMAL")
    direction=("BULLISH" if (bull_engulf or rejection=="LOWER_WICK_REJECTION") else
               "BEARISH" if (bear_engulf or rejection=="UPPER_WICK_REJECTION") else
               "NEUTRAL")
    return {
        "regime":regime,"direction":direction,
        "body_pct":round(f["body_pct"]*100,1),
        "body_atr":round(f["body"]/max(atr,1e-9),2),
        "range_atr":round(f["range"]/max(atr,1e-9),2),
        "close_location_pct":round(close_location*100,1),
        "inside_bar":inside,"outside_bar":outside,"nr7":nr7,
        "inside_bar_run":compression_count,
        "bullish_engulfing":bull_engulf,"bearish_engulfing":bear_engulf,
        "rejection":rejection,
        "trigger_high":round(f["high"],2),"trigger_low":round(f["low"],2),
    }


def _inducement_levels(swings,structure,current):
    if not swings:return []
    external_high=(structure.get("last_swing_high") or {}).get("price")
    external_low=(structure.get("last_swing_low") or {}).get("price")
    rows=[]
    for swing in swings[-8:]:
        if swing["kind"]=="LOW" and external_high and swing["price"]<current<external_high:
            rows.append({"direction":"BULLISH","price":swing["price"],
                         "kind":"INTERNAL_SELL_SIDE","time":swing["time"]})
        elif swing["kind"]=="HIGH" and external_low and external_low<current<swing["price"]:
            rows.append({"direction":"BEARISH","price":swing["price"],
                         "kind":"INTERNAL_BUY_SIDE","time":swing["time"]})
    rows.sort(key=lambda row:abs(current-row["price"]))
    return rows[:6]


def analyze_timeframe(df,timeframe):
    if df is None or len(df)<60:return None
    current=float(df["Close"].iloc[-1]);atr=_atr(df)
    swings=_confirmed_swings(df)
    structure=_structure_state(swings)
    events=_structure_events(df,swings)
    blocks=_order_blocks(df,events,atr)
    price_action=_price_action(df,atr)
    for block in blocks:
        distance=(0 if block["body_low"]<=current<=block["body_high"]
                  else min(abs(current-block["body_low"]),
                           abs(current-block["body_high"])))
        block["distance_from_price"]=round(distance,2)
        block["distance_atr"]=round(distance/max(atr,1e-9),2)
        block["in_zone"]=block["body_low"]<=current<=block["body_high"]
    nearest=min((b for b in blocks if not b["invalidated"] or b["type"]=="BREAKER_BLOCK"),
                key=lambda b:b["distance_from_price"],default=None)
    latest_event=events[0] if events else None
    confluence=40
    if structure["trend"] in ("BULLISH","BEARISH"):confluence+=12
    if latest_event and latest_event["age_bars"]<=20:confluence+=15
    if nearest and nearest["distance_atr"]<=1:confluence+=15
    if price_action["direction"]==structure["trend"]:confluence+=12
    if price_action["regime"]=="EXPANSION":confluence+=6
    return {
        "timeframe":timeframe,"current_price":round(current,2),"atr":round(atr,2),
        "confirmed_swings":swings,"structure":structure,
        "structure_events":events,"latest_structure_event":latest_event,
        "order_blocks":blocks,"nearest_actionable_block":nearest,
        "inducement_levels":_inducement_levels(swings,structure,current),
        "price_action":price_action,
        "confluence_score":round(min(100,confluence),1),
    }


def _mtf_structure(timeframes):
    votes={"BULLISH":0,"BEARISH":0,"TRANSITION":0,"INSUFFICIENT":0}
    rows=[]
    for tf,row in timeframes.items():
        trend=row["structure"]["trend"];weight=TF_WEIGHT.get(tf,1)
        votes[trend]=votes.get(trend,0)+weight
        rows.append({"timeframe":tf,"trend":trend,"weight":weight,
                     "event":(row["latest_structure_event"] or {}).get("type"),
                     "event_direction":(row["latest_structure_event"] or {}).get("direction"),
                     "price_action":row["price_action"]["direction"]})
    bullish=votes["BULLISH"];bearish=votes["BEARISH"]
    bias=("BULLISH" if bullish>bearish*1.25 else
          "BEARISH" if bearish>bullish*1.25 else "MIXED")
    total=max(1,bullish+bearish+votes["TRANSITION"])
    return {"bias":bias,"bullish_weight":bullish,"bearish_weight":bearish,
            "alignment_pct":round(max(bullish,bearish)/total*100,1),
            "timeframes":rows}


def build_smc_price_action(df_map):
    timeframes={}
    for timeframe,df in (df_map or {}).items():
        row=analyze_timeframe(df,timeframe)
        if row:timeframes[timeframe]=row
    mtf=_mtf_structure(timeframes)
    summary={
        "timeframes_analyzed":len(timeframes),
        "bullish_structures":sum(r["structure"]["trend"]=="BULLISH" for r in timeframes.values()),
        "bearish_structures":sum(r["structure"]["trend"]=="BEARISH" for r in timeframes.values()),
        "recent_bos":sum(bool(r["latest_structure_event"]) and
                         r["latest_structure_event"]["type"]=="BOS" and
                         r["latest_structure_event"]["age_bars"]<=20
                         for r in timeframes.values()),
        "recent_choch":sum(bool(r["latest_structure_event"]) and
                           r["latest_structure_event"]["type"]=="CHOCH" and
                           r["latest_structure_event"]["age_bars"]<=20
                           for r in timeframes.values()),
        "active_order_blocks":sum(sum(not b["invalidated"] for b in r["order_blocks"])
                                  for r in timeframes.values()),
        "breaker_blocks":sum(sum(b["type"]=="BREAKER_BLOCK" for b in r["order_blocks"])
                             for r in timeframes.values()),
        "compression_timeframes":sum(r["price_action"]["regime"]=="COMPRESSION"
                                     for r in timeframes.values()),
    }
    return SMCPriceActionPacket(
        datetime.now(timezone.utc).isoformat(),timeframes,mtf,summary,
        "SMC and price-action labels are confirmed closed-candle research context, not trade approvals.",
    )


def save_smc_price_action(packet,path="data/latest_smc_price_action.json"):
    atomic_json_write(path,packet.to_dict())