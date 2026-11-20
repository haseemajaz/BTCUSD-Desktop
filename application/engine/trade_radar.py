"""Pre-confirmation BTCUSD setup radar.

Radar candidates are watch-list hypotheses, never trade approvals. They become
normal signals only after the existing filters, candle gate, risk, and portfolio
controls pass.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from runtime_utils import atomic_json_write
import hashlib
import math

import pandas as pd
from data_manager import (
    TIMEFRAME_MINUTES, assert_usable, inspect_quality, normalize_ohlc,
)


WINDOWS = {
    "M1": "next 1–10 minutes", "M5": "next 5–45 minutes",
    "M15": "next 15–120 minutes", "M30": "next 30 minutes–4 hours",
    "H1": "next 1–8 hours", "H4": "next 4–24 hours",
    "D1": "next 1–5 days", "W1": "next 1–6 weeks",
}


@dataclass(frozen=True)
class RadarPacket:
    generated_utc: str
    market_bias: str
    candle_coverage_pct: float
    total_candidates: int
    candidates: list[dict]
    opportunity_clusters: list[dict]
    timeframe_heatmap: dict
    note: str

    def to_dict(self):
        return asdict(self)


def _clamp(value, low, high):
    return max(low, min(high, value))


def _atr(df):
    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    tr = pd.concat([high-low, (high-close.shift()).abs(), (low-close.shift()).abs()], axis=1).max(axis=1)
    return float(tr.rolling(14).mean().iloc[-1])


def _has_price_variation(df,lookback=20):
    """Reject degenerate/unchanged samples before creating directional ideas."""
    if df is None or len(df)<lookback:
        return False
    recent=df.tail(lookback)
    high=recent["High"].astype(float)
    low=recent["Low"].astype(float)
    close=recent["Close"].astype(float)
    price=max(abs(float(close.iloc[-1])),1e-9)
    observed=max(float(high.max()-low.min()),
                 float((high-low).max()),
                 float(close.max()-close.min()))
    return math.isfinite(observed) and observed>price*1e-7


def _candidate(tf, setup, side, readiness, trigger, stop, target, price,
               matrix_row, reasons, blockers):
    if (
        tf not in WINDOWS or side not in {"BUY","SELL"}
        or not isinstance(setup,str) or not setup.strip()
        or isinstance(readiness,bool)
    ):
        return None
    try:
        readiness=float(readiness)
        trigger=float(trigger)
        stop=float(stop)
        target=float(target)
        price=float(price)
    except (TypeError,ValueError):
        return None
    coherent=(
        stop < trigger < target if side=="BUY"
        else target < trigger < stop
    )
    if (
        not math.isfinite(readiness) or not 0 <= readiness <= 100
        or not all(math.isfinite(value) and value > 0
                   for value in (trigger,stop,target,price))
        or not coherent
    ):
        return None
    # The packet currently publishes two-decimal levels. Suppress a research
    # candidate if that representation collapses its direction/geometry; never
    # fabricate adjusted levels. Broker precision is not available here.
    published_trigger, published_stop, published_target = (round(v, 2) for v in (trigger, stop, target))
    if not (published_stop < published_trigger < published_target if side == "BUY"
            else published_target < published_trigger < published_stop):
        return None
    risk = abs(trigger-stop)
    target2 = trigger + (risk*3 if side == "BUY" else -risk*3)
    stage = "ARMED" if readiness >= 82 else "FORMING" if readiness >= 68 else "WATCH"
    raw = f"{tf}:{setup}:{side}:{round(trigger,2)}"
    return {
        "id": hashlib.sha1(raw.encode()).hexdigest()[:12],
        "timeframe": tf, "setup": setup, "direction": side, "stage": stage,
        "readiness": round(readiness, 1),
        "market_price": round(price, 2), "trigger": round(trigger, 2),
        "invalidation": round(stop, 2), "target1": round(target, 2),
        "target2": round(target2, 2),
        "estimated_window": WINDOWS.get(tf, "next session"),
        "candle_bias": (matrix_row or {}).get("bias", "UNKNOWN"),
        "candle_score": (matrix_row or {}).get("score"),
        "reasons": [str(x) for x in (reasons or [])[:5]],
        "blockers": list(dict.fromkeys(
            str(x) for x in (blockers or [])[:4] if str(x).strip()
        )),
        "status": "WATCHLIST_ONLY",
    }


def _enrich_candidate(row,df):
    price=float(row["market_price"])
    atr=max(_atr(df),price*1e-6)
    trigger=float(row["trigger"]);stop=float(row["invalidation"])
    target1=float(row["target1"]);target2=float(row["target2"])
    trigger_distance=abs(trigger-price)
    trigger_atr=trigger_distance/atr
    risk=max(abs(trigger-stop),price*1e-9)
    rr1=abs(target1-trigger)/risk
    rr2=abs(target2-trigger)/risk
    blockers=list(row.get("blockers") or [])
    if blockers:
        workflow="BLOCKED"
    elif trigger_atr<=0.12:
        workflow="AWAITING_CLOSED_CANDLE"
    elif trigger_atr<=0.45:
        workflow="APPROACHING_TRIGGER"
    else:
        workflow="MONITORING"
    confluence=_clamp(float(row["readiness"])-len(blockers)*9+
                      min(8,abs(float(row.get("candle_score") or 0))/12),0,100)
    grade=("A" if confluence>=84 and not blockers and rr1>=1.5 else
           "B" if confluence>=72 and len(blockers)<=1 and rr1>=1.25 else
           "C" if confluence>=58 else "D")
    row.update({
        "workflow_stage":workflow,
        "grade":grade,
        "confluence_score":round(confluence,1),
        "distance_to_trigger":round(trigger_distance,2),
        "distance_to_trigger_atr":round(trigger_atr,2),
        "risk_reward_target1":round(rr1,2),
        "risk_reward_target2":round(rr2,2),
        "activation_checklist":[
            {"label":"Price reached trigger zone",
             "state":"READY" if trigger_atr<=0.12 else "WAIT"},
            {"label":"Closed candle confirmed",
             "state":"WAIT"},
            {"label":"Candle matrix aligned",
             "state":"READY" if row.get("candle_bias") in (
                 "NEUTRAL","BULLISH" if row["direction"]=="BUY" else "BEARISH"
             ) else "BLOCKED"},
            {"label":"Safety gates clear",
             "state":"BLOCKED" if blockers else "PENDING_RUNTIME"},
        ],
        "next_action":(
            "Resolve blockers; do not act" if blockers else
            "Wait for completed-candle confirmation" if trigger_atr<=0.45 else
            "Monitor; price is not yet near activation"
        ),
    })
    return row


def _opportunity_clusters(rows):
    groups={}
    for row in rows:
        key=(row["direction"],row["setup"].split(" ")[0])
        groups.setdefault(key,[]).append(row)
    output=[]
    for (direction,family),items in groups.items():
        timeframes=sorted({x["timeframe"] for x in items},
                          key=lambda x:list(WINDOWS).index(x) if x in WINDOWS else 99)
        if len(timeframes)<2:continue
        best=max(items,key=lambda x:x["confluence_score"])
        output.append({
            "direction":direction,"family":family,
            "timeframes":timeframes,
            "candidate_ids":[x["id"] for x in items],
            "best_candidate_id":best["id"],
            "score":round(min(100,
                sum(x["confluence_score"] for x in items)/len(items)+
                min(10,(len(timeframes)-1)*3)),1),
            "state":"BLOCKED" if all(x["blockers"] for x in items)
                    else "DEVELOPING",
            "summary":f"{direction} {family.title()} evidence across {'/'.join(timeframes)}",
        })
    output.sort(key=lambda row:-row["score"])
    return output[:8]


def _heatmap(rows,candle_matrix):
    result={}
    for tf in candle_matrix.required_timeframes:
        candidates=[row for row in rows if row["timeframe"]==tf]
        best=max(candidates,key=lambda row:row["confluence_score"],default=None)
        frame=candle_matrix.frames.get(tf,{})
        result[tf]={
            "bias":frame.get("bias","UNAVAILABLE"),
            "candle_score":frame.get("score"),
            "candidate_count":len(candidates),
            "best_direction":best["direction"] if best else None,
            "best_grade":best["grade"] if best else None,
            "best_score":best["confluence_score"] if best else None,
            "state":best["workflow_stage"] if best else "NO_SETUP",
        }
    return result


def scan_trade_radar(df_map, candle_matrix, intelligence=None, fib_fvg=None,
                     smc_price_action=None, ma_rsi=None, max_candidates=16):
    if (
        not isinstance(max_candidates,int) or isinstance(max_candidates,bool)
        or not 1 <= max_candidates <= 100
    ):
        raise ValueError("max_candidates must be an integer between 1 and 100")
    if not isinstance(df_map,dict) or not df_map:
        raise ValueError("df_map must contain supported candle histories")
    validated_frames={}
    for tf,df in df_map.items():
        if tf not in TIMEFRAME_MINUTES:
            raise ValueError(f"Unsupported radar timeframe: {tf}")
        if df is None:
            continue
        normalized=normalize_ohlc(df)
        assert_usable(inspect_quality(normalized,tf))
        validated_frames[tf]=normalized
    if not validated_frames:
        raise ValueError("Radar has no usable candle histories")
    df_map=validated_frames
    try:
        coverage=float(candle_matrix.coverage_pct)
        consensus_score=float(candle_matrix.consensus_score)
    except (AttributeError,TypeError,ValueError) as exc:
        raise ValueError("Candle-matrix metadata is invalid") from exc
    if (
        not math.isfinite(coverage) or not 0 <= coverage <= 100
        or not math.isfinite(consensus_score)
        or not -100 <= consensus_score <= 100
        or getattr(candle_matrix,"consensus_bias",None)
           not in {"BULLISH","BEARISH","NEUTRAL","UNAVAILABLE"}
        or not isinstance(getattr(candle_matrix,"frames",None),dict)
    ):
        raise ValueError("Candle-matrix metadata is invalid")
    output = []
    for tf, df in (df_map or {}).items():
        if df is None or len(df) < 60:
            continue
        close = df["Close"].astype(float)
        high = df["High"].astype(float)
        low = df["Low"].astype(float)
        price = float(close.iloc[-1])
        atr = max(_atr(df), price*1e-6)
        ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
        prior_high = float(high.iloc[-21:-1].max())
        prior_low = float(low.iloc[-21:-1].min())
        matrix_row = candle_matrix.frames.get(tf, {})
        candle_score = float(matrix_row.get("score", 0) or 0)
        candle_bias = matrix_row.get("bias", "NEUTRAL")
        base_blockers = []
        if candle_matrix.coverage_pct < 70:
            base_blockers.append("Incomplete all-timeframe candle coverage")
        if intelligence and getattr(intelligence, "risk_state", "") == "HIGH":
            base_blockers.append("Intelligence risk state is HIGH")

        # Trend pullback toward the 20 EMA.
        distance = abs(price-ema20)/atr
        if ema20 > ema50 and distance <= 0.8:
            readiness = 64 + max(0, 18-distance*18) + max(0, candle_score)/10
            blockers=list(base_blockers)
            if candle_bias == "BEARISH":
                blockers.append(f"{tf} candle structure is bearish")
            output.append(_candidate(
                tf, "EMA20 TREND PULLBACK", "BUY", _clamp(readiness, 0, 96),
                float(high.iloc[-1])+0.08*atr, min(float(low.iloc[-1]), ema50)-0.12*atr,
                prior_high, price, matrix_row,
                ["EMA20 is above EMA50", f"Price is {distance:.2f} ATR from EMA20",
                 "Trigger requires a closed-candle recovery above the current high"], blockers,
            ))
        elif ema20 < ema50 and distance <= 0.8:
            readiness = 64 + max(0, 18-distance*18) + max(0, -candle_score)/10
            blockers=list(base_blockers)
            if candle_bias == "BULLISH":
                blockers.append(f"{tf} candle structure is bullish")
            output.append(_candidate(
                tf, "EMA20 TREND PULLBACK", "SELL", _clamp(readiness, 0, 96),
                float(low.iloc[-1])-0.08*atr, max(float(high.iloc[-1]), ema50)+0.12*atr,
                prior_low, price, matrix_row,
                ["EMA20 is below EMA50", f"Price is {distance:.2f} ATR from EMA20",
                 "Trigger requires a closed-candle loss of the current low"], blockers,
            ))

        # Approaching a 20-bar breakout/breakdown.
        up_distance = max(0.0, prior_high-price)/atr
        down_distance = max(0.0, price-prior_low)/atr
        if up_distance <= 0.65:
            readiness = 67 + (0.65-up_distance)*25 + max(0, candle_score)/12
            local_blockers = list(base_blockers)
            if candle_matrix.consensus_score < -20:
                local_blockers.append("Higher-timeframe candle consensus is bearish")
            output.append(_candidate(
                tf, "20-BAR BREAKOUT WATCH", "BUY", _clamp(readiness, 0, 97),
                prior_high+0.08*atr, min(float(low.iloc[-3:].min()), ema20)-0.1*atr,
                prior_high+2*atr, price, matrix_row,
                [f"Price is {up_distance:.2f} ATR below the 20-bar high",
                 "Wait for closed-candle acceptance above the level",
                 "Volume expansion should confirm the break"], local_blockers,
            ))
        if down_distance <= 0.65:
            readiness = 67 + (0.65-down_distance)*25 + max(0, -candle_score)/12
            local_blockers = list(base_blockers)
            if candle_matrix.consensus_score > 20:
                local_blockers.append("Higher-timeframe candle consensus is bullish")
            output.append(_candidate(
                tf, "20-BAR BREAKDOWN WATCH", "SELL", _clamp(readiness, 0, 97),
                prior_low-0.08*atr, max(float(high.iloc[-3:].max()), ema20)+0.1*atr,
                prior_low-2*atr, price, matrix_row,
                [f"Price is {down_distance:.2f} ATR above the 20-bar low",
                 "Wait for closed-candle acceptance below the level",
                 "Volume expansion should confirm the break"], local_blockers,
            ))

        # Compression: only publish the side favored by the candle matrix.
        mid = close.rolling(20).mean()
        width = (4*close.rolling(20).std()/mid).dropna()
        history = width.iloc[-160:]
        if len(history) >= 40:
            percentile = float((history <= width.iloc[-1]).mean()*100)
            if percentile <= 25:
                side = "BUY" if candle_score > 8 else "SELL" if candle_score < -8 else None
                if side:
                    trigger = prior_high+0.1*atr if side == "BUY" else prior_low-0.1*atr
                    stop = ema20-0.8*atr if side == "BUY" else ema20+0.8*atr
                    target = trigger+2.2*abs(trigger-stop) if side == "BUY" else trigger-2.2*abs(trigger-stop)
                    output.append(_candidate(
                        tf, "VOLATILITY SQUEEZE RADAR", side,
                        _clamp(70+(25-percentile)*0.5+abs(candle_score)/12, 0, 96),
                        trigger, stop, target, price, matrix_row,
                        [f"20-bar volatility is in the {percentile:.0f}th percentile",
                         f"Candle matrix favors {side.lower()} expansion",
                         "No entry until a closed candle breaks and accepts"],
                        base_blockers,
                    ))

    fib_packet = (
        fib_fvg.to_dict() if hasattr(fib_fvg, "to_dict") else (fib_fvg or {})
    )
    for tf,row in (fib_packet.get("timeframes") or {}).items():
        df=(df_map or {}).get(tf)
        if df is None or len(df)<3:
            continue
        current=float(row["current_price"]); atr=max(float(row["atr"]),current*1e-6)
        fib=row.get("fibonacci") or {}
        direction="BUY" if fib.get("impulse_direction")=="UP" else "SELL"
        distance=float(fib.get("distance_to_ote") or 0)
        matrix_row=candle_matrix.frames.get(tf,{})
        if fib.get("qualified_swing") and distance<=1.2*atr:
            trigger=(float(df["High"].iloc[-1])+0.08*atr if direction=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(float(fib["ote_low"])-0.2*atr if direction=="BUY"
                  else float(fib["ote_high"])+0.2*atr)
            target=(float(fib["swing_high"]) if direction=="BUY"
                    else float(fib["swing_low"]))
            output.append(_candidate(
                tf,"FIBONACCI OTE RETRACEMENT",direction,
                _clamp(72+(1.2-distance/atr)*12,0,96),
                trigger,stop,target,current,matrix_row,
                [f"Price is {distance/atr:.2f} ATR from the 61.8%–78.6% OTE zone",
                 f"Last 100-candle impulse is {fib.get('impulse_direction')}",
                 "Closed-candle confirmation is still required"],
                [] if matrix_row.get("bias") in (direction=="BUY" and "BULLISH" or "BEARISH","NEUTRAL")
                else [f"{tf} candle matrix currently opposes the Fib direction"],
            ))
        for zone in row.get("confluence_zones") or []:
            zone_distance=(
                0 if zone["low"]<=current<=zone["high"]
                else min(abs(current-zone["low"]),abs(current-zone["high"]))
            )
            if zone_distance>1.5*atr:
                continue
            side="BUY" if zone["direction"]=="BULLISH" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(float(zone["low"])-0.25*atr if side=="BUY"
                  else float(zone["high"])+0.25*atr)
            target=trigger+(2.5*abs(trigger-stop) if side=="BUY" else -2.5*abs(trigger-stop))
            output.append(_candidate(
                tf,"FIB + FVG CONFLUENCE",side,
                _clamp(78+(1.5-zone_distance/atr)*10,0,98),
                trigger,stop,target,current,matrix_row,
                ["Open fair-value gap overlaps the Fibonacci OTE zone",
                 f"Confluence zone {zone['low']:,.2f}–{zone['high']:,.2f}",
                 "Wait for rejection and a closed-candle trigger"],
                [],
            ))
        nearest=row.get("nearest_actionable_fvg")
        if nearest and nearest.get("inverted") and nearest["distance_from_price"]<=1.2*atr:
            side="BUY" if nearest["inversion_direction"]=="BULLISH" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(nearest["low"]-0.2*atr if side=="BUY"
                  else nearest["high"]+0.2*atr)
            target=trigger+(2.4*abs(trigger-stop) if side=="BUY"
                            else -2.4*abs(trigger-stop))
            output.append(_candidate(
                tf,"INVERSE FVG RECLAIM",side,
                _clamp(68+nearest["quality_score"]*0.25,0,95),
                trigger,stop,target,current,matrix_row,
                [f"Original {nearest['type'].lower()} FVG was closed through",
                 f"Inverse zone {nearest['low']:,.2f}–{nearest['high']:,.2f}",
                 "Wait for a closed-candle reclaim/rejection of the inverse gap"],
                [] if nearest["freshness"]!="OLD" else ["Inverse FVG is old"],
            ))
        for stack in row.get("stacked_fvgs") or []:
            distance=(0 if stack["low"]<=current<=stack["high"]
                      else min(abs(current-stack["low"]),abs(current-stack["high"])))
            if distance>1.5*atr:continue
            side="BUY" if stack["direction"]=="BULLISH" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(stack["low"]-0.25*atr if side=="BUY"
                  else stack["high"]+0.25*atr)
            target=trigger+(2.7*abs(trigger-stop) if side=="BUY"
                            else -2.7*abs(trigger-stop))
            output.append(_candidate(
                tf,"STACKED FVG CONTINUATION",side,
                _clamp(stack["score"],0,97),trigger,stop,target,current,matrix_row,
                [f"{stack['gap_count']} active same-direction FVGs overlap",
                 f"Stack {stack['low']:,.2f}–{stack['high']:,.2f}",
                 "Wait for rejection and renewed displacement"],
                [],
            ))
        for cluster in (row.get("fibonacci_ensemble") or {}).get("clusters") or []:
            if cluster["distance_from_price"]>1.0*atr:continue
            side="BUY" if cluster["side"]=="SUPPORT" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(cluster["price"]-0.6*atr if side=="BUY"
                  else cluster["price"]+0.6*atr)
            target=trigger+(2.3*abs(trigger-stop) if side=="BUY"
                            else -2.3*abs(trigger-stop))
            output.append(_candidate(
                tf,"FIBONACCI LEVEL CLUSTER RETEST",side,
                _clamp(65+cluster["strength"]*7,0,94),
                trigger,stop,target,current,matrix_row,
                [f"{cluster['strength']} Fib levels cluster near {cluster['price']:,.2f}",
                 f"Sources: {', '.join(cluster['sources'])}",
                 "Cluster requires candle rejection; level alone is not an entry"],
                [],
            ))
        # A completed liquidity sweep followed by displacement and an active
        # imbalance creates a delivery-chain watchlist, never an instant entry.
        chain=row.get("delivery_chain") or {}
        latest_displacement=chain.get("latest_displacement") or {}
        pools=row.get("liquidity_pools") or []
        reclaimed=[pool for pool in pools if pool.get("state")=="SWEPT_RECLAIMED"]
        if reclaimed and latest_displacement:
            direction="BUY" if latest_displacement.get("direction")=="BULLISH" else "SELL"
            matching_gap=next((
                gap for gap in row.get("fair_value_gaps") or []
                if gap.get("status")!="FILLED" and not gap.get("inverted") and
                gap.get("type")==latest_displacement.get("direction")
            ),None)
            if matching_gap:
                trigger=(float(df["High"].iloc[-1])+0.08*atr if direction=="BUY"
                         else float(df["Low"].iloc[-1])-0.08*atr)
                stop=(matching_gap["low"]-0.25*atr if direction=="BUY"
                      else matching_gap["high"]+0.25*atr)
                target_pool=next((
                    pool for pool in pools
                    if pool["side"]==("BUY_SIDE" if direction=="BUY" else "SELL_SIDE")
                    and pool["state"]=="RESTING"
                ),None)
                target=(target_pool["price"] if target_pool else
                        trigger+(2.6*abs(trigger-stop) if direction=="BUY"
                                 else -2.6*abs(trigger-stop)))
                output.append(_candidate(
                    tf,"LIQUIDITY SWEEP + DISPLACEMENT",direction,
                    _clamp(76+latest_displacement.get("quality_score",0)*0.12+
                           matching_gap.get("quality_score",0)*0.1,0,98),
                    trigger,stop,target,current,matrix_row,
                    [f"{len(reclaimed)} liquidity pool(s) swept and reclaimed",
                     f"{latest_displacement['direction'].title()} displacement "
                     f"{latest_displacement.get('age_bars')} bars ago",
                     f"Active FVG {matching_gap['low']:,.2f}–{matching_gap['high']:,.2f}",
                     "Wait for a completed-candle continuation trigger"],
                    list(chain.get("conflicts") or []),
                ))
        for nested in row.get("nested_fvgs") or []:
            distance=(0 if nested["outer_low"]<=current<=nested["outer_high"]
                      else min(abs(current-nested["outer_low"]),
                               abs(current-nested["outer_high"])))
            if distance>1.25*atr:continue
            side="BUY" if nested["direction"]=="BULLISH" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(nested["outer_low"]-0.25*atr if side=="BUY"
                  else nested["outer_high"]+0.25*atr)
            target=trigger+(2.5*abs(trigger-stop) if side=="BUY"
                            else -2.5*abs(trigger-stop))
            output.append(_candidate(
                tf,"NESTED FVG REACTION",side,
                _clamp(nested["score"],0,97),trigger,stop,target,current,matrix_row,
                [f"Nested gap {nested['inner_low']:,.2f}–{nested['inner_high']:,.2f}",
                 f"Outer imbalance {nested['outer_low']:,.2f}–{nested['outer_high']:,.2f}",
                 "Nested zones require rejection plus closed-candle displacement"],
                [],
            ))
        active_windows=[
            window for window in (row.get("fibonacci_time_windows") or {}).get("windows",[])
            if window.get("state")=="ACTIVE_WINDOW"
        ]
        if active_windows and float(fib.get("distance_to_ote") or 0)<=1.0*atr:
            side="BUY" if fib.get("impulse_direction")=="UP" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(float(fib["ote_low"])-0.25*atr if side=="BUY"
                  else float(fib["ote_high"])+0.25*atr)
            target=(float(fib["swing_high"]) if side=="BUY" else float(fib["swing_low"]))
            output.append(_candidate(
                tf,"FIBONACCI PRICE + TIME WINDOW",side,
                _clamp(74+len(active_windows)*6,0,94),
                trigger,stop,target,current,matrix_row,
                [f"Price is near OTE during Fib time ratio "
                 f"{'/'.join(str(x['ratio']) for x in active_windows)}",
                 "Time symmetry is context, not a standalone signal",
                 "Activation still requires completed-candle confirmation"],
                [],
            ))

    smc_packet=(
        smc_price_action.to_dict() if hasattr(smc_price_action,"to_dict")
        else (smc_price_action or {})
    )
    for tf,row in (smc_packet.get("timeframes") or {}).items():
        df=(df_map or {}).get(tf)
        if df is None or len(df)<3:continue
        current=float(row["current_price"]);atr=max(float(row["atr"]),current*1e-6)
        matrix_row=candle_matrix.frames.get(tf,{})
        event=row.get("latest_structure_event") or {}
        block=row.get("nearest_actionable_block")
        if block and block.get("distance_atr",99)<=1.15:
            side="BUY" if block["direction"]=="BULLISH" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(float(block["wick_low"])-0.15*atr if side=="BUY"
                  else float(block["wick_high"])+0.15*atr)
            structure=row.get("structure") or {}
            target_ref=((structure.get("last_swing_high") or {}).get("price")
                        if side=="BUY" else
                        (structure.get("last_swing_low") or {}).get("price"))
            target=(float(target_ref) if target_ref and (
                    (side=="BUY" and float(target_ref)>trigger) or
                    (side=="SELL" and float(target_ref)<trigger))
                    else trigger+(2.6*abs(trigger-stop) if side=="BUY"
                                  else -2.6*abs(trigger-stop)))
            family=("BREAKER BLOCK RETEST" if block["type"]=="BREAKER_BLOCK"
                    else f"{event.get('type','STRUCTURE')} ORDER BLOCK RETEST")
            blockers=[]
            if row["price_action"]["direction"] not in ("NEUTRAL",block["direction"]):
                blockers.append("Latest price-action candle opposes the block")
            output.append(_candidate(
                tf,family,side,
                _clamp(66+block["quality_score"]*0.22+
                       max(0,1.15-block["distance_atr"])*10+
                       (7 if event.get("type")=="CHOCH" else 0),0,98),
                trigger,stop,target,current,matrix_row,
                [f"{block['type'].replace('_',' ').title()} "
                 f"{block['body_low']:,.2f}–{block['body_high']:,.2f}",
                 f"{event.get('type','Structure')} {event.get('direction','')} "
                 f"at {event.get('broken_level','—')}",
                 f"Block is {block['distance_atr']:.2f} ATR from price",
                 "Wait for rejection and a completed-candle trigger"],
                blockers,
            ))
        pa=row.get("price_action") or {}
        structure=(row.get("structure") or {}).get("trend")
        if pa.get("regime")=="COMPRESSION" and (
                pa.get("inside_bar") or pa.get("nr7") or pa.get("inside_bar_run")):
            side=("BUY" if structure=="BULLISH" else
                  "SELL" if structure=="BEARISH" else None)
            if side:
                trigger=(float(pa["trigger_high"])+0.08*atr if side=="BUY"
                         else float(pa["trigger_low"])-0.08*atr)
                stop=(float(pa["trigger_low"])-0.15*atr if side=="BUY"
                      else float(pa["trigger_high"])+0.15*atr)
                target=trigger+(2.4*abs(trigger-stop) if side=="BUY"
                                else -2.4*abs(trigger-stop))
                output.append(_candidate(
                    tf,"PRICE ACTION COMPRESSION BREAK",side,
                    _clamp(70+(8 if pa.get("nr7") else 0)+
                           min(10,pa.get("inside_bar_run",0)*3),0,94),
                    trigger,stop,target,current,matrix_row,
                    [f"{'NR7' if pa.get('nr7') else 'Inside-bar'} compression",
                     f"Confirmed structure is {structure.lower()}",
                     "Require a completed close outside the mother-bar range"],
                    [],
                ))
        rejection=pa.get("rejection")
        if rejection in ("LOWER_WICK_REJECTION","UPPER_WICK_REJECTION"):
            side="BUY" if rejection=="LOWER_WICK_REJECTION" else "SELL"
            matching=(structure=="BULLISH" and side=="BUY") or (
                      structure=="BEARISH" and side=="SELL")
            if matching and pa.get("body_atr",0)>=0.15:
                trigger=(float(pa["trigger_high"])+0.06*atr if side=="BUY"
                         else float(pa["trigger_low"])-0.06*atr)
                stop=(float(pa["trigger_low"])-0.12*atr if side=="BUY"
                      else float(pa["trigger_high"])+0.12*atr)
                target=trigger+(2.2*abs(trigger-stop) if side=="BUY"
                                else -2.2*abs(trigger-stop))
                output.append(_candidate(
                    tf,"STRUCTURE-ALIGNED REJECTION",side,
                    _clamp(68+pa.get("body_atr",0)*8+
                           abs(float(matrix_row.get("score",0) or 0))/15,0,92),
                    trigger,stop,target,current,matrix_row,
                    [rejection.replace("_"," ").title(),
                     f"Confirmed swing structure is {structure.lower()}",
                     "Confirmation requires a completed break of the rejection candle"],
                    [],
                ))

    ma_rsi_packet=(
        ma_rsi.to_dict() if hasattr(ma_rsi,"to_dict") else (ma_rsi or {})
    )
    for tf,row in (ma_rsi_packet.get("timeframes") or {}).items():
        df=(df_map or {}).get(tf)
        if df is None or len(df)<3:continue
        current=float(row["current_price"]);atr=max(float(row["atr"]),current*1e-6)
        ma=row.get("moving_averages") or {};rsi=row.get("rsi") or {}
        matrix_row=candle_matrix.frames.get(tf,{})
        state=ma.get("state","MIXED")
        distance=abs(float(ma.get("ema_21_distance_atr") or 99))
        if state in ("BULLISH_STACK","BEARISH_STACK") and distance<=0.85:
            side="BUY" if state=="BULLISH_STACK" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.07*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.07*atr)
            ema50=float((ma.get("values") or {}).get("ema_50",current))
            stop=(min(float(df["Low"].iloc[-1]),ema50)-0.18*atr if side=="BUY"
                  else max(float(df["High"].iloc[-1]),ema50)+0.18*atr)
            target=trigger+(2.5*abs(trigger-stop) if side=="BUY"
                            else -2.5*abs(trigger-stop))
            blockers=[]
            if side=="BUY" and float(rsi.get("rsi_14",50))>=75:
                blockers.append("RSI is extended above 75")
            if side=="SELL" and float(rsi.get("rsi_14",50))<=25:
                blockers.append("RSI is extended below 25")
            if row.get("conflict"):blockers.append("Moving averages and RSI conflict")
            output.append(_candidate(
                tf,"MA RIBBON PULLBACK",side,
                _clamp(70+(0.85-distance)*15+
                       row.get("confluence_score",0)*0.15,0,97),
                trigger,stop,target,current,matrix_row,
                [f"{state.replace('_',' ').title()}",
                 f"Price is {distance:.2f} ATR from EMA21",
                 f"RSI14 {rsi.get('rsi_14')} · {rsi.get('regime')}",
                 "Wait for a completed-candle rejection from the ribbon"],
                blockers,
            ))
        if ma.get("compression") and rsi.get("alignment") in ("BULLISH","BEARISH"):
            side="BUY" if rsi["alignment"]=="BULLISH" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.08*atr)
            stop=(float(df["Low"].iloc[-3:].min())-0.15*atr if side=="BUY"
                  else float(df["High"].iloc[-3:].max())+0.15*atr)
            target=trigger+(2.6*abs(trigger-stop) if side=="BUY"
                            else -2.6*abs(trigger-stop))
            output.append(_candidate(
                tf,"MA COMPRESSION EXPANSION",side,
                _clamp(72+(0.35-float(ma.get("ribbon_width_atr",.35)))*30+
                       abs(float(rsi.get("rsi_14",50))-50)*0.35,0,95),
                trigger,stop,target,current,matrix_row,
                [f"EMA 8/13/21/34 ribbon width is "
                 f"{ma.get('ribbon_width_atr')} ATR",
                 f"RSI 7/14/21 alignment is {rsi.get('alignment').lower()}",
                 "Activation requires a completed range-expansion close"],
                [],
            ))
        divergence=next((d for d in rsi.get("divergences") or []
                         if d.get("age_bars",99)<=15),None)
        if divergence:
            side="BUY" if divergence["direction"]=="BULLISH" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.06*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.06*atr)
            stop=(float(df["Low"].iloc[-5:].min())-0.16*atr if side=="BUY"
                  else float(df["High"].iloc[-5:].max())+0.16*atr)
            target=trigger+(2.3*abs(trigger-stop) if side=="BUY"
                            else -2.3*abs(trigger-stop))
            blockers=[]
            if (side=="BUY" and state=="BEARISH_STACK") or (
                    side=="SELL" and state=="BULLISH_STACK"):
                blockers.append("Divergence opposes the full EMA stack")
            output.append(_candidate(
                tf,f"RSI {divergence['type']} DIVERGENCE",side,
                _clamp(65+divergence["strength"]*0.25-
                       divergence["age_bars"]*0.8,0,93),
                trigger,stop,target,current,matrix_row,
                [f"Price {divergence['price_left']:,.2f} → "
                 f"{divergence['price_right']:,.2f}",
                 f"RSI {divergence['rsi_left']:.1f} → "
                 f"{divergence['rsi_right']:.1f}",
                 "Divergence requires price-structure confirmation"],
                blockers,
            ))
        centre=rsi.get("centreline_event")
        if centre and ((centre=="BULLISH_50_RECLAIM" and
                        float(ma.get("ema21_slope_atr_per_bar",0))>0) or
                       (centre=="BEARISH_50_LOSS" and
                        float(ma.get("ema21_slope_atr_per_bar",0))<0)):
            side="BUY" if centre=="BULLISH_50_RECLAIM" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.06*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.06*atr)
            stop=(float(df["Low"].iloc[-2:].min())-0.18*atr if side=="BUY"
                  else float(df["High"].iloc[-2:].max())+0.18*atr)
            target=trigger+(2.2*abs(trigger-stop) if side=="BUY"
                            else -2.2*abs(trigger-stop))
            output.append(_candidate(
                tf,"RSI 50 MOMENTUM SHIFT",side,
                _clamp(72+abs(float(rsi.get("slope_per_bar",0)))*2,0,92),
                trigger,stop,target,current,matrix_row,
                [centre.replace("_"," ").title(),
                 f"EMA21 slope confirms {side.lower()} momentum",
                 "Wait for completed-candle continuation beyond the trigger"],
                [],
            ))
        macd=row.get("macd") or {};adx=row.get("dmi_adx") or {}
        macd_cross=macd.get("latest_cross") or {}
        if (macd_cross and macd_cross.get("age_bars",99)<=6 and
                adx.get("strength") in ("TRENDING","STRONG","EXTREME") and
                adx.get("direction")==macd_cross.get("direction")):
            side="BUY" if macd_cross["direction"]=="BULLISH" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.06*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.06*atr)
            stop=(float(df["Low"].iloc[-3:].min())-0.18*atr if side=="BUY"
                  else float(df["High"].iloc[-3:].max())+0.18*atr)
            target=trigger+(2.5*abs(trigger-stop) if side=="BUY"
                            else -2.5*abs(trigger-stop))
            output.append(_candidate(
                tf,"MACD + ADX MOMENTUM CROSS",side,
                _clamp(70+float(adx.get("adx_14",0))*0.35-
                       macd_cross["age_bars"],0,95),
                trigger,stop,target,current,matrix_row,
                [f"MACD {macd_cross['direction'].lower()} cross "
                 f"{macd_cross['age_bars']} bars ago",
                 f"ADX {adx.get('adx_14')} · {adx.get('strength')}",
                 f"DMI direction is {adx.get('direction','').lower()}",
                 "Wait for completed-candle continuation"],
                [],
            ))
        volatility=row.get("volatility_bands") or {}
        if volatility.get("squeeze_on") or volatility.get("squeeze_release"):
            direction=(row.get("bias") if row.get("bias") in ("BULLISH","BEARISH")
                       else rsi.get("alignment"))
            if direction in ("BULLISH","BEARISH"):
                side="BUY" if direction=="BULLISH" else "SELL"
                trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                         else float(df["Low"].iloc[-1])-0.08*atr)
                stop=(float(df["Low"].iloc[-5:].min())-0.15*atr if side=="BUY"
                      else float(df["High"].iloc[-5:].max())+0.15*atr)
                target=trigger+(2.7*abs(trigger-stop) if side=="BUY"
                                else -2.7*abs(trigger-stop))
                family=("BB/KC SQUEEZE RELEASE" if volatility.get("squeeze_release")
                        else "BB/KC SQUEEZE WATCH")
                output.append(_candidate(
                    tf,family,side,
                    _clamp(72+(25-float(volatility.get("band_width_percentile",25)))*0.35+
                           (8 if volatility.get("squeeze_release") else 0),0,96),
                    trigger,stop,target,current,matrix_row,
                    [f"Band width percentile "
                     f"{volatility.get('band_width_percentile')}%",
                     f"ATR percentile {volatility.get('atr_percentile')}%",
                     f"Momentum packet favors {side.lower()}",
                     "Require a completed close outside compression"],
                    [] if not row.get("conflict") else
                    ["Momentum indicators contain directional conflict"],
                ))
        weighted=row.get("volume_weighted_averages") or {}
        vwap_event=weighted.get("session_vwap_event")
        if weighted.get("session_vwap_applicable",True) and vwap_event and (
                (vwap_event=="BULLISH_RECLAIM" and weighted.get("hma_state")=="BULLISH") or
                (vwap_event=="BEARISH_LOSS" and weighted.get("hma_state")=="BEARISH")):
            side="BUY" if vwap_event=="BULLISH_RECLAIM" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.05*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.05*atr)
            vwap=float(weighted.get("session_vwap",current))
            stop=(min(float(df["Low"].iloc[-1]),vwap)-0.16*atr if side=="BUY"
                  else max(float(df["High"].iloc[-1]),vwap)+0.16*atr)
            target=trigger+(2.3*abs(trigger-stop) if side=="BUY"
                            else -2.3*abs(trigger-stop))
            output.append(_candidate(
                tf,"SESSION VWAP MOMENTUM SHIFT",side,
                _clamp(74+abs(float(weighted.get("session_vwap_distance_atr",0)))*5,
                       0,93),
                trigger,stop,target,current,matrix_row,
                [vwap_event.replace("_"," ").title(),
                 f"HMA21/HMA55 state is {weighted.get('hma_state','').lower()}",
                 f"Session VWAP {vwap:,.2f}",
                 "VWAP event requires completed-candle follow-through"],
                [],
            ))
        stoch=rsi.get("stochastic_rsi") or {}
        if stoch.get("cross_event") and stoch.get("zone") in ("OVERBOUGHT","OVERSOLD"):
            side="BUY" if stoch["cross_event"]=="BULLISH_CROSS" else "SELL"
            trigger=(float(df["High"].iloc[-1])+0.05*atr if side=="BUY"
                     else float(df["Low"].iloc[-1])-0.05*atr)
            stop=(float(df["Low"].iloc[-2:].min())-0.14*atr if side=="BUY"
                  else float(df["High"].iloc[-2:].max())+0.14*atr)
            target=trigger+(2.1*abs(trigger-stop) if side=="BUY"
                            else -2.1*abs(trigger-stop))
            blockers=[]
            if (side=="BUY" and state=="BEARISH_STACK") or (
                    side=="SELL" and state=="BULLISH_STACK"):
                blockers.append("Stochastic RSI turn opposes the full EMA stack")
            output.append(_candidate(
                tf,"STOCHASTIC RSI RE-ENTRY",side,
                _clamp(68+abs(float(stoch.get("k",50))-float(stoch.get("d",50))),
                       0,90),
                trigger,stop,target,current,matrix_row,
                [f"{stoch.get('cross_event','').replace('_',' ').title()}",
                 f"Stochastic RSI K {stoch.get('k')} · D {stoch.get('d')}",
                 f"Source zone is {stoch.get('zone','').lower()}",
                 "Price confirmation remains mandatory"],
                blockers,
            ))

    for zone in fib_packet.get("mtf_confluence_zones") or []:
        if zone.get("conflict") or zone.get("direction")=="MIXED":
            continue
        candidate_tfs=[tf for tf in zone.get("timeframes",[]) if tf in (df_map or {})]
        if not candidate_tfs:continue
        tf=max(candidate_tfs,key=lambda item:{
            "M1":1,"M5":2,"M15":3,"M30":4,"H1":5,"H4":6,"D1":7,"W1":8
        }.get(item,0))
        df=df_map[tf];current=float(df["Close"].iloc[-1])
        atr=max(float((fib_packet["timeframes"].get(tf) or {}).get("atr") or 0),
                current*1e-6)
        distance=(0 if zone["low"]<=current<=zone["high"]
                  else min(abs(current-zone["low"]),abs(current-zone["high"])))
        if distance>1.5*atr:continue
        side="BUY" if zone["direction"]=="BULLISH" else "SELL"
        trigger=(float(df["High"].iloc[-1])+0.08*atr if side=="BUY"
                 else float(df["Low"].iloc[-1])-0.08*atr)
        stop=(zone["low"]-0.3*atr if side=="BUY" else zone["high"]+0.3*atr)
        target=trigger+(2.8*abs(trigger-stop) if side=="BUY"
                        else -2.8*abs(trigger-stop))
        output.append(_candidate(
            tf,"MULTI-TIMEFRAME FIB/FVG CLUSTER",side,
            _clamp(zone["score"],0,98),trigger,stop,target,current,
            candle_matrix.frames.get(tf,{}),
            [f"{' + '.join(zone['components'])} overlap across {'/'.join(zone['timeframes'])}",
             f"Cluster {zone['low']:,.2f}–{zone['high']:,.2f}",
             "Higher-timeframe cluster still requires a closed-candle trigger"],
            [],
        ))

    output=[
        _enrich_candidate(row,df_map[row["timeframe"]])
        for row in output
        if isinstance(row,dict)
        and row["timeframe"] in (df_map or {})
        and _has_price_variation(df_map[row["timeframe"]])
    ]
    deduplicated={}
    for row in output:
        prior=deduplicated.get(row["id"])
        if prior is None or row["confluence_score"]>prior["confluence_score"]:
            deduplicated[row["id"]]=row
    output=list(deduplicated.values())
    output.sort(key=lambda row: (
        bool(row["blockers"]), -row["confluence_score"], -row["readiness"],
        -abs(float(row.get("candle_score") or 0)),
    ))
    output = output[:max_candidates]
    clusters=_opportunity_clusters(output)
    heatmap=_heatmap(output,candle_matrix)
    return RadarPacket(
        datetime.now(timezone.utc).isoformat(), candle_matrix.consensus_bias,
        candle_matrix.coverage_pct, len(output), output, clusters, heatmap,
        "Radar items are pre-confirmation watchlist setups, not trade signals.",
    )


def save_radar(packet, path="data/latest_radar.json"):
    atomic_json_write(path,packet.to_dict())