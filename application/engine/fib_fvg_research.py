"""Point-in-time research engine for FVG touch models.

Signals use information available at formation, enter only after a later touch,
and resolve ambiguous stop/target bars against the strategy.
"""
from __future__ import annotations

from datetime import datetime, timezone
from runtime_utils import atomic_json_write, finite_number, finite_sum
from data_manager import normalize_ohlc, inspect_quality, assert_usable, TIMEFRAME_MINUTES
import math
import statistics

import pandas as pd


def _mean(values):
    values = list(values)
    return finite_sum((float(v)/len(values) for v in values), "FVG mean") if values else 0.0


def _atr_at(df,index):
    sample=df.iloc[:index+1]
    close=sample["Close"].astype(float);high=sample["High"].astype(float);low=sample["Low"].astype(float)
    tr=pd.concat([high-low,(high-close.shift()).abs(),(low-close.shift()).abs()],axis=1).max(axis=1)
    value=_mean(tr.tail(14))
    return value if math.isfinite(value) and value>0 else float(close.iloc[-1])*0.001


def _quality(df,index,width,atr):
    middle=df.iloc[index-1]
    candle_range=max(float(middle["High"]-middle["Low"]),1e-9)
    body=abs(float(middle["Close"]-middle["Open"]))/candle_range*100
    baseline=_mean(df["Volume"].iloc[max(0,index-21):index-1])
    ratio=float(middle.get("Volume",0))/baseline if baseline>0 else 1.0
    if not all(math.isfinite(x) for x in (body, ratio)):
        raise ValueError("FVG quality ratios are non-finite")
    score=35+min(25,width/max(atr,1e-9)*30)+min(20,max(0,body-45)*0.5)+min(15,max(0,ratio-1)*15)
    return max(0,min(100,score)),body,ratio


def _fib_overlap(df,index,bottom,top):
    sample=df.iloc[max(0,index-99):index+1]
    high=float(sample["High"].max());low=float(sample["Low"].min())
    high_pos=int(sample["High"].astype(float).values.argmax())
    low_pos=int(sample["Low"].astype(float).values.argmin())
    span=max(high-low,1e-9);direction="UP" if high_pos>low_pos else "DOWN"
    a=high-span*0.618 if direction=="UP" else low+span*0.618
    b=high-span*0.786 if direction=="UP" else low+span*0.786
    return max(bottom,min(a,b))<=min(top,max(a,b))


