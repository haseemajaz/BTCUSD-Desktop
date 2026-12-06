"""Closed-candle moving-average and RSI research engine."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from itertools import pairwise
from datetime import datetime, timezone
from runtime_utils import atomic_json_write
import math

import numpy as np
import pandas as pd


EMA_PERIODS=(8,13,21,34,50,100,200)
SMA_PERIODS=(20,50,200)
TF_WEIGHT={"M1":1,"M5":2,"M15":3,"M30":4,"H1":5,"H4":7,"D1":9,"W1":11}


@dataclass(frozen=True)
class MARSIPacket:
    generated_utc: str
    timeframes: dict
    mtf_momentum: dict
    summary: dict
    note: str

    def to_dict(self):
        return asdict(self)


def _atr(df,period=14):
    close=df["Close"].astype(float);high=df["High"].astype(float);low=df["Low"].astype(float)
    tr=pd.concat([high-low,(high-close.shift()).abs(),
                  (low-close.shift()).abs()],axis=1).max(axis=1)
    value=float(tr.rolling(period).mean().iloc[-1])
    return value if math.isfinite(value) and value>0 else float(close.iloc[-1])*0.001


def _rsi(close,period=14):
    close=close.astype(float)
    delta=close.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/period,adjust=False,min_periods=period).mean()
    rs=gain/loss.replace(0,float("nan"))
    value=100-(100/(1+rs))
    # A flat series has no gains *and* no losses.  Treating that case as zero
    # made an unchanged market look maximally oversold and created false
    # bearish momentum votes.  Wilder RSI is neutral when both are zero.
    both_zero=gain.eq(0)&loss.eq(0)
    value=value.where(loss.ne(0),100).where(gain.ne(0),0)
    value=value.where(~both_zero,50)
    return value.fillna(50)


def _wma(series,period):
    """Linear weighted average without per-window Python callbacks."""
    values=series.astype(float).to_numpy()
    output=np.full(len(values),np.nan,dtype=float)
    if len(values)>=period:
        weights=np.arange(1,period+1,dtype=float)
        # np.convolve reverses the kernel, hence weights[::-1].
        output[period-1:]=np.convolve(
            values,weights[::-1]/weights.sum(),mode="valid"
        )
    return pd.Series(output,index=series.index,dtype=float)


def _hma(series,period):
    half=max(2,period//2);root=max(2,int(math.sqrt(period)))
    raw=2*_wma(series,half)-_wma(series,period)
    return _wma(raw,root)


def _slope_atr(series,atr,bars=5):
    if len(series)<=bars:return 0.0
    return (float(series.iloc[-1])-float(series.iloc[-1-bars]))/max(atr*bars,1e-9)


def _last_cross(fast,slow,lookback=40):
    diff=fast-slow
    rows=[]
    start=max(1,len(diff)-lookback)
    for i in range(start,len(diff)):
        before=float(diff.iloc[i-1]);now=float(diff.iloc[i])
        if before<=0<now:
            rows.append({"direction":"BULLISH","time":str(diff.index[i]),
                         "age_bars":len(diff)-1-i})
        elif before>=0>now:
            rows.append({"direction":"BEARISH","time":str(diff.index[i]),
                         "age_bars":len(diff)-1-i})
    return rows[-1] if rows else None


def _confirmed_pivots(series,kind,order=3):
    rows=[]
    for i in range(order,len(series)-order):
        window=series.iloc[i-order:i+order+1]
        matched=(series.iloc[i]>=window.max() if kind=="HIGH"
                 else series.iloc[i]<=window.min())
        if matched:
            rows.append({"position":i,"time":str(series.index[i]),
                         "confirmed_time":str(series.index[i+order]),
                         "value":float(series.iloc[i])})
    return rows


def _rsi_divergence(df,rsi14):
    recent=df.tail(220);rsi14=rsi14.loc[recent.index]
    output=[]
    for kind,direction in (("LOW","BULLISH"),("HIGH","BEARISH")):
        source=recent["Low"].astype(float) if kind=="LOW" else recent["High"].astype(float)
        pivots=_confirmed_pivots(source,kind)
        if len(pivots)<2:continue
        left,right=pivots[-2],pivots[-1]
        left_rsi=float(rsi14.iloc[left["position"]]);right_rsi=float(rsi14.iloc[right["position"]])
        regular=(right["value"]<left["value"] and right_rsi>left_rsi
                 if kind=="LOW" else
                 right["value"]>left["value"] and right_rsi<left_rsi)
        hidden=(right["value"]>left["value"] and right_rsi<left_rsi
                if kind=="LOW" else
                right["value"]<left["value"] and right_rsi>left_rsi)
        div_type="REGULAR" if regular else "HIDDEN" if hidden else None
        if div_type:
            age=len(recent)-1-right["position"]
            strength=min(100,50+abs(right_rsi-left_rsi)*2+
                         min(20,abs(right["value"]-left["value"])/
                             max(abs(left["value"]),1)*1000))
            output.append({
                "type":div_type,"direction":direction,
                "price_left":round(left["value"],2),
                "price_right":round(right["value"],2),
                "rsi_left":round(left_rsi,1),"rsi_right":round(right_rsi,1),
                "left_time":left["time"],"right_time":right["time"],
                "confirmed_time":right["confirmed_time"],
                "age_bars":age,"strength":round(strength,1),
            })
    output.sort(key=lambda row:(row["age_bars"],-row["strength"]))
    return output


def _failure_swing(rsi14):
    values=rsi14.tail(30)
    lows=_confirmed_pivots(values,"LOW",order=2)
    highs=_confirmed_pivots(values,"HIGH",order=2)
    current=float(values.iloc[-1])
    if len(lows)>=2:
        first,second=lows[-2],lows[-1]
        between=values.iloc[first["position"]:second["position"]+1]
        interim=float(between.max())
        if first["value"]<30 and second["value"]>first["value"] and current>interim:
            return {"direction":"BULLISH","state":"CONFIRMED",
                    "trigger_rsi":round(interim,1),
                    "first_extreme":round(first["value"],1),
                    "second_extreme":round(second["value"],1)}
    if len(highs)>=2:
        first,second=highs[-2],highs[-1]
        between=values.iloc[first["position"]:second["position"]+1]
        interim=float(between.min())
        if first["value"]>70 and second["value"]<first["value"] and current<interim:
            return {"direction":"BEARISH","state":"CONFIRMED",
                    "trigger_rsi":round(interim,1),
                    "first_extreme":round(first["value"],1),
                    "second_extreme":round(second["value"],1)}
    return None


def _ma_state(close,atr):
    emas={period:close.ewm(span=period,adjust=False).mean() for period in EMA_PERIODS}
    smas={period:close.rolling(period,min_periods=min(period,20)).mean()
          for period in SMA_PERIODS}
    values={f"ema_{p}":round(float(s.iloc[-1]),2) for p,s in emas.items()}
    values.update({f"sma_{p}":round(float(s.iloc[-1]),2) for p,s in smas.items()})
    current=float(close.iloc[-1])
    bull_stack=all(float(emas[a].iloc[-1])>float(emas[b].iloc[-1])
                   for a,b in pairwise(EMA_PERIODS))
    bear_stack=all(float(emas[a].iloc[-1])<float(emas[b].iloc[-1])
                   for a,b in pairwise(EMA_PERIODS))
    ribbon=[float(emas[p].iloc[-1]) for p in (8,13,21,34)]
    width=(max(ribbon)-min(ribbon))/max(atr,1e-9)
    compression=width<=0.35
    fast_slope=_slope_atr(emas[21],atr)
    slow_slope=_slope_atr(emas[50],atr)
    state=("BULLISH_STACK" if bull_stack else "BEARISH_STACK" if bear_stack else
           "COMPRESSED" if compression else "MIXED")
    price_position=("ABOVE_RIBBON" if current>max(ribbon) else
                    "BELOW_RIBBON" if current<min(ribbon) else "INSIDE_RIBBON")
    distances={f"ema_{p}_distance_atr":round((current-float(emas[p].iloc[-1]))/
                                             max(atr,1e-9),2)
               for p in (8,21,50,200)}
    crosses={}
    for fast,slow in ((8,21),(21,50),(50,200)):
        crosses[f"ema_{fast}_{slow}"]=_last_cross(emas[fast],emas[slow])
    return {
        "values":values,"state":state,"price_position":price_position,
        "ribbon_width_atr":round(width,3),"compression":compression,
        "ema21_slope_atr_per_bar":round(fast_slope,3),
        "ema50_slope_atr_per_bar":round(slow_slope,3),
        "crosses":crosses,**distances,
    }


def _volume_weighted_averages(df,atr,timeframe):
    close=df["Close"].astype(float);volume=df["Volume"].astype(float)
    typical=(df["High"].astype(float)+df["Low"].astype(float)+close)/3
    rolling_volume=volume.rolling(20).sum().replace(0,float("nan"))
    vwma20=(close*volume).rolling(20).sum()/rolling_volume
    hma21=_hma(close,21);hma55=_hma(close,55)
    index=pd.DatetimeIndex(df.index)
    if index.tz is None:
        index=index.tz_localize("UTC")
    else:
        index=index.tz_convert("UTC")
    session_key=pd.Series(index.strftime("%Y-%m-%d"),index=df.index)
    cumulative_pv=(typical*volume).groupby(session_key).cumsum()
    cumulative_volume=volume.groupby(session_key).cumsum().replace(0,float("nan"))
    session_vwap=cumulative_pv/cumulative_volume
    current=float(close.iloc[-1]);vwap=float(session_vwap.fillna(close).iloc[-1])
    vwma_value=float(vwma20.dropna().iloc[-1]) if len(vwma20.dropna()) else current
    hma21_value=float(hma21.dropna().iloc[-1]) if len(hma21.dropna()) else current
    hma55_value=float(hma55.dropna().iloc[-1]) if len(hma55.dropna()) else current
    prior_close=float(close.iloc[-2]);prior_vwap=float(session_vwap.iloc[-2])
    # A daily or weekly candle is itself a whole session, so resetting VWAP on
    # each bar degenerates to typical price and can manufacture reclaim events.
    # Session VWAP is therefore explicitly intraday-only.
    session_vwap_applicable=timeframe not in {"D1","W1"}
    event=(("BULLISH_RECLAIM" if prior_close<=prior_vwap and current>vwap else
            "BEARISH_LOSS" if prior_close>=prior_vwap and current<vwap else None)
           if session_vwap_applicable else None)
    hma_delta=hma21_value-hma55_value
    hma_epsilon=max(abs(current)*1e-10,1e-12)
    if hma_delta>hma_epsilon:
        hma_state="BULLISH"
    elif hma_delta<-hma_epsilon:
        hma_state="BEARISH"
    else:
        hma_state="NEUTRAL"
    return {
        "vwma_20":round(vwma_value,2),
        "hma_21":round(hma21_value,2),
        "hma_55":round(hma55_value,2),
        "session_vwap":round(vwap,2),
        "session_vwap_applicable":session_vwap_applicable,
        "price_vs_session_vwap":"ABOVE" if current>vwap else "BELOW",
        "session_vwap_distance_atr":round((current-vwap)/max(atr,1e-9),2),
        "session_vwap_event":event,
        "hma_state":hma_state,
    }


def _macd_state(close,atr):
    fast=close.ewm(span=12,adjust=False).mean()
    slow=close.ewm(span=26,adjust=False).mean()
    line=fast-slow;signal=line.ewm(span=9,adjust=False).mean();hist=line-signal
    cross=_last_cross(line,signal,lookback=40)
    zero_event=None
    if float(line.iloc[-2])<=0<float(line.iloc[-1]):zero_event="BULLISH_ZERO_RECLAIM"
    elif float(line.iloc[-2])>=0>float(line.iloc[-1]):zero_event="BEARISH_ZERO_LOSS"
    acceleration=float(hist.iloc[-1])-float(hist.iloc[-2])
    delta=float(line.iloc[-1])-float(signal.iloc[-1])
    state=("BULLISH" if delta>1e-12 else "BEARISH" if delta<-1e-12 else "NEUTRAL")
    return {
        "line":round(float(line.iloc[-1]),3),
        "signal":round(float(signal.iloc[-1]),3),
        "histogram":round(float(hist.iloc[-1]),3),
        "histogram_atr":round(float(hist.iloc[-1])/max(atr,1e-9),4),
        "histogram_acceleration":round(acceleration,3),
        "state":state,"position":"ABOVE_ZERO" if float(line.iloc[-1])>0 else "BELOW_ZERO",
        "latest_cross":cross,"zero_line_event":zero_event,
    }


def _dmi_adx_state(df,period=14):
    high=df["High"].astype(float);low=df["Low"].astype(float);close=df["Close"].astype(float)
    up=high.diff();down=-low.diff()
    plus_dm=up.where((up>down)&(up>0),0.0)
    minus_dm=down.where((down>up)&(down>0),0.0)
    tr=pd.concat([high-low,(high-close.shift()).abs(),
                  (low-close.shift()).abs()],axis=1).max(axis=1)
    atr_w=tr.ewm(alpha=1/period,adjust=False,min_periods=period).mean().replace(0,float("nan"))
    plus_di=100*plus_dm.ewm(alpha=1/period,adjust=False,min_periods=period).mean()/atr_w
    minus_di=100*minus_dm.ewm(alpha=1/period,adjust=False,min_periods=period).mean()/atr_w
    denominator=(plus_di+minus_di).replace(0,float("nan"))
    dx=100*(plus_di-minus_di).abs()/denominator
    adx=dx.ewm(alpha=1/period,adjust=False,min_periods=period).mean().fillna(0)
    value=float(adx.iloc[-1]);prior=float(adx.iloc[-4]) if len(adx)>=4 else value
    strength=("EXTREME" if value>=50 else "STRONG" if value>=35 else
              "TRENDING" if value>=22 else "WEAK")
    di_delta=float(plus_di.fillna(0).iloc[-1])-float(minus_di.fillna(0).iloc[-1])
    direction=("BULLISH" if di_delta>1e-9 else
               "BEARISH" if di_delta<-1e-9 else "NEUTRAL")
    return {
        "adx_14":round(value,1),
        "plus_di":round(float(plus_di.fillna(0).iloc[-1]),1),
        "minus_di":round(float(minus_di.fillna(0).iloc[-1]),1),
        "direction":direction,"strength":strength,
        "rising":value>prior,"change_3_bars":round(value-prior,1),
    }


def _stoch_rsi_state(rsi14):
    low=rsi14.rolling(14).min();high=rsi14.rolling(14).max()
    raw=100*(rsi14-low)/(high-low).replace(0,float("nan"))
    k=raw.rolling(3).mean().fillna(50);d=k.rolling(3).mean().fillna(50)
    event=None
    if float(k.iloc[-2])<=float(d.iloc[-2]) and float(k.iloc[-1])>float(d.iloc[-1]):
        event="BULLISH_CROSS"
    elif float(k.iloc[-2])>=float(d.iloc[-2]) and float(k.iloc[-1])<float(d.iloc[-1]):
        event="BEARISH_CROSS"
    kval=float(k.iloc[-1]);dval=float(d.iloc[-1])
    zone="OVERBOUGHT" if kval>=80 else "OVERSOLD" if kval<=20 else "MID"
    state=("BULLISH" if kval>dval+1e-9 else
           "BEARISH" if kval<dval-1e-9 else "NEUTRAL")
    return {"k":round(kval,1),"d":round(dval,1),"zone":zone,
            "state":state,"cross_event":event}


def _volatility_state(df,atr):
    close=df["Close"].astype(float)
    middle=close.rolling(20).mean();std=close.rolling(20).std()
    upper=middle+2*std;lower=middle-2*std
    ema20=close.ewm(span=20,adjust=False).mean()
    tr=pd.concat([
        df["High"].astype(float)-df["Low"].astype(float),
        (df["High"].astype(float)-close.shift()).abs(),
        (df["Low"].astype(float)-close.shift()).abs(),
    ],axis=1).max(axis=1)
    atr_series=tr.rolling(14).mean()
    kc_upper=ema20+1.5*atr_series;kc_lower=ema20-1.5*atr_series
    squeeze=bool(float(upper.iloc[-1])<float(kc_upper.iloc[-1]) and
                 float(lower.iloc[-1])>float(kc_lower.iloc[-1]))
    prior_squeeze=bool(float(upper.iloc[-2])<float(kc_upper.iloc[-2]) and
                       float(lower.iloc[-2])>float(kc_lower.iloc[-2]))
    release=prior_squeeze and not squeeze
    width=(float(upper.iloc[-1])-float(lower.iloc[-1]))/max(float(middle.iloc[-1]),1e-9)*100
    widths=(upper-lower)/middle.replace(0,float("nan"))*100
    history=widths.tail(160).dropna()
    width_percentile=float((history<=width).mean()*100) if len(history) else 50
    atr_history=atr_series.tail(160).dropna()
    atr_percentile=float((atr_history<=atr).mean()*100) if len(atr_history) else 50
    price=float(close.iloc[-1])
    band_position=(price-float(lower.iloc[-1]))/max(float(upper.iloc[-1]-lower.iloc[-1]),1e-9)*100
    regime=("EXPANSION" if atr_percentile>=75 or width_percentile>=80 else
            "COMPRESSION" if squeeze or width_percentile<=25 else "NORMAL")
    return {
        "bollinger_upper":round(float(upper.iloc[-1]),2),
        "bollinger_middle":round(float(middle.iloc[-1]),2),
        "bollinger_lower":round(float(lower.iloc[-1]),2),
        "band_width_pct":round(width,2),"band_width_percentile":round(width_percentile,1),
        "band_position_pct":round(band_position,1),
        "keltner_upper":round(float(kc_upper.iloc[-1]),2),
        "keltner_lower":round(float(kc_lower.iloc[-1]),2),
        "squeeze_on":squeeze,"squeeze_release":release,
        "atr_percentile":round(atr_percentile,1),"regime":regime,
    }


def _rsi_state(df):
    close=df["Close"].astype(float)
    series={p:_rsi(close,p) for p in (7,14,21)}
    r7=float(series[7].iloc[-1]);r14=float(series[14].iloc[-1]);r21=float(series[21].iloc[-1])
    prior=float(series[14].iloc[-6]) if len(series[14])>=6 else r14
    slope=(r14-prior)/5
    zone=("EXTREME_OVERBOUGHT" if r14>=80 else "OVERBOUGHT" if r14>=70 else
          "EXTREME_OVERSOLD" if r14<=20 else "OVERSOLD" if r14<=30 else
          "BULLISH" if r14>=55 else "BEARISH" if r14<=45 else "NEUTRAL")
    recent=series[14].tail(60)
    regime=("BULL_RANGE" if float(recent.quantile(.25))>=40 and float(recent.max())>=65
            else "BEAR_RANGE" if float(recent.quantile(.75))<=60 and float(recent.min())<=35
            else "RANGE")
    centre_event=None
    if float(series[14].iloc[-2])<=50<r14:centre_event="BULLISH_50_RECLAIM"
    elif float(series[14].iloc[-2])>=50>r14:centre_event="BEARISH_50_LOSS"
    alignment=("BULLISH" if r7>r14>r21 else "BEARISH" if r7<r14<r21 else "MIXED")
    return {
        "rsi_7":round(r7,1),"rsi_14":round(r14,1),"rsi_21":round(r21,1),
        "zone":zone,"regime":regime,"alignment":alignment,
        "slope_per_bar":round(slope,2),"centreline_event":centre_event,
        "divergences":_rsi_divergence(df,series[14]),
        "failure_swing":_failure_swing(series[14]),
        "stochastic_rsi":_stoch_rsi_state(series[14]),
    }


def analyze_timeframe(df,timeframe):
    if df is None or len(df)<60:return None
    close=df["Close"].astype(float);current=float(close.iloc[-1]);atr=_atr(df)
    ma=_ma_state(close,atr);rsi=_rsi_state(df)
    weighted=_volume_weighted_averages(df,atr,timeframe)
    macd=_macd_state(close,atr)
    dmi_adx=_dmi_adx_state(df)
    volatility=_volatility_state(df,atr)
    bullish=0;bearish=0;reasons=[]
    if ma["state"]=="BULLISH_STACK":bullish+=30;reasons.append("Bullish EMA stack")
    elif ma["state"]=="BEARISH_STACK":bearish+=30;reasons.append("Bearish EMA stack")
    if ma["ema21_slope_atr_per_bar"]>0.03:bullish+=15
    elif ma["ema21_slope_atr_per_bar"]<-0.03:bearish+=15
    if rsi["alignment"]=="BULLISH":bullish+=20;reasons.append("RSI 7/14/21 bullish alignment")
    elif rsi["alignment"]=="BEARISH":bearish+=20;reasons.append("RSI 7/14/21 bearish alignment")
    if rsi["regime"]=="BULL_RANGE":bullish+=15
    elif rsi["regime"]=="BEAR_RANGE":bearish+=15
    if rsi["divergences"]:
        if rsi["divergences"][0]["direction"]=="BULLISH":bullish+=15
        else:bearish+=15
    if macd["state"]=="BULLISH":bullish+=12
    elif macd["state"]=="BEARISH":bearish+=12
    if dmi_adx["strength"] in ("TRENDING","STRONG","EXTREME"):
        if dmi_adx["direction"]=="BULLISH":bullish+=12
        elif dmi_adx["direction"]=="BEARISH":bearish+=12
    if weighted["hma_state"]=="BULLISH":bullish+=8
    elif weighted["hma_state"]=="BEARISH":bearish+=8
    bias=("BULLISH" if bullish>bearish+10 else
          "BEARISH" if bearish>bullish+10 else "NEUTRAL")
    score=max(bullish,bearish)
    directions=[
        "BULLISH" if ma["state"]=="BULLISH_STACK" else
        "BEARISH" if ma["state"]=="BEARISH_STACK" else None,
        rsi["alignment"] if rsi["alignment"]!="MIXED" else None,
        macd["state"] if macd["state"]!="NEUTRAL" else None,
        dmi_adx["direction"] if dmi_adx["direction"]!="NEUTRAL" else None,
        weighted["hma_state"] if weighted["hma_state"]!="NEUTRAL" else None,
    ]
    directions=[value for value in directions if value]
    conflict_groups=min(directions.count("BULLISH"),directions.count("BEARISH"))
    conflict=conflict_groups>0
    return {
        "timeframe":timeframe,"current_price":round(current,2),"atr":round(atr,2),
        "moving_averages":ma,"volume_weighted_averages":weighted,
        "rsi":rsi,"macd":macd,"dmi_adx":dmi_adx,
        "volatility_bands":volatility,
        "bias":bias,"confluence_score":round(min(100,score),1),
        "conflict":bool(conflict),"conflict_groups":conflict_groups,
        "indicator_votes":{
            "bullish":directions.count("BULLISH"),
            "bearish":directions.count("BEARISH"),
            "total":len(directions),
        },
        "reasons":reasons,
    }


def _mtf_momentum(timeframes):
    bull=bear=neutral=0;rows=[]
    for tf,row in timeframes.items():
        weight=TF_WEIGHT.get(tf,1);bias=row["bias"]
        if bias=="BULLISH":bull+=weight
        elif bias=="BEARISH":bear+=weight
        else:neutral+=weight
        rows.append({"timeframe":tf,"bias":bias,"weight":weight,
                     "ma_state":row["moving_averages"]["state"],
                     "rsi_14":row["rsi"]["rsi_14"],
                     "rsi_regime":row["rsi"]["regime"],
                     "conflict":row["conflict"]})
    bias=("BULLISH" if bull>bear*1.25 else "BEARISH" if bear>bull*1.25 else "MIXED")
    total=max(1,bull+bear+neutral)
    return {"bias":bias,"bullish_weight":bull,"bearish_weight":bear,
            "neutral_weight":neutral,"alignment_pct":round(max(bull,bear)/total*100,1),
            "timeframes":rows}


def build_ma_rsi_analysis(df_map):
    timeframes={}
    for timeframe,df in (df_map or {}).items():
        row=analyze_timeframe(df,timeframe)
        if row:timeframes[timeframe]=row
    mtf=_mtf_momentum(timeframes)
    summary={
        "timeframes_analyzed":len(timeframes),
        "bullish_stacks":sum(r["moving_averages"]["state"]=="BULLISH_STACK"
                             for r in timeframes.values()),
        "bearish_stacks":sum(r["moving_averages"]["state"]=="BEARISH_STACK"
                             for r in timeframes.values()),
        "compressed_ribbons":sum(r["moving_averages"]["compression"]
                                 for r in timeframes.values()),
        "active_divergences":sum(len(r["rsi"]["divergences"])
                                 for r in timeframes.values()),
        "confirmed_failure_swings":sum(bool(r["rsi"]["failure_swing"])
                                       for r in timeframes.values()),
        "ma_rsi_conflicts":sum(r["conflict"] for r in timeframes.values()),
        "macd_bullish":sum(r["macd"]["state"]=="BULLISH" for r in timeframes.values()),
        "adx_trending":sum(r["dmi_adx"]["strength"] in ("TRENDING","STRONG","EXTREME")
                           for r in timeframes.values()),
        "bb_kc_squeezes":sum(r["volatility_bands"]["squeeze_on"]
                             for r in timeframes.values()),
        "squeeze_releases":sum(r["volatility_bands"]["squeeze_release"]
                               for r in timeframes.values()),
        "vwap_reclaims":sum(bool(r["volume_weighted_averages"]["session_vwap_event"])
                            for r in timeframes.values()),
    }
    return MARSIPacket(
        datetime.now(timezone.utc).isoformat(),timeframes,mtf,summary,
        "Moving-average and RSI states are closed-candle research context, not trade approvals.",
    )


def save_ma_rsi(packet,path="data/latest_ma_rsi.json"):
    atomic_json_write(path,packet.to_dict())