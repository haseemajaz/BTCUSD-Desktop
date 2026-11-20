"""Bitcoin-native deterministic context and strategy detectors.

All external derivatives/flow inputs are optional, timestamped CSV observations.
Missing or stale data disables those rules; it is never guessed or forward-filled.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
import csv
import math
from context_csv import context_max_age, latest_context_row, optional_number, normalize_context_record
import numpy as np
import pandas as pd

from patterns import PatternType, Direction, _atr, _make, _ts


def _f(value):
    return optional_number(value)

@dataclass(frozen=True)
class BitcoinContext:
    time_utc: datetime
    funding_rate_8h: float | None = None
    open_interest_usd: float | None = None
    oi_change_pct_24h: float | None = None
    perp_basis_bps: float | None = None
    long_liquidations_usd_1h: float | None = None
    short_liquidations_usd_1h: float | None = None
    etf_net_flow_usd_1d: float | None = None
    cme_gap_low: float | None = None
    cme_gap_high: float | None = None
    source: str = ""

    def __post_init__(self):
        normalize_context_record(self, (
            "funding_rate_8h", "open_interest_usd", "oi_change_pct_24h",
            "perp_basis_bps", "long_liquidations_usd_1h",
            "short_liquidations_usd_1h", "etf_net_flow_usd_1d",
            "cme_gap_low", "cme_gap_high",
        ))
        for name in ("open_interest_usd", "long_liquidations_usd_1h",
                     "short_liquidations_usd_1h"):
            value = getattr(self, name)
            if value is not None and value < 0:
                object.__setattr__(self, name, None)
        low, high = self.cme_gap_low, self.cme_gap_high
        if low is None or high is None or not 0 < low <= high:
            object.__setattr__(self, "cme_gap_low", None)
            object.__setattr__(self, "cme_gap_high", None)

    def to_dict(self):
        d=asdict(self); d["time_utc"]=self.time_utc.isoformat(); return d

class BitcoinContextFeed:
    def __init__(self, path="data/crypto_context.csv", max_age_hours=6.0):
        self.path=Path(path)
        self.max_age=context_max_age(max_age_hours)

    def latest(self, as_of: datetime) -> BitcoinContext | None:
        selected = latest_context_row(self.path, as_of, self.max_age)
        if selected is None:
            return None
        t, row = selected
        open_interest = _f(row.get("open_interest_usd"))
        long_liq = _f(row.get("long_liquidations_usd_1h"))
        short_liq = _f(row.get("short_liquidations_usd_1h"))
        gap_low, gap_high = _f(row.get("cme_gap_low")), _f(row.get("cme_gap_high"))
        return BitcoinContext(
            t, _f(row.get("funding_rate_8h")), open_interest,
            _f(row.get("oi_change_pct_24h")), _f(row.get("perp_basis_bps")),
            long_liq, short_liq, _f(row.get("etf_net_flow_usd_1d")),
            gap_low, gap_high, row.get("source", ""),
        )

def detect_bitcoin_native(df, tf, context: BitcoinContext | None = None):
    """BTC-only OHLCV plus optional derivatives/ETF/CME-context rules."""
    out=[]
    if df is None or len(df)<60: return out
    c=df["Close"].astype(float); h=df["High"].astype(float); l=df["Low"].astype(float)
    o=df["Open"].astype(float); v=df.get("Volume", pd.Series(0,index=df.index)).astype(float)
    cur=float(c.iloc[-1]); a=max(_atr(df),cur*1e-6); ts=_ts(df)
    def mk(name,d,conf,notes,ptype=PatternType.BTC,sl=1.5,tp=3.0,levels=None):
        return _make(cur,a,d,conf,tf,ts,ptype,name,notes,sl,tp,levels)

    # 1) Bitcoin 24/7 weekly-open reclaim/rejection.
    try:
        idx=pd.DatetimeIndex(df.index)
        if idx.tz is None: idx=idx.tz_localize("UTC")
        monday=ts.astimezone(timezone.utc)-timedelta(days=ts.astimezone(timezone.utc).weekday(),
                                                     hours=ts.astimezone(timezone.utc).hour,
                                                     minutes=ts.astimezone(timezone.utc).minute,
                                                     seconds=ts.astimezone(timezone.utc).second,
                                                     microseconds=ts.astimezone(timezone.utc).microsecond)
        weekly=df[idx>=monday]
        if len(weekly)>=3:
            wopen=float(weekly["Open"].iloc[0]); prev=float(c.iloc[-2])
            if prev<=wopen<cur and cur-wopen<=1.25*a:
                out.append(mk("BTC Weekly Open Reclaim",Direction.BULLISH,74,
                    f"BTC reclaimed the Monday 00:00 UTC open {wopen:,.2f}; acceptance above it can act as weekly support.",
                    PatternType.BTC,1.2,2.8,[wopen]))
            elif prev>=wopen>cur and wopen-cur<=1.25*a:
                out.append(mk("BTC Weekly Open Rejection",Direction.BEARISH,74,
                    f"BTC lost the Monday 00:00 UTC open {wopen:,.2f}; acceptance below it can act as weekly resistance.",
                    PatternType.BTC,1.2,2.8,[wopen]))
    except Exception:
        pass

    # 2) BTC volatility compression then range expansion.
    mid=c.rolling(20).mean(); std=c.rolling(20).std(); width=((mid+2*std)-(mid-2*std))/mid
    widths=width.dropna().iloc[-120:]
    if len(widths)>=30:
        prior=float(width.iloc[-2]); threshold=float(widths.quantile(0.20))
        upper=float(h.iloc[-21:-1].max()); lower=float(l.iloc[-21:-1].min())
        vol_mean=float(v.iloc[-21:-1].mean()); vol_ok=vol_mean<=0 or float(v.iloc[-1])>=1.25*vol_mean
        if prior<=threshold and cur>upper and vol_ok:
            out.append(mk("BTC Squeeze Expansion Breakout",Direction.BULLISH,82,
                f"20-bar BTC volatility squeeze expanded above {upper:,.2f} with volume confirmation.",
                PatternType.BTC,1.3,3.2,[upper]))
        elif prior<=threshold and cur<lower and vol_ok:
            out.append(mk("BTC Squeeze Expansion Breakdown",Direction.BEARISH,82,
                f"20-bar BTC volatility squeeze expanded below {lower:,.2f} with volume confirmation.",
                PatternType.BTC,1.3,3.2,[lower]))

    # 3) Liquidation-cascade exhaustion: extreme wick/range/volume; OI/liquidations strengthen it.
    rng=max(float(h.iloc[-1]-l.iloc[-1]),1e-9); body=abs(float(c.iloc[-1]-o.iloc[-1]))
    upper=float(h.iloc[-1]-max(o.iloc[-1],c.iloc[-1])); lower=float(min(o.iloc[-1],c.iloc[-1])-l.iloc[-1])
    vol_std=float(v.iloc[-50:-1].std()); vol_mean_49=float(v.iloc[-50:-1].mean())
    vol_z=(float(v.iloc[-1])-vol_mean_49)/vol_std if vol_std>0 else (99.0 if float(v.iloc[-1])>vol_mean_49 else 0.0)
    cascade=rng>=1.8*a and vol_z>=2.0
    oi_flush=bool(context and context.oi_change_pct_24h is not None and context.oi_change_pct_24h<=-2.0)
    longs=context.long_liquidations_usd_1h if context else None
    shorts=context.short_liquidations_usd_1h if context else None
    if cascade and lower/rng>=0.55 and c.iloc[-1]>o.iloc[-1]:
        confirmed=oi_flush or (longs is not None and shorts is not None and longs>max(shorts*2,1))
        out.append(mk("BTC Long-Liquidation Exhaustion",Direction.BULLISH,88 if confirmed else 76,
            f"Downside cascade printed a {lower/rng:.0%} lower wick and {vol_z:.1f}σ volume. "
            f"{'Derivatives flush confirms exhaustion.' if confirmed else 'Await derivatives confirmation.'}",
            PatternType.BTC_DERIVATIVES,1.1,2.6))
    elif cascade and upper/rng>=0.55 and c.iloc[-1]<o.iloc[-1]:
        confirmed=oi_flush or (shorts is not None and longs is not None and shorts>max(longs*2,1))
        out.append(mk("BTC Short-Liquidation Exhaustion",Direction.BEARISH,88 if confirmed else 76,
            f"Upside cascade printed a {upper/rng:.0%} upper wick and {vol_z:.1f}σ volume. "
            f"{'Derivatives flush confirms exhaustion.' if confirmed else 'Await derivatives confirmation.'}",
            PatternType.BTC_DERIVATIVES,1.1,2.6))

    if context:
        # 4) Crowded perpetuals: funding + OI + basis, only when price is stretched.
        ret20=float(c.iloc[-1]/c.iloc[-21]-1); f=context.funding_rate_8h
        oi=context.oi_change_pct_24h; basis=context.perp_basis_bps
        crowded_long=(f is not None and f>=0.0005 and oi is not None and oi>=5 and ret20>=0.04)
        crowded_short=(f is not None and f<=-0.0005 and oi is not None and oi>=5 and ret20<=-0.04)
        if crowded_long:
            out.append(mk("BTC Crowded-Long Derivatives Reversal",Direction.BEARISH,84,
                f"Funding {f:.3%}/8h, OI +{oi:.1f}% and 20-bar price +{ret20:.1%} indicate leveraged long crowding"
                +(f"; basis {basis:.0f} bps." if basis is not None else "."),PatternType.BTC_DERIVATIVES,1.4,2.8))
        elif crowded_short:
            out.append(mk("BTC Crowded-Short Derivatives Reversal",Direction.BULLISH,84,
                f"Funding {f:.3%}/8h, OI +{oi:.1f}% and 20-bar price {ret20:.1%} indicate leveraged short crowding"
                +(f"; basis {basis:.0f} bps." if basis is not None else "."),PatternType.BTC_DERIVATIVES,1.4,2.8))

        # 5) CME gap magnet supplied explicitly; no gap is inferred from spot candles.
        gl,gh=context.cme_gap_low,context.cme_gap_high
        if gl is not None and gh is not None and 0<gl<=gh:
            if cur<gl and gl-cur<=4*a:
                out.append(mk("BTC CME Gap Magnet Above",Direction.BULLISH,68,
                    f"Unfilled CME gap {gl:,.2f}-{gh:,.2f} lies within four ATR above spot.",PatternType.BTC_FLOW,1.5,2.2,[gl,gh]))
            elif cur>gh and cur-gh<=4*a:
                out.append(mk("BTC CME Gap Magnet Below",Direction.BEARISH,68,
                    f"Unfilled CME gap {gl:,.2f}-{gh:,.2f} lies within four ATR below spot.",PatternType.BTC_FLOW,1.5,2.2,[gl,gh]))

        # 6) ETF flow confirms, never originates, a trend signal.
        flow=context.etf_net_flow_usd_1d
        ema20=float(c.ewm(span=20,adjust=False).mean().iloc[-1]); ema50=float(c.ewm(span=50,adjust=False).mean().iloc[-1])
        if flow is not None and flow>=200_000_000 and ema20>ema50:
            out.append(mk("BTC ETF Inflow Trend Confirmation",Direction.BULLISH,72,
                f"Daily spot-Bitcoin ETF net flow is +${flow/1e6:.0f}M and EMA20 is above EMA50.",PatternType.BTC_FLOW,1.5,3.0))
        elif flow is not None and flow<=-200_000_000 and ema20<ema50:
            out.append(mk("BTC ETF Outflow Trend Confirmation",Direction.BEARISH,72,
                f"Daily spot-Bitcoin ETF net flow is -${abs(flow)/1e6:.0f}M and EMA20 is below EMA50.",PatternType.BTC_FLOW,1.5,3.0))
    return out