def backtest_fvg_timeframe(df,timeframe,horizon=30,min_samples=30):
    if not isinstance(timeframe, str) or timeframe not in TIMEFRAME_MINUTES:
        raise ValueError("Unsupported FVG research timeframe")
    if (not isinstance(horizon, int) or not finite_number(horizon) or horizon < 1
            or not isinstance(min_samples, int) or not finite_number(min_samples) or min_samples < 1):
        raise ValueError("FVG horizon and minimum sample must be positive integers")
    method = {
        "metric_definitions":{
            "win_rate_pct":"wins divided by resolved WIN and LOSS outcomes",
            "expectancy_r":"sum of modeled R divided by all formed zones; no-touch and expired zones are 0R placeholders",
        },
        "entry_bar_target_policy":"DEFER_UNPROVEN_TARGET",
        "stop_gap_policy":"OBSERVED_SUBSEQUENT_BAR_OPEN",
        "cost_model":"gross idealized R; no spread, fees, slippage or partial fills",
        "expiry_policy":"unresolved/no-touch observations contribute 0R placeholders",
        "timestamp_semantics":"UTC bar opening indices, not exact intrabar fill times",
        "equity_order_semantics":"formation-ordered model R, not synchronized portfolio equity",
        "entry_model":"planned midpoint range touch, not resting-order fill reconstruction",
        "ambiguous_bar_policy":"STOP_FIRST",
    }
    trades=[]
    if df is not None:
        df = normalize_ohlc(df)
        df.index = df.index.tz_convert("UTC")
        if "Volume" not in df.columns:
            raise ValueError("FVG research requires Volume")
        for column in ("Open", "High", "Low", "Close", "Volume"):
            values = df[column].tolist()
            if any(not finite_number(value) for value in values):
                raise ValueError("FVG research requires finite real prices and volume")
            if column == "Volume" and any(value < 0 for value in values):
                raise ValueError("FVG research volume must be nonnegative")
            df[column] = df[column].astype(float)
        if len(df):
            assert_usable(inspect_quality(df, timeframe))
    if df is None or len(df)<80:
        return {**method,"timeframe":timeframe,"status":"INSUFFICIENT_DATA","trades":[],
                "sample_size":0,"minimum_sample":min_samples}
    for index in range(22,len(df)-horizon):
        first=df.iloc[index-2];third=df.iloc[index]
        if float(first["High"])<float(third["Low"]):
            direction="BUY";bottom=float(first["High"]);top=float(third["Low"])
        elif float(first["Low"])>float(third["High"]):
            direction="SELL";bottom=float(third["High"]);top=float(first["Low"])
        else:
            continue
        atr=_atr_at(df,index);width=max(top-bottom,1e-9)
        quality,body,volume_ratio=_quality(df,index,width,atr)
        entry=bottom+(top-bottom)/2
        stop=bottom-0.25*atr if direction=="BUY" else top+0.25*atr
        risk=abs(entry-stop)
        target=entry+2*risk if direction=="BUY" else entry-2*risk
        if (not all(math.isfinite(x) and x > 0 for x in (entry, stop, target, risk))
                or not (stop < entry < target if direction == "BUY" else target < entry < stop)):
            raise ValueError("FVG research derived geometry is invalid")
        touched=None
        for touch_index in range(index+1,min(len(df),index+horizon+1)):
            bar=df.iloc[touch_index]
            if float(bar["Low"])<=entry<=float(bar["High"]):
                touched=touch_index;break
        if touched is None:
            trades.append({"direction":direction,"formed":str(df.index[index]),
                           "outcome":"NO_TOUCH","r":0.0,"bars_to_touch":None,
                           "quality":round(quality,1),"fib_overlap":_fib_overlap(df,index,bottom,top)})
            continue
        outcome="EXPIRED";result=0.0;bars_to_exit=None;exit_price=None;exit_reason="HORIZON_EXPIRED"
        for exit_index in range(touched,min(len(df),index+horizon+1)):
            bar=df.iloc[exit_index]
            stop_hit=(float(bar["Low"])<=stop if direction=="BUY" else float(bar["High"])>=stop)
            target_hit=(float(bar["High"])>=target if direction=="BUY" else float(bar["Low"])<=target)
            if stop_hit:
                # The entry-bar path is unknown: preserve conservative STOP_FIRST.
                # Only later bar opens can evidence a stop gap after admission.
                opening=float(bar["Open"])
                gap=(exit_index > touched and
                     (opening < stop if direction == "BUY" else opening > stop))
                exit_price=opening if gap else stop
                result=(exit_price-entry)/risk if direction == "BUY" else (entry-exit_price)/risk
                if not math.isfinite(result) or result >= 0:
                    raise ValueError("FVG stop outcome is invalid")
                outcome="LOSS";exit_reason="STOP_GAP" if gap else "STOP"
                bars_to_exit=exit_index-touched;break
            # OHLC cannot establish whether the target preceded the first touch.
            # Do not credit a favorable target on that ambiguous admission bar.
            if target_hit and exit_index > touched:
                outcome="WIN";result=2.0;exit_price=target;exit_reason="TARGET"
                bars_to_exit=exit_index-touched;break
        hour=getattr(df.index[index],"hour",0)
        session="ASIA" if hour<7 else "LONDON" if hour<13 else "NEW_YORK" if hour<21 else "LATE_US"
        trades.append({
            "direction":direction,"formed":str(df.index[index]),"outcome":outcome,
            "r":result,"bars_to_touch":touched-index,"bars_to_exit":bars_to_exit,
            "exit_price":exit_price,"exit_reason":exit_reason,
            "quality":round(quality,1),
            "quality_bucket":"HIGH" if quality>=75 else "MEDIUM" if quality>=55 else "LOW",
            "fib_overlap":_fib_overlap(df,index,bottom,top),
            "session":session,"entry":entry,"stop":stop,
            "target":target,"displacement_body_pct":round(body,1),
            "volume_ratio":round(volume_ratio,2),
        })
    resolved=[row for row in trades if row["outcome"] in {"WIN","LOSS"}]
    wins=[row for row in resolved if row["outcome"]=="WIN"]
    losses=[row for row in resolved if row["outcome"]=="LOSS"]
    sequence=[row["r"] for row in trades]
    equity=0;peak=0;max_drawdown=0
    for value in sequence:
        equity=finite_sum((equity,value), "FVG cumulative R")
        peak=max(peak,equity);max_drawdown=max(max_drawdown,peak-equity)
        if not math.isfinite(max_drawdown):
            raise ValueError("FVG drawdown is non-finite")
    profit_factor=(finite_sum((row["r"] for row in wins), "FVG winning R")/abs(finite_sum((row["r"] for row in losses), "FVG losing R"))
                   if losses else None)
    if profit_factor is not None and not math.isfinite(profit_factor):
        raise ValueError("FVG profit factor is non-finite")
    touched=[row for row in trades if row.get("bars_to_touch") is not None]
    metrics={
        "formed_zones":len(trades),"touched_zones":len(touched),
        "resolved_trades":len(resolved),"wins":len(wins),"losses":len(losses),
        "win_rate_denominator":len(resolved),"expectancy_denominator":len(trades),
        "no_touch_zones":sum(row["outcome"]=="NO_TOUCH" for row in trades),
        "expired_zones":sum(row["outcome"]=="EXPIRED" for row in trades),
        "win_rate_pct":round(len(wins)/len(resolved)*100,1) if resolved else None,
        "expectancy_r":round(finite_sum((v/len(sequence) for v in sequence), "FVG expectancy"),3) if sequence else None,
        "profit_factor":round(profit_factor,3) if profit_factor is not None else None,
        "max_drawdown_r":round(max_drawdown,2),
        "median_bars_to_touch":statistics.median(
            row["bars_to_touch"] for row in touched
        ) if touched else None,
    }
    status="RESEARCH_READY" if len(resolved)>=min_samples else "INSUFFICIENT_SAMPLE"
    return {**method,"timeframe":timeframe,"status":status,"minimum_sample":min_samples,
            "sample_size":len(resolved),"metrics":metrics,"trades":trades}


def build_fib_fvg_research(df_map,horizon=30,min_samples=30):
    reports={tf:backtest_fvg_timeframe(df,tf,horizon,min_samples)
             for tf,df in (df_map or {}).items()}
    return {
        "generated_utc":datetime.now(timezone.utc).isoformat(),
        "model":"FVG consequent-encroachment touch; 0.25 ATR stop; 2R target",
        "point_in_time":True,"ambiguous_bar_policy":"STOP_FIRST",
        "entry_bar_target_policy":"DEFER_UNPROVEN_TARGET",
        "stop_gap_policy":"OBSERVED_SUBSEQUENT_BAR_OPEN",
        "cost_model":"gross idealized R; no spread, fees, slippage or partial fills",
        "expiry_policy":"unresolved/no-touch observations contribute 0R placeholders",
        "timeframes":reports,
        "ready_timeframes":[tf for tf,row in reports.items()
                            if row["status"]=="RESEARCH_READY"],
        "warning":"Historical research is not a forecast or evidence of live profitability.",
    }


def save_fib_fvg_research(report,path="data/latest_fib_fvg_research.json"):
    atomic_json_write(path,report)