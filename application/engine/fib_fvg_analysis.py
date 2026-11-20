"""Point-in-time Fibonacci, fair-value-gap, and level maps for BTCUSD."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from runtime_utils import atomic_json_write
import math

import numpy as np
import pandas as pd


FIB_RATIOS = (0.0, 0.236, 0.382, 0.5, 0.618, 0.65, 0.705, 0.786, 1.0)
FIB_EXTENSIONS = (1.272, 1.618, 2.0)
TF_WEIGHT = {"M1":1,"M5":2,"M15":3,"M30":4,"H1":5,"H4":7,"D1":9,"W1":11}


@dataclass(frozen=True)
class FibFVGPacket:
    generated_utc: str
    timeframes: dict
    confluence_zones: list[dict]
    mtf_confluence_zones: list[dict]
    balanced_price_ranges: list[dict]
    summary: dict
    note: str

    def to_dict(self):
        return asdict(self)


def _atr(df):
    close=df["Close"].astype(float)
    high=df["High"].astype(float)
    low=df["Low"].astype(float)
    tr=pd.concat([high-low,(high-close.shift()).abs(),(low-close.shift()).abs()],axis=1).max(axis=1)
    value=float(tr.rolling(14).mean().iloc[-1])
    return value if math.isfinite(value) and value>0 else float(close.iloc[-1])*0.001


def _cluster_levels(values, tolerance, current):
    clusters=[]
    for value in sorted(float(v) for v in values):
        if not clusters or abs(value-clusters[-1]["mean"])>tolerance:
            clusters.append({"values":[value],"mean":value})
        else:
            clusters[-1]["values"].append(value)
            clusters[-1]["mean"]=sum(clusters[-1]["values"])/len(clusters[-1]["values"])
    rows=[{"price":round(c["mean"],2),"touches":len(c["values"]),
           "side":"SUPPORT" if c["mean"]<current else "RESISTANCE"}
          for c in clusters]
    rows.sort(key=lambda row:(-row["touches"],abs(row["price"]-current)))
    return rows[:12]


def _level_map(df, current, atr):
    recent=df.tail(100)
    high=recent["High"].astype(float); low=recent["Low"].astype(float)
    high_values=high.to_numpy();low_values=low.to_numpy()
    pivots=[]
    for index in range(2,len(recent)-2):
        if (high_values[index]>high_values[index-2:index].max() and
                high_values[index]>high_values[index+1:index+3].max()):
            pivots.append(float(high_values[index]))
        if (low_values[index]<low_values[index-2:index].min() and
                low_values[index]<low_values[index+1:index+3].min()):
            pivots.append(float(low_values[index]))
    levels=_cluster_levels(pivots,max(atr*0.22,current*0.00035),current)
    anchors=[
        {"name":"100_BAR_HIGH","price":round(float(high.max()),2)},
        {"name":"100_BAR_LOW","price":round(float(low.min()),2)},
        {"name":"PREVIOUS_CANDLE_HIGH","price":round(float(high.iloc[-2]),2)},
        {"name":"PREVIOUS_CANDLE_LOW","price":round(float(low.iloc[-2]),2)},
    ]
    return {"clustered":levels,"anchors":anchors}


def _active_swing(df, atr):
    """Select the latest meaningful alternating pivot leg without future data."""
    recent=df.tail(200)
    highs=recent["High"].astype(float); lows=recent["Low"].astype(float)
    high_values=highs.to_numpy();low_values=lows.to_numpy()
    pivots=[]
    order=3
    for index in range(order,len(recent)-order):
        if (high_values[index]>high_values[index-order:index].max() and
                high_values[index]>high_values[index+1:index+order+1].max()):
            pivots.append({"kind":"HIGH","pos":index,"price":float(high_values[index]),
                           "time":str(recent.index[index])})
        if (low_values[index]<low_values[index-order:index].min() and
                low_values[index]<low_values[index+1:index+order+1].min()):
            pivots.append({"kind":"LOW","pos":index,"price":float(low_values[index]),
                           "time":str(recent.index[index])})
    pivots.sort(key=lambda row:row["pos"])
    minimum=max(atr*3,float(recent["Close"].iloc[-1])*0.004)
    for end_index in range(len(pivots)-1,0,-1):
        end=pivots[end_index]
        for start in reversed(pivots[:end_index]):
            if start["kind"]==end["kind"]: continue
            if abs(end["price"]-start["price"])<minimum: continue
            direction="UP" if start["kind"]=="LOW" else "DOWN"
            return start,end,direction,"PIVOT_LEG"
    high_pos=int(high_values.argmax());low_pos=int(low_values.argmin())
    high={"kind":"HIGH","pos":high_pos,"price":float(high_values[high_pos]),
          "time":str(recent.index[high_pos])}
    low={"kind":"LOW","pos":low_pos,"price":float(low_values[low_pos]),
         "time":str(recent.index[low_pos])}
    return ((low,high,"UP","RANGE_FALLBACK") if high_pos>low_pos
            else (high,low,"DOWN","RANGE_FALLBACK"))


def _fib_map(df, current, atr):
    recent=df.tail(200)
    highs=recent["High"].astype(float); lows=recent["Low"].astype(float)
    start,end,direction,method=_active_swing(df,atr)
    low=min(start["price"],end["price"]);high=max(start["price"],end["price"])
    raw_span=high-low
    minimum=max(atr*3,current*0.004)
    qualified=raw_span>=minimum
    span=max(raw_span,1e-9)
    levels={}
    for ratio in FIB_RATIOS:
        price=high-span*ratio if direction=="UP" else low+span*ratio
        levels[f"{ratio:.3f}"]=round(price,2)
    extensions={}
    for ratio in FIB_EXTENSIONS:
        price=(high+span*(ratio-1) if direction=="UP"
               else low-span*(ratio-1))
        extensions[f"{ratio:.3f}"]=round(price,2)
    ote_values=[levels["0.618"],levels["0.786"]]
    ote_low=min(ote_values); ote_high=max(ote_values)
    in_ote=qualified and ote_low<=current<=ote_high
    distance=0.0 if in_ote else min(abs(current-ote_low),abs(current-ote_high))
    golden_values=[levels["0.618"],levels["0.650"]]
    golden_low=min(golden_values);golden_high=max(golden_values)
    equilibrium=levels["0.500"]
    location=("PREMIUM" if current>equilibrium else
              "DISCOUNT" if current<equilibrium else "EQUILIBRIUM")
    return {
        "impulse_direction":direction,"swing_method":method,
        "qualified_swing":qualified,
        "qualification_reason":(
            "QUALIFIED" if qualified else
            f"Swing range {raw_span:.2f} is below minimum {minimum:.2f}"
        ),
        "swing_low":round(low,2),"swing_high":round(high,2),
        "swing_low_time":start["time"] if start["kind"]=="LOW" else end["time"],
        "swing_high_time":start["time"] if start["kind"]=="HIGH" else end["time"],
        "swing_start_time":start["time"],"swing_end_time":end["time"],
        "swing_size":round(span,2),"swing_size_atr":round(span/max(atr,1e-9),2),
        "levels":levels,"ote_low":round(ote_low,2),"ote_high":round(ote_high,2),
        "in_ote":in_ote,"distance_to_ote":round(distance,2),
        "golden_pocket_low":round(golden_low,2),
        "golden_pocket_high":round(golden_high,2),
        "in_golden_pocket":qualified and golden_low<=current<=golden_high,
        "equilibrium_50":equilibrium,"price_location":location,
        "extensions":extensions,
    }


def _range_fib(df, bars, current, atr):
    recent=df.tail(min(bars,len(df)))
    high=float(recent["High"].max());low=float(recent["Low"].min())
    high_pos=int(recent["High"].astype(float).values.argmax())
    low_pos=int(recent["Low"].astype(float).values.argmin())
    direction="UP" if high_pos>low_pos else "DOWN"
    raw_span=high-low
    minimum=max(atr*3,current*0.004)
    qualified=raw_span>=minimum
    span=max(raw_span,1e-9)
    levels={}
    for ratio in FIB_RATIOS:
        price=high-span*ratio if direction=="UP" else low+span*ratio
        levels[f"{ratio:.3f}"]=round(price,2)
    return {
        "name":f"RANGE_{bars}","bars":len(recent),"direction":direction,
        "qualified":qualified,
        "low":round(low,2),"high":round(high,2),"levels":levels,
        "equilibrium":levels["0.500"],
        "price_location":"PREMIUM" if current>levels["0.500"] else "DISCOUNT",
    }


def _fib_ensemble(df,active,current,atr):
    legs=[
        {"name":"ACTIVE_PIVOT","direction":active["impulse_direction"],
         "low":active["swing_low"],"high":active["swing_high"],
         "qualified":active["qualified_swing"],
         "levels":active["levels"],"equilibrium":active["equilibrium_50"],
         "price_location":active["price_location"]},
        _range_fib(df,50,current,atr),_range_fib(df,200,current,atr),
    ]
    points=[]
    for leg in legs:
        if not leg.get("qualified",False):
            continue
        for ratio,price in leg["levels"].items():
            if ratio in {"0.000","1.000"}:continue
            points.append({"price":float(price),"ratio":ratio,"source":leg["name"]})
    tolerance=max(atr*0.18,current*0.00025)
    points.sort(key=lambda row:row["price"])
    clusters=[]
    for point in points:
        if not clusters or abs(point["price"]-clusters[-1]["centre"])>tolerance:
            clusters.append({"items":[point],"centre":point["price"]})
        else:
            clusters[-1]["items"].append(point)
            clusters[-1]["centre"]=sum(x["price"] for x in clusters[-1]["items"])/len(clusters[-1]["items"])
    result=[]
    for cluster in clusters:
        sources=sorted({x["source"] for x in cluster["items"]})
        if len(cluster["items"])<2 or len(sources)<2:continue
        result.append({
            "price":round(cluster["centre"],2),
            "strength":len(cluster["items"]),
            "sources":sources,
            "ratios":[x["ratio"] for x in cluster["items"]],
            "distance_from_price":round(abs(current-cluster["centre"]),2),
            "side":"SUPPORT" if cluster["centre"]<current else "RESISTANCE",
        })
    result.sort(key=lambda row:(-row["strength"],row["distance_from_price"]))
    return {"legs":legs,"clusters":result[:15],"tolerance":round(tolerance,2)}


def _fib_time_windows(df, fib):
    """Describe Fibonacci time symmetry without treating time as a trigger."""
    index=list(df.tail(200).index)
    try:
        start=index.index(pd.Timestamp(fib["swing_start_time"]))
        end=index.index(pd.Timestamp(fib["swing_end_time"]))
    except (ValueError, TypeError):
        return {"impulse_bars":None,"bars_since_swing":None,"windows":[],
                "note":"Swing timestamps are outside the retained sample."}
    impulse=max(1,abs(end-start))
    bars_since=max(0,len(index)-1-end)
    windows=[]
    for ratio in (0.618,1.0,1.618,2.0):
        expected=max(1,round(impulse*ratio))
        distance=abs(bars_since-expected)
        windows.append({
            "ratio":ratio,"expected_bars_after_swing":expected,
            "distance_bars":distance,
            "state":"ACTIVE_WINDOW" if distance<=max(1,round(impulse*0.08))
                    else "PASSED" if bars_since>expected else "UPCOMING",
        })
    return {
        "impulse_bars":impulse,"bars_since_swing":bars_since,
        "windows":windows,
        "note":"Time symmetry is context only and never authorizes an entry.",
    }


def _liquidity_pools(df,current,atr):
    """Cluster repeated pivot highs/lows into buy/sell-side liquidity pools."""
    recent=df.tail(180)
    high=recent["High"].astype(float);low=recent["Low"].astype(float)
    high_values=high.to_numpy();low_values=low.to_numpy()
    tolerance=max(atr*0.16,current*0.00025)
    pivots=[]
    for i in range(2,len(recent)-2):
        if (high_values[i]>high_values[i-2:i].max() and
                high_values[i]>high_values[i+1:i+3].max()):
            pivots.append({"side":"BUY_SIDE","price":float(high_values[i]),
                           "time":str(recent.index[i]),"pos":i})
        if (low_values[i]<low_values[i-2:i].min() and
                low_values[i]<low_values[i+1:i+3].min()):
            pivots.append({"side":"SELL_SIDE","price":float(low_values[i]),
                           "time":str(recent.index[i]),"pos":i})
    pools=[]
    for side in ("BUY_SIDE","SELL_SIDE"):
        rows=sorted((p for p in pivots if p["side"]==side),key=lambda p:p["price"])
        groups=[]
        for row in rows:
            if not groups or abs(row["price"]-groups[-1]["mean"])>tolerance:
                groups.append({"rows":[row],"mean":row["price"]})
            else:
                groups[-1]["rows"].append(row)
                groups[-1]["mean"]=sum(x["price"] for x in groups[-1]["rows"])/len(groups[-1]["rows"])
        for group in groups:
            if len(group["rows"])<2:continue
            price=group["mean"];latest=max(x["pos"] for x in group["rows"])
            after=recent.iloc[latest+1:]
            if side=="BUY_SIDE":
                wicked=bool(len(after) and float(after["High"].max())>price+tolerance)
                reclaimed=bool(len(after) and (
                    (after["High"].astype(float)>price+tolerance)&
                    (after["Close"].astype(float)<price)
                ).any())
            else:
                wicked=bool(len(after) and float(after["Low"].min())<price-tolerance)
                reclaimed=bool(len(after) and (
                    (after["Low"].astype(float)<price-tolerance)&
                    (after["Close"].astype(float)>price)
                ).any())
            state="SWEPT_RECLAIMED" if reclaimed else "SWEPT" if wicked else "RESTING"
            distance=abs(current-price)
            pools.append({
                "side":side,"price":round(price,2),"touches":len(group["rows"]),
                "state":state,"distance_from_price":round(distance,2),
                "distance_atr":round(distance/max(atr,1e-9),2),
                "first_touch_time":group["rows"][0]["time"],
                "last_touch_time":group["rows"][-1]["time"],
                "quality_score":round(min(100,45+len(group["rows"])*10+
                                      TF_WEIGHT.get("",0)+(12 if state=="RESTING" else 0)),1),
            })
    pools.sort(key=lambda row:(row["state"]!="RESTING",row["distance_from_price"],
                              -row["touches"]))
    return pools[:16]


def _displacement_events(df,atr):
    """Find recent closed-candle displacement with a structure break."""
    recent=df.tail(100)
    rows=[]
    for i in range(12,len(recent)):
        row=recent.iloc[i]
        body=abs(float(row["Close"])-float(row["Open"]))
        body_atr=body/max(atr,1e-9)
        prior_high=float(recent["High"].iloc[i-10:i].max())
        prior_low=float(recent["Low"].iloc[i-10:i].min())
        direction=("BULLISH" if float(row["Close"])>prior_high else
                   "BEARISH" if float(row["Close"])<prior_low else None)
        if direction is None or body_atr<0.75:continue
        volume=float(row.get("Volume",0))
        baseline=float(recent["Volume"].iloc[max(0,i-20):i].mean())
        volume_ratio=volume/baseline if baseline>0 else None
        rows.append({
            "time":str(recent.index[i]),"direction":direction,
            "body_atr":round(body_atr,2),
            "range_atr":round((float(row["High"])-float(row["Low"]))/max(atr,1e-9),2),
            "volume_ratio":round(volume_ratio,2) if volume_ratio is not None else None,
            "broke_level":round(prior_high if direction=="BULLISH" else prior_low,2),
            "age_bars":len(recent)-1-i,
            "quality_score":round(min(100,50+body_atr*20+
                                  (max(0,(volume_ratio or 1)-1)*15)),1),
        })
    rows.sort(key=lambda row:(row["age_bars"],-row["quality_score"]))
    return rows[:10]


def _nested_fvgs(fvgs,timeframe):
    active=[row for row in fvgs if row["status"]!="FILLED" and not row["inverted"]]
    rows=[]
    for index,outer in enumerate(active):
        for inner in active[index+1:]:
            if outer["type"]!=inner["type"]:continue
            large,small=(outer,inner) if outer["gap_size"]>=inner["gap_size"] else (inner,outer)
            if large["low"]<=small["low"] and large["high"]>=small["high"]:
                rows.append({
                    "timeframe":timeframe,"direction":large["type"],
                    "outer_low":large["low"],"outer_high":large["high"],
                    "inner_low":small["low"],"inner_high":small["high"],
                    "inner_midpoint":small["midpoint"],
                    "score":round(min(100,(large["quality_score"]+
                                          small["quality_score"])/2+10),1),
                    "description":"A smaller active imbalance is nested inside a broader FVG.",
                })
    rows.sort(key=lambda row:-row["score"])
    return rows[:8]


def _fvg_map(df, current, atr, limit=30):
    recent=df.tail(220)
    rows=[]
    for i in range(2,len(recent)):
        first=recent.iloc[i-2]; third=recent.iloc[i]
        kind=None; bottom=top=None
        if float(first["High"])<float(third["Low"]):
            kind="BULLISH"; bottom=float(first["High"]); top=float(third["Low"])
        elif float(first["Low"])>float(third["High"]):
            kind="BEARISH"; bottom=float(third["High"]); top=float(first["Low"])
        if not kind:
            continue
        future=recent.iloc[i+1:]
        status="OPEN"
        fill_pct=0.0
        width=max(top-bottom,1e-9)
        inversion=False; inversion_direction=None
        if kind=="BULLISH" and len(future):
            reached=float(future["Low"].min())
            if reached<=bottom: status="FILLED"; fill_pct=100.0
            elif reached<top: status="PARTIAL"; fill_pct=(top-reached)/width*100
            if (future["Close"].astype(float)<bottom).any():
                inversion=True;inversion_direction="BEARISH"
        elif kind=="BEARISH" and len(future):
            reached=float(future["High"].max())
            if reached>=top: status="FILLED"; fill_pct=100.0
            elif reached>bottom: status="PARTIAL"; fill_pct=(reached-bottom)/width*100
            if (future["Close"].astype(float)>top).any():
                inversion=True;inversion_direction="BULLISH"
        age=len(recent)-1-i
        touch_rows=future[
            (future["High"].astype(float)>=bottom)&
            (future["Low"].astype(float)<=top)
        ] if len(future) else future
        first_touch_time=str(touch_rows.index[0]) if len(touch_rows) else None
        first_touch_bars=(
            int(recent.index.get_loc(touch_rows.index[0])-i)
            if len(touch_rows) else None
        )
        reaction_atr=None
        if len(touch_rows):
            start=recent.index.get_loc(touch_rows.index[0])
            after=recent.iloc[start:]
            reaction=(
                float(after["High"].max())-top if kind=="BULLISH"
                else bottom-float(after["Low"].min())
            )
            reaction_atr=round(max(0,reaction)/max(atr,1e-9),2)
        middle=recent.iloc[i-1]
        middle_range=max(float(middle["High"]-middle["Low"]),1e-9)
        displacement=abs(float(middle["Close"]-middle["Open"]))/middle_range*100
        volume=float(middle.get("Volume",0))
        baseline=float(recent["Volume"].iloc[max(0,i-21):i-1].mean()) if i>2 else 0
        volume_ratio=volume/baseline if baseline>0 else None
        size_atr=width/max(atr,1e-9)
        quality=35+min(25,size_atr*30)+min(20,max(0,displacement-45)*0.5)
        if volume_ratio is not None:quality+=min(15,max(0,volume_ratio-1)*15)
        quality-=min(20,age/5)
        if inversion:quality=max(20,quality-15)
        formed_ts=recent.index[i]
        hour=getattr(formed_ts,"hour",0)
        session=("ASIA" if 0<=hour<7 else "LONDON" if 7<=hour<13
                 else "NEW_YORK" if 13<=hour<21 else "LATE_US")
        close_through_count=int(
            (future["Close"].astype(float)<bottom).sum() if kind=="BULLISH"
            else (future["Close"].astype(float)>top).sum()
        ) if len(future) else 0
        distance=(
            0 if bottom<=current<=top else min(abs(current-bottom),abs(current-top))
        )
        proximity_atr=distance/max(atr,1e-9)
        revisit_state=(
            "FAILED_INVERSION" if inversion else
            "FULLY_MITIGATED" if status=="FILLED" else
            "TESTING_NOW" if bottom<=current<=top else
            "REACTED" if len(touch_rows) and (reaction_atr or 0)>=0.5 else
            "PARTIAL_TEST" if status=="PARTIAL" else
            "UNTOUCHED"
        )
        remaining_pct=max(0,100-fill_pct)
        decay_score=max(0,100-min(70,age*1.15)-min(30,fill_pct*0.3))
        rows.append({
            "type":kind,"formed_time":str(recent.index[i]),"low":bottom,
            "high":top,"midpoint":(bottom+top)/2,
            "status":status,"fill_pct":round(min(100,max(0,fill_pct)),1),
            "mitigation_pct":round(min(100,max(0,fill_pct)),1),
            "consequent_encroachment":(bottom+top)/2,
            "quarter_25":bottom+width*0.25,
            "quarter_75":bottom+width*0.75,
            "gap_size":width,"size_atr":round(size_atr,3),
            "age_bars":age,
            "freshness":"FRESH" if age<=20 else "MATURE" if age<=60 else "OLD",
            "displacement_body_pct":round(displacement,1),
            "formation_volume_ratio":round(volume_ratio,2) if volume_ratio is not None else None,
            "quality_score":round(max(0,min(100,quality)),1),
            "revisit_state":revisit_state,
            "remaining_imbalance_pct":round(remaining_pct,1),
            "proximity_atr":round(proximity_atr,2),
            "decay_score":round(decay_score,1),
            "zone_role":(
                "INVERSE_RESISTANCE" if inversion and kind=="BULLISH" else
                "INVERSE_SUPPORT" if inversion else
                "SUPPORT" if kind=="BULLISH" else "RESISTANCE"
            ),
            "inverted":inversion,"inversion_direction":inversion_direction,
            "close_through_count":close_through_count,
            "touch_count":len(touch_rows),
            "first_touch_time":first_touch_time,
            "first_touch_bars":first_touch_bars,
            "max_reaction_atr":reaction_atr,
            "formation_session_utc":session,
            "entry_models":{
                "aggressive":top if kind=="BULLISH" else bottom,
                "consequent_encroachment":(bottom+top)/2,
                "deep_mitigation":bottom+width*0.25 if kind=="BULLISH" else bottom+width*0.75,
            },
            "distance_from_price":round(distance,2),
        })
    rows.sort(key=lambda row:(
        row["status"]=="FILLED" and not row["inverted"],
        -row["quality_score"],row["distance_from_price"]
    ))
    return rows[:limit]


def _balanced_price_ranges(fvgs,timeframe):
    bullish=[row for row in fvgs if row["type"]=="BULLISH" and row["status"]!="FILLED"]
    bearish=[row for row in fvgs if row["type"]=="BEARISH" and row["status"]!="FILLED"]
    rows=[]
    for bull in bullish:
        for bear in bearish:
            low=max(bull["low"],bear["low"]);high=min(bull["high"],bear["high"])
            if low<=high:
                rows.append({
                    "timeframe":timeframe,"low":round(low,2),"high":round(high,2),
                    "midpoint":round((low+high)/2,2),
                    "quality_score":round((bull["quality_score"]+bear["quality_score"])/2,1),
                    "description":"Opposing open FVGs overlap into a balanced price range",
                })
    rows.sort(key=lambda row:-row["quality_score"])
    return rows[:8]


def _stacked_fvgs(fvgs,timeframe):
    active=[row for row in fvgs if row["status"]!="FILLED" and not row["inverted"]]
    stacks=[]
    for index,left in enumerate(active):
        for right in active[index+1:]:
            if left["type"]!=right["type"]:continue
            low=max(left["low"],right["low"]);high=min(left["high"],right["high"])
            if low>high:continue
            stacks.append({
                "timeframe":timeframe,"direction":left["type"],
                "low":round(low,2),"high":round(high,2),
                "gap_count":2,
                "score":round(min(100,(left["quality_score"]+right["quality_score"])/2+12),1),
                "formed_times":[left["formed_time"],right["formed_time"]],
                "description":"Two active same-direction FVGs overlap",
            })
    stacks.sort(key=lambda row:-row["score"])
    return stacks[:10]


def _liquidity_voids(fvgs,timeframe):
    active=sorted(
        [row for row in fvgs if row["status"]!="FILLED" and not row["inverted"]],
        key=lambda row:row["formed_time"],
    )
    groups=[]
    for row in active:
        if (groups and groups[-1]["direction"]==row["type"] and
                abs(row["age_bars"]-groups[-1]["last_age"])<=12):
            group=groups[-1];group["rows"].append(row);group["last_age"]=row["age_bars"]
        else:
            groups.append({"direction":row["type"],"rows":[row],"last_age":row["age_bars"]})
    output=[]
    for group in groups:
        if len(group["rows"])<2:continue
        rows=group["rows"]
        output.append({
            "timeframe":timeframe,"direction":group["direction"],
            "low":min(row["low"] for row in rows),
            "high":max(row["high"] for row in rows),
            "gap_count":len(rows),
            "score":round(min(100,sum(row["quality_score"] for row in rows)/len(rows)+
                              min(20,len(rows)*5)),1),
            "description":"Sequence of nearby same-direction imbalances",
        })
    output.sort(key=lambda row:-row["score"])
    return output[:8]


def analyze_timeframe(df, timeframe):
    if df is None or len(df)<55:
        return None
    current=float(df["Close"].iloc[-1]); atr=_atr(df)
    fib=_fib_map(df,current,atr); fvgs=_fvg_map(df,current,atr)
    ensemble=_fib_ensemble(df,fib,current,atr)
    time_windows=_fib_time_windows(df,fib)
    liquidity=_liquidity_pools(df,current,atr)
    displacement=_displacement_events(df,atr)
    open_fvgs=[row for row in fvgs if row["status"]!="FILLED"]
    inverted=[row for row in fvgs if row["inverted"]]
    overlaps=[]
    for row in open_fvgs if fib["qualified_swing"] else []:
        low=max(row["low"],fib["ote_low"]); high=min(row["high"],fib["ote_high"])
        if low<=high:
            overlaps.append({
                "timeframe":timeframe,"direction":row["type"],
                "low":round(low,2),"high":round(high,2),
                "fvg_formed_time":row["formed_time"],
                "fvg_quality_score":row["quality_score"],
                "fvg_freshness":row["freshness"],
                "score":round(min(100,55+row["quality_score"]*0.35+
                                  TF_WEIGHT.get(timeframe,1)*1.5),1),
                "description":"FVG overlaps the 61.8%–78.6% Fibonacci OTE zone",
            })
    bprs=_balanced_price_ranges(fvgs,timeframe)
    stacks=_stacked_fvgs(fvgs,timeframe)
    voids=_liquidity_voids(fvgs,timeframe)
    nested=_nested_fvgs(fvgs,timeframe)
    nearest=min(
        (row for row in fvgs if row["status"]!="FILLED" or row["inverted"]),
        key=lambda row:row["distance_from_price"],default=None,
    )
    setup_score=0.0
    if fib["in_ote"]:setup_score+=35
    if fib["in_golden_pocket"]:setup_score+=15
    if nearest:
        setup_score+=max(0,30-nearest["distance_from_price"]/max(atr,1e-9)*10)
        setup_score+=nearest["quality_score"]*0.2
    if overlaps:setup_score+=20
    prior_high=float(df["High"].iloc[-21:-1].max())
    prior_low=float(df["Low"].iloc[-21:-1].min())
    structure=("BOS_UP" if current>prior_high else
               "BOS_DOWN" if current<prior_low else "RANGE")
    delivery="BALANCED"
    execution=None
    if nearest:
        direction=(nearest["inversion_direction"] if nearest["inverted"]
                   else nearest["type"])
        delivery=("INVERSE_"+direction if nearest["inverted"]
                  else direction+"_IMBALANCE")
        side="BUY" if direction=="BULLISH" else "SELL"
        last=df.iloc[-1]
        trigger=(float(last["High"])+0.08*atr if side=="BUY"
                 else float(last["Low"])-0.08*atr)
        invalidation=(nearest["low"]-0.2*atr if side=="BUY"
                      else nearest["high"]+0.2*atr)
        risk=max(abs(trigger-invalidation),0.5*atr)
        swing_target=(fib["swing_high"] if side=="BUY" else fib["swing_low"])
        target1=(swing_target if (side=="BUY" and swing_target>trigger) or
                 (side=="SELL" and swing_target<trigger)
                 else trigger+(2*risk if side=="BUY" else -2*risk))
        extension=fib["extensions"]["1.272"]
        target2=(extension if (side=="BUY" and extension>target1) or
                 (side=="SELL" and extension<target1)
                 else trigger+(3*risk if side=="BUY" else -3*risk))
        execution={
            "direction":side,"status":"CONDITIONAL_RESEARCH_PLAN",
            "trigger":round(trigger,2),"invalidation":round(invalidation,2),
            "target1":round(target1,2),"target2":round(target2,2),
            "preferred_entry_models":nearest["entry_models"],
            "requirements":[
                "closed-candle trigger",
                "higher-timeframe alignment",
                "normal signal, news, spread, risk, and portfolio gates",
            ],
        }
    nearest_buy=next((row for row in liquidity if row["side"]=="BUY_SIDE"),None)
    nearest_sell=next((row for row in liquidity if row["side"]=="SELL_SIDE"),None)
    draw_on_liquidity=(
        nearest_buy if fib["impulse_direction"]=="UP" else nearest_sell
    ) if fib["qualified_swing"] else None
    latest_displacement=displacement[0] if displacement else None
    delivery_chain={
        "impulse_direction":fib["impulse_direction"] if fib["qualified_swing"] else "UNQUALIFIED",
        "price_location":fib["price_location"],
        "retracement_zone":"OTE" if fib["in_ote"] else
                          "GOLDEN_POCKET" if fib["in_golden_pocket"] else "OUTSIDE",
        "latest_displacement":latest_displacement,
        "nearest_draw_on_liquidity":draw_on_liquidity,
        "active_fvg":nearest,
        "sequence_state":(
            "LIQUIDITY_SWEEP_AND_DISPLACEMENT"
            if latest_displacement and any(x["state"]=="SWEPT_RECLAIMED" for x in liquidity)
            else "DISPLACEMENT_CONFIRMED" if latest_displacement
            else "AWAITING_DISPLACEMENT"
        ),
        "conflicts":[
            text for condition,text in (
                (latest_displacement and latest_displacement["direction"]!=
                 ("BULLISH" if fib["impulse_direction"]=="UP" else "BEARISH"),
                 "Latest displacement opposes the selected Fibonacci leg"),
                (nearest and nearest["inverted"],
                 "Nearest imbalance has inverted polarity"),
            ) if condition
        ],
    }
    return {
        "timeframe":timeframe,"current_price":round(current,2),"atr":round(atr,2),
        "fibonacci":fib,"fair_value_gaps":fvgs,
        "fibonacci_ensemble":ensemble,
        "fibonacci_time_windows":time_windows,
        "open_fvg_count":len(open_fvgs),"inverted_fvg_count":len(inverted),
        "nearest_actionable_fvg":nearest,
        "balanced_price_ranges":bprs,
        "stacked_fvgs":stacks,"liquidity_voids":voids,
        "nested_fvgs":nested,
        "liquidity_pools":liquidity,
        "displacement_events":displacement,
        "delivery_chain":delivery_chain,
        "levels":_level_map(df,current,atr),
        "confluence_zones":overlaps,
        "setup_quality_score":round(min(100,setup_score),1),
        "market_structure_confirmation":structure,
        "delivery_state":delivery,
        "conditional_execution_plan":execution,
    }


def _mtf_confluence(timeframes):
    zones=[]
    for timeframe,row in timeframes.items():
        fib=row["fibonacci"]
        if fib.get("qualified_swing"):
            zones.append({
                "timeframe":timeframe,"kind":"OTE","direction":"BULLISH" if fib["impulse_direction"]=="UP" else "BEARISH",
                "low":fib["ote_low"],"high":fib["ote_high"],
                "weight":TF_WEIGHT.get(timeframe,1),"quality":65,
            })
        for fvg in row["fair_value_gaps"]:
            if fvg["status"]=="FILLED" and not fvg["inverted"]:continue
            zones.append({
                "timeframe":timeframe,
                "kind":"IFVG" if fvg["inverted"] else "FVG",
                "direction":fvg["inversion_direction"] or fvg["type"],
                "low":fvg["low"],"high":fvg["high"],
                "weight":TF_WEIGHT.get(timeframe,1),
                "quality":fvg["quality_score"],
            })
    overlaps=[]
    for index,left in enumerate(zones):
        for right in zones[index+1:]:
            if left["timeframe"]==right["timeframe"]:continue
            low=max(left["low"],right["low"]);high=min(left["high"],right["high"])
            if low>high:continue
            same=left["direction"]==right["direction"]
            score=min(100,35+(left["weight"]+right["weight"])*2+
                      (left["quality"]+right["quality"])*0.2+(15 if same else 0))
            overlaps.append({
                "low":round(low,2),"high":round(high,2),
                "midpoint":round((low+high)/2,2),
                "timeframes":[left["timeframe"],right["timeframe"]],
                "components":[left["kind"],right["kind"]],
                "direction":left["direction"] if same else "MIXED",
                "score":round(score,1),
                "conflict":not same,
            })
    overlaps.sort(key=lambda row:(row["conflict"],-row["score"]))
    return overlaps[:20]


def build_fib_fvg_analysis(df_map):
    timeframes={}; confluence=[];bprs=[]
    for timeframe,df in (df_map or {}).items():
        row=analyze_timeframe(df,timeframe)
        if row:
            timeframes[timeframe]=row
            confluence.extend(row["confluence_zones"])
            bprs.extend(row["balanced_price_ranges"])
    confluence.sort(key=lambda row:-row.get("score",0))
    mtf=_mtf_confluence(timeframes)
    summary={
        "timeframes_analyzed":len(timeframes),
        "open_fvgs":sum(row["open_fvg_count"] for row in timeframes.values()),
        "inverted_fvgs":sum(row["inverted_fvg_count"] for row in timeframes.values()),
        "fib_fvg_overlaps":len(confluence),
        "mtf_overlaps":len(mtf),
        "balanced_price_ranges":len(bprs),
        "stacked_fvgs":sum(len(row["stacked_fvgs"]) for row in timeframes.values()),
        "liquidity_voids":sum(len(row["liquidity_voids"]) for row in timeframes.values()),
        "fib_level_clusters":sum(
            len(row["fibonacci_ensemble"]["clusters"]) for row in timeframes.values()
        ),
        "nested_fvgs":sum(len(row["nested_fvgs"]) for row in timeframes.values()),
        "resting_liquidity_pools":sum(
            sum(1 for pool in row["liquidity_pools"] if pool["state"]=="RESTING")
            for row in timeframes.values()
        ),
        "recent_displacements":sum(
            sum(1 for event in row["displacement_events"] if event["age_bars"]<=12)
            for row in timeframes.values()
        ),
        "highest_quality_timeframe":max(
            timeframes,key=lambda tf:timeframes[tf]["setup_quality_score"],
            default=None,
        ),
    }
    return FibFVGPacket(
        datetime.now(timezone.utc).isoformat(),timeframes,confluence,
        mtf,bprs,summary,
        "Fibonacci and FVG zones are deterministic research levels, not guaranteed reversal points.",
    )


def save_fib_fvg(packet,path="data/latest_fib_fvg.json"):
    atomic_json_write(path,packet.to_dict())