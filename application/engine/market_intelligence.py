"""Bitcoin multi-layer intelligence synthesis.

Produces explanation-first analysis from MT5 OHLCV, filtered technical evidence,
and optional public market context. It is advisory: it does not place orders,
change broker-native sizing, or require any external source to be online.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from runtime_utils import atomic_json_write
from statistics import median
import math
import numpy as np
import pandas as pd

UTC=timezone.utc


def _num(x):
    try:
        v=float(x); return v if math.isfinite(v) else None
    except (TypeError,ValueError): return None

def _clamp(x,lo,hi):
    value = _num(x)
    return max(lo, min(hi, value)) if value is not None else 0.0
def _med(xs):
    vals=[_num(x) for x in xs]; vals=[x for x in vals if x is not None]
    return median(vals) if vals else None

@dataclass
class IntelligencePacket:
    generated_utc: str
    bias: str
    confidence: float
    psychology: str
    risk_state: str
    data_quality: float
    technical_score: float
    pattern_score: float
    derivatives_score: float
    microstructure_score: float
    options_score: float | None
    composite_score: float
    agreement_score: float
    market_regime: str
    decision_state: str
    advisory_risk_multiplier: float
    recommended_posture: str
    public_sources: str
    reference_price: float | None
    broker_deviation_bps: float | None
    cross_venue_dispersion_bps: float | None
    spot_perp_spread_bps: float | None
    funding_rate_8h: float | None
    oi_change_pct_24h: float | None
    perp_basis_bps: float | None
    book_imbalance: float | None
    taker_buy_sell_ratio: float | None
    options_regime: str
    options_metrics: dict
    layer_quality: dict
    missing_inputs: list[str]
    scenarios: list[dict]
    mt5_timeframes: dict
    reasons: list[str]
    warnings: list[str]
    invalidation: list[str]

    def to_dict(self): return asdict(self)


def _timeframe_metrics(df):
    if df is None or len(df)<30:return None
    try:
        values = df[["Open", "High", "Low", "Close"]].astype(float)
    except (KeyError, TypeError, ValueError):
        return None
    array = values.to_numpy()
    if (
        not np.isfinite(array).all() or (array <= 0).any()
        or (values["High"] < values[["Open", "Close"]].max(axis=1)).any()
        or (values["Low"] > values[["Open", "Close"]].min(axis=1)).any()
    ):
        return None
    c=values["Close"]; h=values["High"]; l=values["Low"]
    ret=c.pct_change(); ema20=c.ewm(span=20,adjust=False).mean(); ema50=c.ewm(span=50,adjust=False).mean()
    tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1)
    atr=float(tr.rolling(14).mean().iloc[-1]); price=float(c.iloc[-1])
    rv=ret.rolling(20).std(); hist=rv.dropna().iloc[-200:]
    vol_pct=float((hist<=rv.iloc[-1]).mean()*100) if len(hist)>=20 and pd.notna(rv.iloc[-1]) else None
    vol = pd.to_numeric(
        df.get("Volume", pd.Series(0, index=df.index)), errors="coerce"
    )
    if not np.isfinite(vol.to_numpy()).all() or (vol < 0).any():
        vol = pd.Series(0.0, index=df.index)
    vm=float(vol.iloc[-50:-1].mean()) if len(vol)>=50 else float(vol.iloc[:-1].mean())
    vs=float(vol.iloc[-50:-1].std()) if len(vol)>=50 else float(vol.iloc[:-1].std())
    vz=(float(vol.iloc[-1])-vm)/vs if vs>0 else None
    gap=(float(ema20.iloc[-1])/float(ema50.iloc[-1])-1)*10000 if ema50.iloc[-1] else 0
    score=_clamp(gap/8,-35,35)
    r5=(float(c.iloc[-1]/c.iloc[-6]-1)*100) if len(c)>=6 else 0
    r20=(float(c.iloc[-1]/c.iloc[-21]-1)*100) if len(c)>=21 else 0
    score += _clamp(r5*6,-20,20)+_clamp(r20*2,-20,20)
    return {"price":round(price,2),"return_5_pct":round(r5,3),"return_20_pct":round(r20,3),
            "ema20_50_gap_bps":round(gap,2),"atr_pct":round(atr/price*100,3) if price else None,
            "volatility_percentile":round(vol_pct,1) if vol_pct is not None else None,
            "volume_z":round(vz,2) if vz is not None else None,"score":round(_clamp(score,-100,100),2)}


def _sign(value, threshold=12):
    return 1 if value >= threshold else -1 if value <= -threshold else 0


def _options_layer(context, price, reasons, warnings):
    """Score verified options context without pretending it is a price forecast."""
    if context is None:
        return None, "UNAVAILABLE", {}, 0.0
    metrics = {
        "atm_iv_30d_pct": _num(getattr(context, "atm_iv_30d_pct", None)),
        "iv_rank_1y_pct": _num(getattr(context, "iv_rank_1y_pct", None)),
        "put_call_oi_ratio": _num(getattr(context, "put_call_oi_ratio", None)),
        "skew_25d_pct": _num(getattr(context, "skew_25d_pct", None)),
        "front_expiry_oi_pct": _num(getattr(context, "front_expiry_oi_pct", None)),
        "max_pain": _num(getattr(context, "max_pain", None)),
        "source": str(getattr(context, "source", "") or ""),
    }
    present = [metrics[key] for key in (
        "atm_iv_30d_pct", "iv_rank_1y_pct", "put_call_oi_ratio",
        "skew_25d_pct", "front_expiry_oi_pct",
    ) if metrics[key] is not None]
    quality = len(present) / 5 * 100
    if not present:
        return None, "UNAVAILABLE", metrics, 0.0

    score = 0.0
    skew = metrics["skew_25d_pct"]
    put_call = metrics["put_call_oi_ratio"]
    iv_rank = metrics["iv_rank_1y_pct"]
    expiry = metrics["front_expiry_oi_pct"]
    max_pain = metrics["max_pain"]
    if skew is not None:
        score += _clamp(-skew * 4, -35, 35)
    if put_call is not None:
        score += _clamp((1.0 - put_call) * 35, -25, 25)
    if max_pain and price and abs(max_pain / price - 1) <= 0.08:
        score += _clamp((max_pain / price - 1) * 120, -10, 10)

    regime = "OPTIONS_BALANCED"
    if iv_rank is not None and iv_rank >= 80:
        regime = "HIGH_VOL_EVENT"
        warnings.append(f"Options IV rank is elevated at {iv_rank:.0f}%")
    if skew is not None and skew >= 5 and (put_call is None or put_call >= 1.1):
        regime = "DOWNSIDE_HEDGING"
        reasons.append("Options skew and put demand show downside hedging pressure")
    elif skew is not None and skew <= -3 and (put_call is None or put_call <= 0.8):
        regime = "CALL_SPECULATION"
        reasons.append("Options skew and call demand show upside speculation")
    if expiry is not None and expiry >= 35:
        warnings.append(f"{expiry:.0f}% of options OI is concentrated in the front expiry")
    return _clamp(score, -100, 100), regime, metrics, quality


def _scenario_plan(bias, regime, risk, technical, micro, reference):
    px = f" near {reference:,.0f}" if reference else ""
    primary_direction = "LONG" if bias == "BULLISH" else "SHORT" if bias == "BEARISH" else "WAIT"
    opposite = "SHORT" if primary_direction == "LONG" else "LONG"
    return [
        {
            "name": "PRIMARY",
            "direction": primary_direction,
            "conditions": (
                f"{regime.replace('_', ' ').title()} persists; higher-timeframe structure "
                f"and confirmed flow remain aligned{px}"
            ),
            "invalidation": "Higher-timeframe alignment reverses or acceptance fails after the next retest",
        },
        {
            "name": "ALTERNATE",
            "direction": opposite if primary_direction != "WAIT" else "WAIT",
            "conditions": "Composite evidence crosses neutral while book/taker pressure confirms the reversal",
            "invalidation": "The original structure is reclaimed and flow pressure fades",
        },
        {
            "name": "TAIL_RISK",
            "direction": "DEFENSIVE",
            "conditions": (
                "Venue dispersion, volatility, or leveraged crowding accelerates"
                if risk != "HIGH" else
                "Current high-risk conditions persist or worsen"
            ),
            "invalidation": "Dispersion normalizes, volatility contracts, and independent evidence realigns",
        },
    ]


def build_intelligence(*,tick,df_map,filtered,public_snapshot,btc_context=None,
                       options_context=None):
    reasons=[]; warnings=[]; invalid=[]
    weights={"M1":0.4,"M5":0.7,"M15":1.0,"H1":1.5,"H4":2.0,"D1":2.5}
    tfm={}; weighted=[]
    for tf,df in (df_map or {}).items():
        m=_timeframe_metrics(df)
        if m:tfm[tf]=m; weighted.append((m["score"],weights.get(tf,1.0)))
    technical=sum(v*w for v,w in weighted)/sum(w for _,w in weighted) if weighted else 0.0
    if technical>=25:reasons.append("MT5 multi-timeframe trend and momentum lean bullish")
    elif technical<=-25:reasons.append("MT5 multi-timeframe trend and momentum lean bearish")
    else:reasons.append("MT5 timeframes are mixed or lack strong directional separation")

    bull=sell=0.0; groups=set()
    for ps in (filtered or {}).values():
        for p in ps:
            confidence = _num(getattr(p, "confidence", None))
            if confidence is None or not 0 <= confidence <= 100:
                continue
            strength=confidence/100
            if getattr(p,"signal","")=="BUY":bull+=strength
            elif getattr(p,"signal","")=="SELL":sell+=strength
            groups.add(getattr(getattr(p,"ptype",None),"value","OTHER"))
    pattern=(bull-sell)/max(bull+sell,1e-9)*100 if bull+sell else 0.0
    if abs(pattern)>=20:reasons.append(f"Filtered pattern breadth favors {'buyers' if pattern>0 else 'sellers'}")

    feeds=(public_snapshot or {}).get("feeds",{})
    online=[x for x in feeds.values() if x.get("status")=="ONLINE" and x.get("data")]
    total=max(1,len(feeds)); online_ratio=len(online)/total
    kinds={x["data"].get("kind") for x in online}
    diversity=(1 if any(k in ("spot","spot+perp") for k in kinds) else 0)+(1 if any(k in ("perp","spot+perp") for k in kinds) else 0)
    data_quality=_clamp(online_ratio*70+diversity*15,0,100)

    prices=[_num(x["data"].get("price")) for x in online]; prices=[x for x in prices if x]
    ref=_num((public_snapshot or {}).get("reference_price"))
    sane=[x for x in prices if ref and abs(x/ref-1)<=0.03] if ref else prices
    dispersion=(max(sane)-min(sane))/median(sane)*10000 if len(sane)>=2 else None
    spot=[_num(x["data"].get("price")) for x in online if x["data"].get("kind") in ("spot","spot+perp")]
    perp=[_num(x["data"].get("mark") or x["data"].get("price")) for x in online if x["data"].get("kind") in ("perp","spot+perp")]
    spot=[x for x in spot if x]; perp=[x for x in perp if x]
    sp_spread=(median(perp)/median(spot)-1)*10000 if spot and perp else None
    books=[_num(x["data"].get("book_imbalance")) for x in online]; book=_med(books)
    takers=[_num(x["data"].get("taker_buy_sell_ratio")) for x in online]; taker=_med(takers)
    changes=[_num(x["data"].get("change_24h_pct")) for x in online]; change24=_med(changes)

    funding=_num(getattr(btc_context,"funding_rate_8h",None)) if btc_context else _num((public_snapshot or {}).get("median_funding_rate_8h"))
    oi_change=_num(getattr(btc_context,"oi_change_pct_24h",None)) if btc_context else None
    basis=_num(getattr(btc_context,"perp_basis_bps",None)) if btc_context else _num((public_snapshot or {}).get("median_perp_basis_bps"))

    micro=0.0
    if book is not None:
        micro+=_clamp(book*80,-30,30)
        if abs(book)>=0.15:reasons.append(f"Cross-venue book imbalance favors {'bids' if book>0 else 'asks'}")
    if taker is not None and taker>0:
        micro+=_clamp(math.log(taker)*30,-25,25)
        if taker>=1.15 or taker<=0.87:reasons.append(f"Taker flow ratio is {taker:.2f}")
    micro=_clamp(micro,-100,100)

    deriv=0.0
    if change24 is not None and oi_change is not None:
        if change24>1 and oi_change>1:deriv+=18
        elif change24<-1 and oi_change>1:deriv-=18
        elif change24>1 and oi_change<-1:deriv+=7; warnings.append("Price rise is partly position closing; short-covering risk")
        elif change24<-1 and oi_change<-1:deriv-=7; warnings.append("Price decline includes leverage clearing; exhaustion may follow")
    if funding is not None:
        deriv+=_clamp(-funding/0.0005*12,-20,20)
        if funding>=0.0005:warnings.append("Positive funding indicates crowded leveraged longs")
        elif funding<=-0.0005:warnings.append("Negative funding indicates crowded leveraged shorts")
    if basis is not None:
        deriv+=_clamp(-basis/40*10,-12,12)
    deriv=_clamp(deriv,-100,100)

    current_price = _num((tick or {}).get("bid")) or ref
    options, options_regime, options_metrics, options_quality = _options_layer(
        options_context, current_price, reasons, warnings
    )

    psychology="BALANCED"
    if change24 is not None and oi_change is not None and funding is not None:
        if change24>=3 and oi_change>=3 and funding>=0.0005:psychology="LEVERAGED_FOMO"
        elif change24<=-3 and oi_change>=3 and funding<=-0.0005:psychology="LEVERAGED_PANIC"
        elif change24>=2 and oi_change<=-2:psychology="SHORT_COVERING"
        elif change24<=-2 and oi_change<=-2:psychology="LONG_LIQUIDATION"
    if psychology=="BALANCED" and sp_spread is not None:
        if sp_spread<=-8 and technical>15:psychology="SPOT_LED_ACCUMULATION"
        elif sp_spread>=15 and technical>15:psychology="PERP_LED_SPECULATION"
    if psychology!="BALANCED":reasons.append("Psychology regime: "+psychology.replace("_"," ").title())

    base_layers = [
        ("technical", technical, 0.38),
        ("patterns", pattern, 0.27),
        ("derivatives", deriv, 0.20),
        ("microstructure", micro, 0.15),
    ]
    if options is None:
        composite = sum(value * weight for _, value, weight in base_layers)
    else:
        composite = sum(value * weight * 0.90 for _, value, weight in base_layers) + options * 0.10
    active_values = [value for _, value, _ in base_layers]
    if options is not None:
        active_values.append(options)
    directional = [_sign(value) for value in active_values if _sign(value)]
    if directional:
        agreement = abs(sum(directional)) / len(directional) * 100
    else:
        agreement = 0.0
    confidence=_clamp(abs(composite)*0.65+data_quality*0.20+agreement*0.15,0,100)
    bias="BULLISH" if composite>=18 else "BEARISH" if composite<=-18 else "NEUTRAL"

    atrs=[m.get("atr_pct") for m in tfm.values() if m.get("atr_pct") is not None]
    max_atr=max(atrs) if atrs else 0
    risk="NORMAL"
    if data_quality<25:warnings.append("Most public sources are unavailable; analysis is primarily MT5")
    if dispersion is not None and dispersion>35:warnings.append(f"Cross-venue dispersion is elevated at {dispersion:.1f} bps")
    if max_atr>2.5:warnings.append("MT5 ATR indicates extreme volatility")
    if psychology in {"LEVERAGED_FOMO","LEVERAGED_PANIC","LONG_LIQUIDATION"} or max_atr>2.5 or (dispersion or 0)>50:risk="HIGH"
    elif warnings:risk="ELEVATED"
    if options_regime == "HIGH_VOL_EVENT" and risk == "NORMAL":
        risk = "ELEVATED"

    vol_percentiles=[m.get("volatility_percentile") for m in tfm.values()
                     if m.get("volatility_percentile") is not None]
    median_vol=_med(vol_percentiles)
    if not tfm: market_regime="DATA_LIMITED"
    elif max_atr>2.5 or (median_vol is not None and median_vol>=80): market_regime="VOLATILITY_EXPANSION"
    elif median_vol is not None and median_vol<=20 and abs(technical)<20: market_regime="COMPRESSION"
    elif technical>=25: market_regime="TREND_ADVANCE"
    elif technical<=-25: market_regime="TREND_DECLINE"
    else: market_regime="TRANSITION"

    signs=set(directional)
    conflict=1 in signs and -1 in signs and agreement<60
    if conflict:
        warnings.append("Independent evidence layers conflict; reduce conviction")
    if risk=="HIGH": decision_state="RISK_OFF"
    elif conflict or bias=="NEUTRAL": decision_state="WAIT"
    elif bias=="BULLISH": decision_state="SELECTIVE_LONG"
    else: decision_state="SELECTIVE_SHORT"

    if risk=="HIGH": risk_multiplier=0.25
    elif risk=="ELEVATED": risk_multiplier=0.50
    elif confidence>=70 and agreement>=60: risk_multiplier=1.00
    else: risk_multiplier=0.75
    if data_quality<25: risk_multiplier=min(risk_multiplier,0.50)
    if conflict: risk_multiplier=min(risk_multiplier,0.50)

    if bias=="BULLISH" and confidence>=60 and risk!="HIGH":posture="Favor only confirmed long setups; do not chase extension"
    elif bias=="BEARISH" and confidence>=60 and risk!="HIGH":posture="Favor only confirmed short setups; avoid selling after liquidation exhaustion"
    elif risk=="HIGH":posture="Defensive: reduce risk, wait for acceptance/retest, and avoid market chasing"
    else:posture="Wait for stronger alignment; treat directional signals selectively"

    invalid.append("Bias weakens if higher-timeframe EMA alignment reverses")
    if book is not None:invalid.append("Microstructure confirmation fails if book/taker imbalance flips")
    if oi_change is not None:invalid.append("Derivatives thesis changes if OI direction reverses")
    if data_quality<50:invalid.append("Reassess when additional public venues recover")
    missing=[]
    if not tfm: missing.append("mt5_timeframes")
    if not online: missing.append("public_venues")
    if funding is None: missing.append("funding")
    if oi_change is None: missing.append("oi_change_24h")
    if book is None: missing.append("order_book_imbalance")
    if taker is None: missing.append("taker_flow")
    if options is None: missing.append("options_context")
    layer_quality={
        "technical": round(min(100, len(tfm)/3*100),1),
        "patterns": 100.0 if bull+sell else 0.0,
        "derivatives": round(sum(x is not None for x in (funding,oi_change,basis))/3*100,1),
        "microstructure": round(sum(x is not None for x in (book,taker,dispersion))/3*100,1),
        "options": round(options_quality,1),
    }
    scenarios=_scenario_plan(bias,market_regime,risk,technical,micro,ref)

    return IntelligencePacket(
        generated_utc=datetime.now(UTC).isoformat(),
        bias=bias, confidence=round(confidence,1), psychology=psychology,
        risk_state=risk, data_quality=round(data_quality,1),
        technical_score=round(technical,1), pattern_score=round(pattern,1),
        derivatives_score=round(deriv,1), microstructure_score=round(micro,1),
        options_score=round(options,1) if options is not None else None,
        composite_score=round(composite,1), agreement_score=round(agreement,1),
        market_regime=market_regime, decision_state=decision_state,
        advisory_risk_multiplier=risk_multiplier, recommended_posture=posture,
        public_sources=f"{len(online)}/{len(feeds)} online", reference_price=ref,
        broker_deviation_bps=_num((public_snapshot or {}).get("broker_deviation_bps")),
        cross_venue_dispersion_bps=round(dispersion,2) if dispersion is not None else None,
        spot_perp_spread_bps=round(sp_spread,2) if sp_spread is not None else None,
        funding_rate_8h=funding, oi_change_pct_24h=oi_change, perp_basis_bps=basis,
        book_imbalance=round(book,4) if book is not None else None,
        taker_buy_sell_ratio=round(taker,3) if taker is not None else None,
        options_regime=options_regime, options_metrics=options_metrics,
        layer_quality=layer_quality, missing_inputs=missing, scenarios=scenarios,
        mt5_timeframes=tfm, reasons=reasons[:10], warnings=warnings[:10],
        invalidation=invalid[:8],
    )


def save_intelligence(packet, path="data/latest_intelligence.json"):
    atomic_json_write(path,packet.to_dict())
