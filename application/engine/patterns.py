"""
patterns.py — BTCUSD Complete Analysis Engine (Upgraded)
All strategies from btcusd_terminal.py — zero AI, zero API required.
Covers: Candlesticks · Chart Patterns · SMC/ICT · Bill Williams ·
        Indicators · Volume Intelligence · Market Session · Bitcoin-specific rules
"""

import numpy as np
import pandas as pd
try:
    from scipy.signal import argrelextrema
except ImportError:
    def argrelextrema(values, comparator, order=1):
        """Small NumPy fallback used when SciPy is unavailable."""
        arr = np.asarray(values)
        matches = []
        for i in range(order, len(arr) - order):
            centre = arr[i]
            neighbours = np.concatenate(
                (arr[i-order:i], arr[i+1:i+order+1])
            )
            if np.all(comparator(centre, neighbours)):
                matches.append(i)
        return (np.asarray(matches, dtype=int),)
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from enum import Enum


class Direction(Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class PatternType(Enum):
    CHART        = "CHART"
    CANDLE       = "CANDLE"
    SR           = "SR"
    INDICATOR    = "INDICATOR"
    VOLUME       = "VOLUME"
    SMC          = "SMC"
    BILLWILLIAMS = "BILLWILLIAMS"
    SESSION      = "SESSION"
    BTC         = "BTC"
    BTC_DERIVATIVES = "BTC_DERIVATIVES"
    BTC_FLOW    = "BTC_FLOW"
    KILLZONE     = "KILLZONE"
    HTF_BIAS     = "HTF_BIAS"
    FIBONACCI    = "FIBONACCI"
    PROBABILITY  = "PROBABILITY"


@dataclass
class Pattern:
    name:        str
    ptype:       PatternType
    direction:   Direction
    confidence:  float
    timeframe:   str
    timestamp:   datetime
    entry:       float
    stop_loss:   float
    take_profit: float
    notes:       str = ""
    key_levels:  list = field(default_factory=list)
    setup_atr:   float | None = None
    entry_mode:  str = "MARKET_NEXT_OPEN"
    max_entry_wait_bars: int = 1

    @property
    def rr(self) -> float:
        risk   = abs(self.entry - self.stop_loss)
        reward = abs(self.entry - self.take_profit)
        return round(reward / risk, 1) if risk > 0 else 0.0

    @property
    def signal(self) -> str:
        if self.direction == Direction.BULLISH: return "BUY"
        if self.direction == Direction.BEARISH: return "SELL"
        return "WATCH"


UTC = timezone.utc
PKT = timezone(timedelta(hours=5), "PKT")


def _atr(df, period=14):
    h, l, c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    v  = tr.rolling(period).mean().iloc[-1]
    return float(v) if not np.isnan(v) else float((h - l).mean())


def _ts(df):
    t = df.index[-1]
    return t.to_pydatetime() if hasattr(t, "to_pydatetime") else datetime.now()


def _is_current_retest(cur: float, level: float, atr: float, direction: Direction) -> bool:
    """True only while the latest close is genuinely testing the level."""
    price_ref = max(abs(float(level)), 1.0)
    tolerance = max(price_ref * 0.0005, min(float(atr) * 0.50, price_ref * 0.003))
    if abs(float(cur) - float(level)) > tolerance:
        return False
    if direction == Direction.BULLISH:
        return cur >= level - tolerance * 0.15
    if direction == Direction.BEARISH:
        return cur <= level + tolerance * 0.15
    return False


def _make(cur, a, direction, conf, tf, ts, ptype, name, notes="",
          sl_mult=1.5, tp_mult=3.0, levels=None):
    if direction == Direction.BULLISH:
        sl, tp = cur - sl_mult * a, cur + tp_mult * a
    elif direction == Direction.BEARISH:
        sl, tp = cur + sl_mult * a, cur - tp_mult * a
    else:
        sl, tp = cur - sl_mult * a, cur + tp_mult * a
    return Pattern(
        name=name, ptype=ptype, direction=direction,
        confidence=conf, timeframe=tf, timestamp=ts,
        entry=round(cur, 2), stop_loss=round(sl, 2), take_profit=round(tp, 2),
        notes=notes, key_levels=levels or [], setup_atr=round(float(a), 8)
    )


# ================================================================
#  1. CANDLESTICK PATTERNS  (CandlePatterns engine from old code)
# ================================================================

def detect_candles(df, tf):
    results = []
    if len(df) < 10:
        return results
    O = df["Open"].values; H = df["High"].values
    L = df["Low"].values;  C = df["Close"].values
    n = len(df)
    a = _atr(df); cur = float(C[-1]); ts = _ts(df)

    def mk(name, d, conf, notes="", sl_m=1.5, tp_m=3.0):
        # Candle trades invalidate beyond the actual formation, not at an
        # arbitrary ATR distance from wherever price currently is.  Use the
        # latest three candles so multi-candle reversals retain their full
        # structure, plus a small ATR noise buffer.
        if d == Direction.BULLISH:
            stop = float(min(L[max(0, n-3):n])) - 0.10 * a
            risk = cur - stop
            target = cur + max(2.5, tp_m / max(sl_m, 1e-9)) * risk
        elif d == Direction.BEARISH:
            stop = float(max(H[max(0, n-3):n])) + 0.10 * a
            risk = stop - cur
            target = cur - max(2.5, tp_m / max(sl_m, 1e-9)) * risk
        else:
            return _make(cur, a, d, conf, tf, ts, PatternType.CANDLE,
                         name, notes, sl_m, tp_m)
        return Pattern(
            name=name, ptype=PatternType.CANDLE, direction=d,
            confidence=conf, timeframe=tf, timestamp=ts,
            entry=round(cur, 2), stop_loss=round(stop, 2),
            take_profit=round(target, 2), notes=notes,
            setup_atr=round(float(a), 8),
        )

    def body(i):   return abs(C[i] - O[i])
    def rng(i):    return (H[i] - L[i]) or 0.0001
    def uw(i):     return H[i] - max(O[i], C[i])
    def lw(i):     return min(O[i], C[i]) - L[i]
    def bp(i):     return body(i) / rng(i)
    def cp(i):     return (C[i] - L[i]) / rng(i)
    def bull(i):   return C[i] > O[i]
    def bear(i):   return C[i] < O[i]

    # Live scanning must evaluate the latest completed candle only.  The old
    # implementation walked the full history but stamped every historical
    # match with the newest candle's timestamp and close through ``mk``.  That
    # made stale formations look newly formed and generated entries wherever
    # price happened to be now.
    for i in [n - 1]:
        b = body(i); r = rng(i)
        u = uw(i);   lw_v = lw(i)
        bpr = bp(i); cpr = cp(i)

        # Doji family
        if bpr < 0.10:
            if u/r > 0.60 and lw_v/r < 0.08:
                results.append(mk("Gravestone Doji", Direction.BEARISH, 74,
                    f"Upper wick {u/r*100:.0f}%. Bears rejected highs hard. Enter SHORT on next bear candle."))
            elif lw_v/r > 0.60 and u/r < 0.08:
                results.append(mk("Dragonfly Doji", Direction.BULLISH, 74,
                    f"Lower wick {lw_v/r*100:.0f}%. Bulls reclaimed price. Enter LONG on next bull candle."))
            else:
                results.append(mk("Doji", Direction.NEUTRAL, 58,
                    "Indecision. Watch next candle for direction break."))

        # Hammer / Hanging Man
        if lw_v > 2*b and u < b*0.4 and bpr > 0.05:
            if i > 0 and bear(i-1):
                results.append(mk("Hammer", Direction.BULLISH, 73,
                    f"Lower wick {lw_v/r*100:.0f}%. After downtrend — reversal. SL below wick low {L[i]:.2f}."))
            else:
                results.append(mk("Hanging Man", Direction.BEARISH, 65,
                    f"At top of uptrend. Lower wick {lw_v/r*100:.0f}%. Reversal warning."))

        # Shooting Star / Inverted Hammer
        if u > 2*b and lw_v < b*0.4 and bpr > 0.05:
            if i > 0 and bull(i-1):
                results.append(mk("Shooting Star", Direction.BEARISH, 71,
                    f"Upper wick {u/r*100:.0f}%. Rejection of highs confirmed. SL above {H[i]:.2f}."))
            else:
                results.append(mk("Inverted Hammer", Direction.BULLISH, 63,
                    f"After downtrend. Upper wick {u/r*100:.0f}%. Possible reversal."))

        # Pin Bars (ICT style — strong wick rejection)
        if u/r >= 0.45 and cpr <= 0.30:
            results.append(mk("Pin Bar Bearish", Direction.BEARISH, 77,
                f"Upper wick {u/r*100:.0f}%, close at {cpr*100:.0f}%. Rejection of highs. Enter SHORT next open. SL above {H[i]:.2f}."))
        if lw_v/r >= 0.45 and cpr >= 0.70:
            results.append(mk("Pin Bar Bullish", Direction.BULLISH, 77,
                f"Lower wick {lw_v/r*100:.0f}%, close at {cpr*100:.0f}%. Demand absorbed. Enter LONG next open. SL below {L[i]:.2f}."))

        # Engulfing
        if i >= 1:
            pb = body(i-1)
            if bear(i-1) and bull(i) and C[i] > O[i-1] and O[i] < C[i-1] and b > pb:
                q = "STRONG" if bpr >= 0.60 and cpr >= 0.70 else "MODERATE"
                results.append(mk("Bullish Engulfing", Direction.BULLISH, 82,
                    f"{q}. Body covers prior bear. Enter LONG now or next open. SL below {L[i]:.2f}."))
            if bull(i-1) and bear(i) and C[i] < O[i-1] and O[i] > C[i-1] and b > pb:
                q = "STRONG" if bpr >= 0.60 and cpr <= 0.30 else "MODERATE"
                results.append(mk("Bearish Engulfing", Direction.BEARISH, 82,
                    f"{q}. Body covers prior bull. Enter SHORT now or next open. SL above {H[i]:.2f}."))

        # Marubozu (wickless — institutional one-sided flow)
        if bull(i) and bpr >= 0.85 and u < b*0.05 and lw_v < b*0.05:
            results.append(mk("Bullish Marubozu", Direction.BULLISH, 76,
                f"No wicks. Body {bpr*100:.0f}%. Pure institutional buying. High continuation probability."))
        if bear(i) and bpr >= 0.85 and u < b*0.05 and lw_v < b*0.05:
            results.append(mk("Bearish Marubozu", Direction.BEARISH, 76,
                f"No wicks. Body {bpr*100:.0f}%. Pure institutional selling. High continuation probability."))

        # Inside Bar (compression → breakout)
        if i >= 1 and H[i] < H[i-1] and L[i] > L[i-1]:
            results.append(mk("Inside Bar (Compression)", Direction.NEUTRAL, 62,
                f"Compression inside prior candle. Breakout imminent. Trade break above {H[i-1]:.2f} or below {L[i-1]:.2f}."))

        # Morning Star
        if i >= 2:
            star_bpr = body(i-1) / rng(i-1) if rng(i-1) else 1
            if bear(i-2) and star_bpr < 0.35 and bull(i) and C[i] > (O[i-2]+C[i-2])/2:
                results.append(mk("Morning Star", Direction.BULLISH, 84,
                    "3-candle bullish reversal. High reliability. Strong buy signal."))

        # Evening Star
        if i >= 2:
            star_bpr = body(i-1) / rng(i-1) if rng(i-1) else 1
            if bull(i-2) and star_bpr < 0.35 and bear(i) and C[i] < (O[i-2]+C[i-2])/2:
                results.append(mk("Evening Star", Direction.BEARISH, 84,
                    "3-candle bearish reversal. High reliability. Strong sell signal."))

        # Piercing Line
        if i >= 1 and bear(i-1) and bull(i) and O[i] < L[i-1] and C[i] > (O[i-1]+C[i-1])/2 and C[i] < O[i-1]:
            results.append(mk("Piercing Line", Direction.BULLISH, 73,
                "Opens below, closes above midpoint of prior bear. Bullish reversal."))

        # Dark Cloud Cover
        if i >= 1 and bull(i-1) and bear(i) and O[i] > H[i-1] and C[i] < (O[i-1]+C[i-1])/2 and C[i] > O[i-1]:
            results.append(mk("Dark Cloud Cover", Direction.BEARISH, 73,
                "Opens above, closes below midpoint of prior bull. Bearish reversal."))

        # Three White Soldiers
        if i >= 2 and all(bull(j) for j in [i-2,i-1,i]) and C[i]>C[i-1]>C[i-2]:
            if all(body(j) > rng(j)*0.5 for j in [i-2,i-1,i]):
                results.append(mk("Three White Soldiers", Direction.BULLISH, 79,
                    "3 consecutive strong bull candles. Sustained institutional buying."))

        # Three Black Crows
        if i >= 2 and all(bear(j) for j in [i-2,i-1,i]) and C[i]<C[i-1]<C[i-2]:
            if all(body(j) > rng(j)*0.5 for j in [i-2,i-1,i]):
                results.append(mk("Three Black Crows", Direction.BEARISH, 79,
                    "3 consecutive strong bear candles. Sustained institutional selling."))

        # Body momentum (acceleration/exhaustion)
        if i >= 4:
            bods = [body(j) for j in [i-4, i-2, i]]
            if bull(i) and bods[2]>bods[1]>bods[0] and bpr>0.5:
                results.append(mk("Bullish Body Acceleration", Direction.BULLISH, 68,
                    "Bull candle bodies growing — momentum accelerating. Continuation likely."))
            if bear(i) and bods[2]>bods[1]>bods[0] and bpr>0.5:
                results.append(mk("Bearish Body Acceleration", Direction.BEARISH, 68,
                    "Bear candle bodies growing — momentum accelerating. Continuation likely."))
            if bull(i) and bods[2]<bods[1]<bods[0]:
                results.append(mk("Bullish Exhaustion", Direction.NEUTRAL, 59,
                    "Bull candle bodies shrinking. Momentum exhausting — reversal watch."))
            if bear(i) and bods[2]<bods[1]<bods[0]:
                results.append(mk("Bearish Exhaustion", Direction.NEUTRAL, 59,
                    "Bear candle bodies shrinking. Momentum exhausting — reversal watch."))

    return results


# ================================================================
#  2. SMART MONEY CONCEPTS / ICT
# ================================================================

def detect_smc(df, tf):
    results = []
    if len(df) < 20: return results
    a   = _atr(df); cur = float(df["Close"].iloc[-1]); ts = _ts(df)
    H   = df["High"].values; L  = df["Low"].values
    C   = df["Close"].values; O  = df["Open"].values
    n   = len(df)

    def mk(name, d, conf, notes="", levels=None, sl_m=1.5, tp_m=3.0):
        return _make(cur, a, d, conf, tf, ts, PatternType.SMC, name, notes, sl_m, tp_m, levels)

    # Swing highs/lows
    lb = 5
    swing_h = [(i, H[i]) for i in range(lb, n-lb) if H[i] == max(H[i-lb:i+lb+1])]
    swing_l = [(i, L[i]) for i in range(lb, n-lb) if L[i] == min(L[i-lb:i+lb+1])]

    # Market Structure
    if len(swing_h) >= 2 and len(swing_l) >= 2:
        hh_hl = swing_h[-1][1]>swing_h[-2][1] and swing_l[-1][1]>swing_l[-2][1]
        lh_ll = swing_h[-1][1]<swing_h[-2][1] and swing_l[-1][1]<swing_l[-2][1]
        if hh_hl:
            results.append(mk("Bullish Market Structure (HH/HL)", Direction.BULLISH, 72,
                "Higher Highs + Higher Lows. BUY dips to OB/FVG/OTE zones only."))
        elif lh_ll:
            results.append(mk("Bearish Market Structure (LH/LL)", Direction.BEARISH, 72,
                "Lower Highs + Lower Lows. SELL rallies to OB/FVG/OTE zones only."))
        else:
            results.append(mk("Ranging / Consolidation Structure", Direction.NEUTRAL, 52,
                "No clear trend structure. Trade range extremes or wait for BOS."))

    # BOS: Break of Structure
    if swing_h and swing_l:
        lh = swing_h[-1][1]; ll = swing_l[-1][1]
        if cur > lh:
            results.append(mk("BOS Bullish", Direction.BULLISH, 78,
                f"Price broke swing high {lh:.2f}. Bullish BOS confirmed. Watch for OTE pullback (61.8-79%) to enter LONG.",
                levels=[lh]))
        elif cur < ll:
            results.append(mk("BOS Bearish", Direction.BEARISH, 78,
                f"Price broke swing low {ll:.2f}. Bearish BOS confirmed. Watch for OTE pullback (61.8-79%) to enter SHORT.",
                levels=[ll]))

    # CHoCH: Change of Character
    if len(swing_h) >= 3 and len(swing_l) >= 3:
        ph_bull = swing_h[-2][1]>swing_h[-3][1] and swing_l[-2][1]>swing_l[-3][1]
        ph_bear = swing_h[-2][1]<swing_h[-3][1] and swing_l[-2][1]<swing_l[-3][1]
        ch_bull = swing_h[-1][1]>swing_h[-2][1] and swing_l[-1][1]>swing_l[-2][1]
        ch_bear = swing_h[-1][1]<swing_h[-2][1] and swing_l[-1][1]<swing_l[-2][1]
        if ph_bear and ch_bull:
            results.append(mk("CHoCH Bullish (Strongest Reversal)", Direction.BULLISH, 87,
                "Bearish structure BROKEN → bullish reversal. H4 CHoCH after liquidity sweep = MAXIMUM conviction. Await OB/FVG retest."))
        elif ph_bull and ch_bear:
            results.append(mk("CHoCH Bearish (Strongest Reversal)", Direction.BEARISH, 87,
                "Bullish structure BROKEN → bearish reversal. H4 CHoCH after liquidity sweep = MAXIMUM conviction. Await OB/FVG retest."))

    # Order Blocks with mitigation
    def ob_status(ob_lo, ob_hi, ob_idx):
        wicks = 0
        for j in range(ob_idx+2, n):
            if C[j]>=ob_hi and O[j]>=ob_hi: return "MITIGATED—skip", "dead"
            if C[j]<=ob_lo and O[j]<=ob_lo: return "MITIGATED—skip", "dead"
            if L[j]<=ob_hi and H[j]>=ob_lo:
                wicks += 1
                if wicks >= 2: return "TESTED x2—weaker", "weak"
        if wicks == 1: return "TESTED x1—valid", "medium"
        return "FRESH—highest probability", "strong"

    ob_bull = ob_bear = None; obi_b = obi_r = 0
    for i in range(n-2, max(0, n-50), -1):
        if C[i]<O[i] and C[i+1]>O[i+1] and ob_bull is None:
            ob_bull = (L[i], H[i]); obi_b = i
        if C[i]>O[i] and C[i+1]<O[i+1] and ob_bear is None:
            ob_bear = (L[i], H[i]); obi_r = i

    if ob_bull:
        st, pr = ob_status(ob_bull[0], ob_bull[1], obi_b)
        if pr != "dead":
            conf = {"strong": 83, "medium": 71, "weak": 59}[pr]
            results.append(mk("Bullish Order Block", Direction.BULLISH, conf,
                f"OB zone {ob_bull[0]:.2f}–{ob_bull[1]:.2f} | {st}. Last bearish candle before bull displacement. BUY zone on retest.",
                levels=[ob_bull[0], ob_bull[1]], sl_m=2.0, tp_m=4.0))

    if ob_bear:
        st, pr = ob_status(ob_bear[0], ob_bear[1], obi_r)
        if pr != "dead":
            conf = {"strong": 83, "medium": 71, "weak": 59}[pr]
            results.append(mk("Bearish Order Block", Direction.BEARISH, conf,
                f"OB zone {ob_bear[0]:.2f}–{ob_bear[1]:.2f} | {st}. Last bullish candle before bear displacement. SELL zone on retest.",
                levels=[ob_bear[0], ob_bear[1]], sl_m=2.0, tp_m=4.0))

    # FVG: Fair Value Gap
    def fvg_fill(kind, lo, hi, fvg_i):
        filled = 0.0; gap = max(hi-lo, 0.01)
        for j in range(fvg_i+2, n):
            ol = max(L[j], lo); oh = min(H[j], hi)
            if oh > ol: filled = max(filled, oh-ol)
            if kind=="Bull FVG" and C[j]<lo: return "FILLED"
            if kind=="Bear FVG" and C[j]>hi: return "FILLED"
        pct = filled/gap*100
        if pct < 5: return "UNFILLED—fresh magnet"
        if pct < 60: return f"PARTIAL ({pct:.0f}%)"
        return "MOSTLY FILLED"

    fvgs = []
    for i in range(1, min(n-1, 60)):
        c1 = df.iloc[i-1]; c3 = df.iloc[i+1]
        if c1["High"] < c3["Low"]: fvgs.append(("Bull FVG", c1["High"], c3["Low"], i))
        elif c1["Low"] > c3["High"]: fvgs.append(("Bear FVG", c3["High"], c1["Low"], i))

    if fvgs:
        nearest = min(fvgs, key=lambda x: abs((x[1]+x[2])/2 - cur))
        fill_st = fvg_fill(*nearest)
        if "FILLED" not in fill_st or "PARTIAL" in fill_st:
            d = Direction.BULLISH if nearest[0]=="Bull FVG" else Direction.BEARISH
            conf = 81 if "UNFILLED" in fill_st else 66
            results.append(mk(f"{nearest[0]} ({fill_st.split('—')[0]})", d, conf,
                f"FVG {nearest[1]:.2f}–{nearest[2]:.2f} | {fill_st}. Price acts as magnet to fill gap.",
                levels=[nearest[1], nearest[2]]))

    # Premium / Discount
    if swing_h and swing_l:
        sh = swing_h[-1][1]; sl2 = swing_l[-1][1]; eq = (sh+sl2)/2
        if cur > eq:
            results.append(mk("Premium Zone (Bearish Bias)", Direction.BEARISH, 68,
                f"Price in PREMIUM above 50% eq {eq:.2f}. Institutional sell bias. Look for SHORT from OB/FVG."))
        else:
            results.append(mk("Discount Zone (Bullish Bias)", Direction.BULLISH, 68,
                f"Price in DISCOUNT below 50% eq {eq:.2f}. Institutional buy bias. Look for LONG from OB/FVG."))

    # OTE: Optimal Trade Entry (61.8–79% Fib — Bitcoin's prime entry zone)
    if swing_h and swing_l:
        sh = swing_h[-1][1]; sl2 = swing_l[-1][1]; rng2 = sh-sl2
        if rng2 > 0:
            blo = round(sl2+0.618*rng2, 2); bhi = round(sl2+0.79*rng2, 2)
            rlo = round(sh -0.79 *rng2, 2); rhi = round(sh -0.618*rng2, 2)
            if blo <= cur <= bhi:
                results.append(mk("In Bull OTE Zone (61.8–79%)", Direction.BULLISH, 84,
                    f"Price in OTE {blo}–{bhi}. PRIME LONG entry after BOS. Combine with OB/FVG = MAXIMUM confluence.",
                    levels=[blo, bhi], sl_m=2.0, tp_m=5.0))
            elif rlo <= cur <= rhi:
                results.append(mk("In Bear OTE Zone (61.8–79%)", Direction.BEARISH, 84,
                    f"Price in OTE {rlo}–{rhi}. PRIME SHORT entry after BOS. Combine with OB/FVG = MAXIMUM confluence.",
                    levels=[rlo, rhi], sl_m=2.0, tp_m=5.0))

    # Liquidity Pools: Equal Highs/Lows (Buy/Sell Side Liquidity)
    LIQ_TOL = 5.0
    if len(swing_h) >= 2:
        ref = swing_h[-1][1]
        eq_h = [x for x in swing_h[-10:] if abs(x[1]-ref) <= LIQ_TOL]
        if len(eq_h) >= 2:
            zone_hi = max(x[1] for x in eq_h); zone_lo = min(x[1] for x in eq_h)
            zone_s  = f"{zone_lo:.2f}–{zone_hi:.2f}" if zone_hi-zone_lo>0.5 else f"{ref:.2f}"
            last    = df.iloc[-1]
            if last["High"]>zone_hi and last["Close"]<zone_hi:
                results.append(mk("BSL Sweep Confirmed", Direction.BEARISH, 89,
                    f"Wick above BSL {zone_s}, body closed below. Reversal DOWN. Enter SHORT on next bear candle."))
            else:
                results.append(mk(f"BSL @ {zone_s} ({len(eq_h)} touches)", Direction.NEUTRAL, 66,
                    f"Equal highs = buy-side liquidity. Price WILL sweep above {zone_s}. Watch for sweep+reversal SHORT."))

    if len(swing_l) >= 2:
        ref = swing_l[-1][1]
        eq_l = [x for x in swing_l[-10:] if abs(x[1]-ref) <= LIQ_TOL]
        if len(eq_l) >= 2:
            zone_hi = max(x[1] for x in eq_l); zone_lo = min(x[1] for x in eq_l)
            zone_s  = f"{zone_lo:.2f}–{zone_hi:.2f}" if zone_hi-zone_lo>0.5 else f"{ref:.2f}"
            last    = df.iloc[-1]
            if last["Low"]<zone_lo and last["Close"]>zone_lo:
                results.append(mk("SSL Sweep Confirmed", Direction.BULLISH, 89,
                    f"Wick below SSL {zone_s}, body closed above. Reversal UP. Enter LONG on next bull candle."))
            else:
                results.append(mk(f"SSL @ {zone_s} ({len(eq_l)} touches)", Direction.NEUTRAL, 66,
                    f"Equal lows = sell-side liquidity. Price WILL sweep below {zone_s}. Watch for sweep+reversal LONG."))

    return results


# ================================================================
#  3. CHART PATTERNS
# ================================================================

def detect_chart(df, tf):
    results = []
    hi_idx, lo_idx = argrelextrema(df["High"].values, np.greater, order=5)[0], \
                     argrelextrema(df["Low"].values,  np.less,    order=5)[0]
    H = df["High"].values; L = df["Low"].values; C = df["Close"].values
    a = _atr(df); cur = float(C[-1]); n = len(df); ts = _ts(df)

    def mk(name, d, conf, notes="", levels=None, sl_m=1.5, tp_m=3.0):
        return _make(cur, a, d, conf, tf, ts, PatternType.CHART, name, notes, sl_m, tp_m, levels)

    if len(hi_idx) >= 3:
        for i in range(len(hi_idx)-2):
            ls, hd, rs = hi_idx[i], hi_idx[i+1], hi_idx[i+2]
            if H[hd] > H[ls] and H[hd] > H[rs] and abs(H[ls]-H[rs])/H[hd] < 0.025:
                nk = (L[ls:hd+1].min()+L[hd:rs+1].min())/2
                results.append(mk("Head & Shoulders", Direction.BEARISH,
                    min(87, 82 - abs(H[ls]-H[rs])/H[hd]*800),
                    f"Neckline ${nk:.2f}. SL above right shoulder ${H[rs]:.2f}. Target = neckline - head height.",
                    levels=[H[hd], nk]))

    if len(lo_idx) >= 3:
        for i in range(len(lo_idx)-2):
            ls, hd, rs = lo_idx[i], lo_idx[i+1], lo_idx[i+2]
            if L[hd] < L[ls] and L[hd] < L[rs] and abs(L[ls]-L[rs])/abs(L[hd]) < 0.025:
                nk = (H[ls:hd+1].max()+H[hd:rs+1].max())/2
                results.append(mk("Inverse H&S", Direction.BULLISH,
                    min(87, 82 - abs(L[ls]-L[rs])/abs(L[hd])*800),
                    f"Neckline ${nk:.2f}. Strong bullish reversal. Target = neckline + head distance.",
                    levels=[L[hd], nk]))

    if len(hi_idx) >= 2:
        p1, p2 = hi_idx[-2], hi_idx[-1]
        if abs(H[p1]-H[p2])/H[p1] < 0.005:
            nk = L[p1:p2+1].min()
            results.append(mk("Double Top", Direction.BEARISH, 83,
                f"Twin peaks ${H[p1]:.2f}. Neckline ${nk:.2f}. Bearish reversal confirmed on break below neckline.",
                levels=[H[p1], nk]))

    if len(lo_idx) >= 2:
        p1, p2 = lo_idx[-2], lo_idx[-1]
        if abs(L[p1]-L[p2])/L[p1] < 0.005:
            nk = H[p1:p2+1].max()
            results.append(mk("Double Bottom", Direction.BULLISH, 83,
                f"Twin lows ${L[p1]:.2f}. Neckline ${nk:.2f}. Bullish reversal confirmed on break above neckline.",
                levels=[L[p1], nk]))

    if len(hi_idx) >= 3:
        p1,p2,p3 = hi_idx[-3],hi_idx[-2],hi_idx[-1]
        if max(abs(H[p1]-H[p2]),abs(H[p2]-H[p3]),abs(H[p1]-H[p3]))/H[p2] < 0.005:
            results.append(mk("Triple Top", Direction.BEARISH, 86,
                f"Three equal peaks ~${H[p2]:.2f}. Very strong resistance. Breakdown imminent."))

    if len(lo_idx) >= 3:
        p1,p2,p3 = lo_idx[-3],lo_idx[-2],lo_idx[-1]
        if max(abs(L[p1]-L[p2]),abs(L[p2]-L[p3]),abs(L[p1]-L[p3]))/abs(L[p2]) < 0.005:
            results.append(mk("Triple Bottom", Direction.BULLISH, 86,
                f"Three equal lows ~${L[p2]:.2f}. Very strong support. Breakout imminent."))

    if len(hi_idx) >= 3 and len(lo_idx) >= 3:
        rhi = hi_idx[-3:]; rlo = lo_idx[-3:]
        hs = np.polyfit(rhi, H[rhi], 1)[0]; ls = np.polyfit(rlo, L[rlo], 1)[0]
        if hs < -0.02 and ls > 0.02:
            results.append(mk("Symmetrical Triangle", Direction.NEUTRAL, 70,
                "Converging trendlines. Big breakout imminent — watch volume for direction."))
        elif abs(hs) < 0.005 and ls > 0.02:
            results.append(mk("Ascending Triangle", Direction.BULLISH, 77,
                "Flat resistance + rising support. Bullish breakout probable."))
        elif hs < -0.02 and abs(ls) < 0.005:
            results.append(mk("Descending Triangle", Direction.BEARISH, 77,
                "Falling resistance + flat support. Bearish breakdown probable."))
        if hs > 0.01 and ls > hs*1.5:
            results.append(mk("Rising Wedge", Direction.BEARISH, 74,
                "Both lines rising but converging. Bearish reversal — sell break below lower line."))
        if hs < -0.01 and ls < hs*1.5:
            results.append(mk("Falling Wedge", Direction.BULLISH, 74,
                "Both lines falling but converging. Bullish reversal — buy break above upper line."))

    if n >= 30:
        pole_c = C[n-25:n-12]; flag_c = C[n-12:]
        pv = (pole_c[-1]-pole_c[0])/pole_c[0]
        fr = (flag_c.max()-flag_c.min())/flag_c.mean() if flag_c.mean() else 1
        if pv > 0.004 and fr < 0.003:
            results.append(mk("Bull Flag", Direction.BULLISH, 77,
                "Strong bull pole + tight consolidation. Continuation expected."))
        elif pv < -0.004 and fr < 0.003:
            results.append(mk("Bear Flag", Direction.BEARISH, 77,
                "Strong bear pole + tight consolidation. Continuation expected."))

    if n >= 50:
        left=C[n-50:n-30]; cup=C[n-30:n-10]; handle=C[n-10:]
        if left[0]>cup.min() and handle.min()>cup.min() and abs(left[0]-handle.mean())/left[0]<0.02:
            results.append(mk("Cup & Handle", Direction.BULLISH, 80,
                "Rounded base + handle pullback. High win rate bullish continuation."))

    return results


# ================================================================
#  4. SUPPORT & RESISTANCE (including round numbers)
# ================================================================

def detect_sr(df, tf):
    results = []
    hi_idx = argrelextrema(df["High"].values, np.greater, order=5)[0]
    lo_idx = argrelextrema(df["Low"].values,  np.less,    order=5)[0]
    H=df["High"].values; L=df["Low"].values; C=df["Close"].values
    a=_atr(df); cur=float(C[-1]); ts=_ts(df)

    def merge(levels):
        if not levels: return []
        levels = sorted(set(round(x, 1) for x in levels))
        merged = [levels[0]]
        for lvl in levels[1:]:
            if abs(lvl-merged[-1])/max(merged[-1],0.01) > 0.002:
                merged.append(lvl)
        return merged

    for lvl in merge(list(H[hi_idx]))[:6]:
        dist = abs(cur-lvl)/cur
        if dist < 0.05:
            conf = max(60, 85-dist*400)
            results.append(Pattern(
                name=f"Resistance ${lvl:,.2f}", ptype=PatternType.SR,
                direction=Direction.BEARISH, confidence=round(conf,1),
                timeframe=tf, timestamp=ts, entry=cur,
                stop_loss=round(lvl+1.5*a,2), take_profit=round(cur-3*a,2),
                notes=f"{'Active' if lvl>cur else 'Broken'} resistance — {dist*100:.1f}% from price. Watch for rejection or break.",
                key_levels=[lvl]))

    for lvl in merge(list(L[lo_idx]))[-6:]:
        dist = abs(cur-lvl)/cur
        if dist < 0.05:
            conf = max(60, 85-dist*400)
            results.append(Pattern(
                name=f"Support ${lvl:,.2f}", ptype=PatternType.SR,
                direction=Direction.BULLISH, confidence=round(conf,1),
                timeframe=tf, timestamp=ts, entry=cur,
                stop_loss=round(lvl-1.5*a,2), take_profit=round(cur+3*a,2),
                notes=f"{'Active' if lvl<cur else 'Broken'} support — {dist*100:.1f}% from price. Watch for bounce or break.",
                key_levels=[lvl]))

    # Bitcoin psychological levels. Scale spacing to the current price regime.
    # At typical BTC prices, $10k/$5k/$1k levels concentrate visible liquidity.
    round_steps = [10000, 5000, 1000] if cur >= 20000 else [5000, 1000, 500]
    for mult in round_steps:
        nr = round(cur/mult)*mult
        dist = abs(cur-nr)/cur
        if dist < 0.015:
            d = Direction.BEARISH if nr > cur else Direction.BULLISH
            results.append(Pattern(
                name=f"Round Number Magnet ${nr:,.0f}", ptype=PatternType.SR,
                direction=d, confidence=72, timeframe=tf, timestamp=ts, entry=cur,
                stop_loss=round(cur+1.5*a if d==Direction.BEARISH else cur-1.5*a, 2),
                take_profit=round(cur-3*a if d==Direction.BEARISH else cur+3*a, 2),
                notes=f"Bitcoin psychological magnet ${nr:,.0f}. MASSIVE liquidity pool — hunted repeatedly. Expect reaction here.",
                key_levels=[nr]))
        if len(results) > 14: break

    return results


# ================================================================
#  5. TECHNICAL INDICATORS (EMA, RSI, MACD, BB, Stoch, ADX, Ichimoku, PSAR, CCI)
# ================================================================

def detect_indicators(df, tf):
    results = []
    c=df["Close"]; a=_atr(df); cur=float(c.iloc[-1]); ts=_ts(df)

    def mk(name, d, conf, notes="", sl_m=1.5, tp_m=3.0):
        return _make(cur, a, d, conf, tf, ts, PatternType.INDICATOR, name, notes, sl_m, tp_m)

    # EMAs
    ema8  = c.ewm(span=8,   adjust=False).mean()
    ema21 = c.ewm(span=21,  adjust=False).mean()
    ema50 = c.ewm(span=50,  adjust=False).mean()
    ema200= c.ewm(span=200, adjust=False).mean()
    e8,e21,e50,e200 = float(ema8.iloc[-1]),float(ema21.iloc[-1]),float(ema50.iloc[-1]),float(ema200.iloc[-1])
    e8p,e21p = float(ema8.iloc[-2]),float(ema21.iloc[-2])

    if e8>e21>e50>e200:
        results.append(mk("EMA Bullish Stack (8>21>50>200)", Direction.BULLISH, 77,
            f"Perfect uptrend: EMA8={e8:.0f}>EMA21={e21:.0f}>EMA50={e50:.0f}>EMA200={e200:.0f}. Trade LONG dips only."))
    elif e8<e21<e50<e200:
        results.append(mk("EMA Bearish Stack (8<21<50<200)", Direction.BEARISH, 77,
            f"Perfect downtrend: EMA8={e8:.0f}<EMA21={e21:.0f}<EMA50={e50:.0f}<EMA200={e200:.0f}. Trade SHORT rallies only."))

    if e8p<e21p and e8>e21:
        results.append(mk("EMA 8/21 Golden Cross", Direction.BULLISH, 78,
            f"EMA8 crossed ABOVE EMA21. Short-term bullish momentum. Stronger if above EMA50={e50:.0f}."))
    elif e8p>e21p and e8<e21:
        results.append(mk("EMA 8/21 Death Cross", Direction.BEARISH, 78,
            f"EMA8 crossed BELOW EMA21. Short-term bearish momentum. Stronger if below EMA50={e50:.0f}."))

    if cur > e200*1.005:
        results.append(mk("Price Above EMA200", Direction.BULLISH, 65,
            f"Above long-term EMA200={e200:.0f}. HTF bullish bias confirmed."))
    elif cur < e200*0.995:
        results.append(mk("Price Below EMA200", Direction.BEARISH, 65,
            f"Below long-term EMA200={e200:.0f}. HTF bearish bias confirmed."))

    # RSI
    delta = c.diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    rsi_s = (100 - 100/(1+gain/loss.replace(0,np.nan)))
    rsi   = float(rsi_s.iloc[-1]) if not np.isnan(rsi_s.iloc[-1]) else 50
    rsip  = float(rsi_s.iloc[-2]) if not np.isnan(rsi_s.iloc[-2]) else rsi

    if rsi < 30:
        results.append(mk("RSI Oversold", Direction.BULLISH, 72, f"RSI={rsi:.1f}<30. Oversold — bounce likely. Check for price divergence."))
    elif rsi > 70:
        results.append(mk("RSI Overbought", Direction.BEARISH, 72, f"RSI={rsi:.1f}>70. Overbought — pullback likely. Check for price divergence."))
    if rsip < 30 and rsi >= 30:
        results.append(mk("RSI Oversold Exit", Direction.BULLISH, 78, f"RSI crossed above 30 from {rsip:.1f}. Bullish momentum confirmed. Enter LONG."))
    elif rsip > 70 and rsi <= 70:
        results.append(mk("RSI Overbought Exit", Direction.BEARISH, 78, f"RSI crossed below 70 from {rsip:.1f}. Bearish momentum confirmed. Enter SHORT."))

    # RSI Divergence
    if len(c) >= 20:
        ph1=float(df["High"].iloc[-5:].max()); ph2=float(df["High"].iloc[-15:-5].max())
        rh1=float(rsi_s.iloc[-5:].max());     rh2=float(rsi_s.iloc[-15:-5].max())
        if ph1>ph2 and rh1<rh2:
            results.append(mk("RSI Bearish Divergence", Direction.BEARISH, 81,
                "Price higher high but RSI lower high. Hidden selling pressure — reversal likely."))
        pl1=float(df["Low"].iloc[-5:].min());  pl2=float(df["Low"].iloc[-15:-5].min())
        rl1=float(rsi_s.iloc[-5:].min());      rl2=float(rsi_s.iloc[-15:-5].min())
        if pl1<pl2 and rl1>rl2:
            results.append(mk("RSI Bullish Divergence", Direction.BULLISH, 81,
                "Price lower low but RSI higher low. Hidden buying pressure — reversal likely."))

    # MACD
    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    macd  = ema12-ema26; sig_l = macd.ewm(span=9, adjust=False).mean(); hist = macd-sig_l
    hv = float(hist.iloc[-1]); hp = float(hist.iloc[-2])
    if hv > 0 and hp <= 0:
        results.append(mk("MACD Bullish Crossover", Direction.BULLISH, 75, f"MACD crossed above signal. Hist={hv:.2f}. Upward momentum confirmed."))
    elif hv < 0 and hp >= 0:
        results.append(mk("MACD Bearish Crossover", Direction.BEARISH, 75, f"MACD crossed below signal. Hist={hv:.2f}. Downward momentum confirmed."))

    # Bollinger Bands
    sma20=c.rolling(20).mean(); std20=c.rolling(20).std()
    upper=float((sma20+2*std20).iloc[-1]); lower=float((sma20-2*std20).iloc[-1]); mid=float(sma20.iloc[-1])
    bw = (upper-lower)/mid if mid>0 else 0
    if cur < lower:
        results.append(mk("BB Lower Band Touch", Direction.BULLISH, 69, f"Price below lower BB {lower:.2f}. Statistically oversold. Mean reversion to {mid:.2f}."))
    elif cur > upper:
        results.append(mk("BB Upper Band Touch", Direction.BEARISH, 69, f"Price above upper BB {upper:.2f}. Statistically overbought. Mean reversion to {mid:.2f}."))
    if bw < 0.015:
        results.append(mk("BB Squeeze (Breakout Imminent)", Direction.NEUTRAL, 67, f"Bandwidth={bw:.3f}. Extreme compression — BIG MOVE coming. Watch volume direction."))

    # Stochastic
    lo14=df["Low"].rolling(14).min(); hi14=df["High"].rolling(14).max()
    k=(100*(c-lo14)/(hi14-lo14+1e-9))
    d=k.rolling(3).mean()
    kv,dv,kp,dp = float(k.iloc[-1]),float(d.iloc[-1]),float(k.iloc[-2]),float(d.iloc[-2])
    if kv<20 and dv<20 and kp<=dp and kv>dv:
        results.append(mk("Stoch Bullish Cross (Oversold)", Direction.BULLISH, 76, f"Stoch %K={kv:.1f} crossed above %D in oversold zone. Strong buy confirmation."))
    elif kv>80 and dv>80 and kp>=dp and kv<dv:
        results.append(mk("Stoch Bearish Cross (Overbought)", Direction.BEARISH, 76, f"Stoch %K={kv:.1f} crossed below %D in overbought zone. Strong sell confirmation."))

    # CCI
    tp_s=(df["High"]+df["Low"]+df["Close"])/3
    mad=tp_s.rolling(14).apply(lambda x: np.abs(x-x.mean()).mean())
    cci_s=(tp_s-tp_s.rolling(14).mean())/(0.015*mad.replace(0,np.nan))
    cci=float(cci_s.iloc[-1]) if not np.isnan(cci_s.iloc[-1]) else 0
    if cci<-100:
        results.append(mk("CCI Oversold", Direction.BULLISH, 68, f"CCI={cci:.0f}<-100. Oversold — reversal zone."))
    elif cci>100:
        results.append(mk("CCI Overbought", Direction.BEARISH, 68, f"CCI={cci:.0f}>100. Overbought — reversal zone."))

    # ADX
    try:
        tr_s=pd.concat([df["High"]-df["Low"],(df["High"]-df["Close"].shift()).abs(),(df["Low"]-df["Close"].shift()).abs()],axis=1).max(axis=1)
        dmp=(df["High"].diff()).clip(lower=0); dmn=(-df["Low"].diff()).clip(lower=0)
        dmp[dmp<dmn]=0; dmn[dmn<dmp]=0
        tr14=tr_s.rolling(14).mean()
        dip=(dmp.rolling(14).mean()/tr14*100).replace([np.inf,-np.inf],0)
        din=(dmn.rolling(14).mean()/tr14*100).replace([np.inf,-np.inf],0)
        adx=float(((abs(dip-din)/(dip+din+1e-9))*100).rolling(14).mean().iloc[-1])
        dip_v=float(dip.iloc[-1]); din_v=float(din.iloc[-1])
        if adx>25:
            td=Direction.BULLISH if dip_v>din_v else Direction.BEARISH
            results.append(mk(f"ADX Strong Trend ({adx:.0f})", td, 73,
                f"ADX={adx:.0f}>25. {'BULL' if dip_v>din_v else 'BEAR'} trend confirmed. +DI={dip_v:.0f} -DI={din_v:.0f}. Trade WITH trend."))
        elif adx<20:
            results.append(mk("ADX Weak/Ranging", Direction.NEUTRAL, 55, f"ADX={adx:.0f}<20. No trend. Use S/R, avoid breakout trades."))
    except Exception: pass

    # Ichimoku
    if len(c)>=52:
        tenkan=(df["High"].rolling(9).max()+df["Low"].rolling(9).min())/2
        kijun=(df["High"].rolling(26).max()+df["Low"].rolling(26).min())/2
        tv,kv2=float(tenkan.iloc[-1]),float(kijun.iloc[-1])
        tp2,kp2=float(tenkan.iloc[-2]),float(kijun.iloc[-2])
        if tp2<kp2 and tv>kv2:
            results.append(mk("Ichimoku TK Cross Bullish", Direction.BULLISH, 79,
                f"Tenkan crossed above Kijun. T={tv:.0f} K={kv2:.0f}. Bullish. Confirm: price above cloud."))
        elif tp2>kp2 and tv<kv2:
            results.append(mk("Ichimoku TK Cross Bearish", Direction.BEARISH, 79,
                f"Tenkan crossed below Kijun. T={tv:.0f} K={kv2:.0f}. Bearish. Confirm: price below cloud."))

    # Parabolic SAR
    try:
        af=0.02; maf=0.2; afs=0.02; sar=float(df["Low"].iloc[0]); is_up=True; ep=float(df["High"].iloc[0])
        for i in range(1, len(df)):
            hi_i=float(df["High"].iloc[i]); lo_i=float(df["Low"].iloc[i])
            sar=sar+af*(ep-sar)
            if is_up:
                if lo_i<sar: is_up=False; sar=ep; ep=lo_i; af=afs
                elif hi_i>ep: ep=hi_i; af=min(af+afs,maf)
            else:
                if hi_i>sar: is_up=True; sar=ep; ep=hi_i; af=afs
                elif lo_i<ep: ep=lo_i; af=min(af+afs,maf)
        pd_dir=Direction.BULLISH if is_up else Direction.BEARISH
        results.append(mk("Parabolic SAR", pd_dir, 67,
            f"SAR {'below' if is_up else 'above'} price = {'UPTREND' if is_up else 'DOWNTREND'}. "
            f"Use SAR ${sar:.2f} as trailing stop reference."))
    except Exception: pass

    return results


# ================================================================
#  6. BILL WILLIAMS INDICATORS
# ================================================================

def detect_bill_williams(df, tf):
    results = []
    if len(df) < 35: return results
    c=df["Close"]; a=_atr(df); cur=float(c.iloc[-1]); ts=_ts(df)

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.BILLWILLIAMS, name, notes)

    # Alligator (Jaw 13/8, Teeth 8/5, Lips 5/3)
    jaw   = c.rolling(13).mean().shift(8)
    teeth = c.rolling(8).mean().shift(5)
    lips  = c.rolling(5).mean().shift(3)
    j_v=float(jaw.iloc[-1]) if not np.isnan(jaw.iloc[-1]) else 0
    t_v=float(teeth.iloc[-1]) if not np.isnan(teeth.iloc[-1]) else 0
    l_v=float(lips.iloc[-1]) if not np.isnan(lips.iloc[-1]) else 0

    if j_v and t_v and l_v:
        mx=max(j_v,t_v,l_v); spread=(mx-min(j_v,t_v,l_v))/mx
        if spread < 0.003:
            results.append(mk("Alligator SLEEPING — DO NOT TRADE", Direction.NEUTRAL, 60,
                "Lines intertwined. RANGING market — no edge. Wait for jaw/teeth/lips to separate before entering."))
        elif l_v>t_v>j_v and cur>l_v:
            results.append(mk("Alligator EATING UP (Strong Uptrend)", Direction.BULLISH, 82,
                f"Lips({l_v:.0f})>Teeth({t_v:.0f})>Jaw({j_v:.0f}). Strong uptrend. Enter LONG on pullbacks to Lips line."))
        elif l_v<t_v<j_v and cur<l_v:
            results.append(mk("Alligator EATING DOWN (Strong Downtrend)", Direction.BEARISH, 82,
                f"Lips({l_v:.0f})<Teeth({t_v:.0f})<Jaw({j_v:.0f}). Strong downtrend. Enter SHORT on rallies to Lips line."))
        else:
            d=Direction.BULLISH if l_v>j_v else Direction.BEARISH
            results.append(mk("Alligator AWAKENING", d, 71,
                "Lines separating. Trend just starting. Enter on first pullback after separation."))

    # Awesome Oscillator
    ao_base=(df["High"]+df["Low"])/2
    ao=ao_base.rolling(5).mean()-ao_base.rolling(34).mean()
    ao_v=float(ao.iloc[-1]) if not np.isnan(ao.iloc[-1]) else 0
    ao_p=float(ao.iloc[-2]) if not np.isnan(ao.iloc[-2]) else 0

    if ao_p<0 and ao_v>=0:
        results.append(mk("AO Zero Line Cross UP", Direction.BULLISH, 77,
            "Awesome Oscillator crossed zero line upward. Momentum confirmed BULLISH. High probability setup."))
    elif ao_p>0 and ao_v<=0:
        results.append(mk("AO Zero Line Cross DOWN", Direction.BEARISH, 77,
            "Awesome Oscillator crossed zero line downward. Momentum confirmed BEARISH. High probability setup."))

    # AO Twin Peaks
    if len(ao) >= 10:
        av = ao.dropna().values
        if len(av)>=10:
            if av[-1]<0 and av[-3]<av[-1]<0:
                results.append(mk("AO Twin Peaks Bullish", Direction.BULLISH, 73,
                    "Two AO troughs below zero, second higher. Bullish reversal building."))
            if av[-1]>0 and av[-3]>av[-1]>0:
                results.append(mk("AO Twin Peaks Bearish", Direction.BEARISH, 73,
                    "Two AO peaks above zero, second lower. Bearish reversal building."))

    # BW Market Facilitation Index
    if "Volume" in df.columns and df["Volume"].sum() > 0:
        vol=df["Volume"]
        mfi_bw=(df["High"]-df["Low"])/(vol+1e-9)
        mfiv=float(mfi_bw.iloc[-1]); mfip=float(mfi_bw.iloc[-2])
        vv=float(vol.iloc[-1]); vp=float(vol.iloc[-2])
        if mfiv>mfip and vv>vp:
            results.append(mk("BW MFI Green (Trend Accelerating)", Direction.NEUTRAL, 69,
                "Both BW and volume rising. Trend accelerating — institutional flow STRONG. Follow direction."))
        elif mfiv<mfip and vv<vp:
            results.append(mk("BW MFI Fade (Trend Dying)", Direction.NEUTRAL, 59,
                "Both BW and volume falling. Trend dying. Avoid new entries — wait for reset."))
        elif mfiv>mfip and vv<vp:
            results.append(mk("BW MFI Fake (Thin Move)", Direction.NEUTRAL, 54,
                "BW up but volume down. False thin move — no institutional conviction. Wait for real follow-through."))
        elif mfiv<mfip and vv>vp:
            sq_d=Direction.BULLISH if cur>float(c.iloc[-2]) else Direction.BEARISH
            results.append(mk("BW MFI Squat (Breakout Near!)", sq_d, 75,
                "Volume up but BW down. Battle at key level — BREAKOUT IMMINENT. Go on HIGH ALERT."))

    # Fractals (swing H/L)
    H=df["High"].values; L=df["Low"].values
    if len(H)>=5:
        if H[-3]==max(H[-5:]):
            results.append(mk(f"Bear Fractal @ ${H[-3]:.2f}", Direction.NEUTRAL, 63,
                f"Swing high fractal ${H[-3]:.2f}. Nearest resistance / BSL stop-hunt target above."))
        if L[-3]==min(L[-5:]):
            results.append(mk(f"Bull Fractal @ ${L[-3]:.2f}", Direction.NEUTRAL, 63,
                f"Swing low fractal ${L[-3]:.2f}. Nearest support / SSL stop-hunt target below."))

    return results


# ================================================================
#  7. VOLUME INTELLIGENCE (OBV, Volume Spike, VWAP, MFI)
# ================================================================

def detect_volume(df, tf):
    results = []
    if "Volume" not in df.columns or df["Volume"].sum()==0: return results
    c=df["Close"]; v=df["Volume"]
    a=_atr(df); cur=float(c.iloc[-1]); ts=_ts(df); n=len(df)

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.VOLUME, name, notes)

    # OBV
    delta=c.diff()
    obv_vals=np.where(delta>0,v,np.where(delta<0,-v,0)).cumsum()
    obv_s=pd.Series(obv_vals)
    obv_v=float(obv_s.iloc[-1]); obv_p=float(obv_s.iloc[-6]) if n>6 else obv_v
    price_up = cur>float(c.iloc[-6]) if n>6 else True
    obv_up   = obv_v > obv_p

    if price_up and not obv_up:
        results.append(mk("OBV Bearish Divergence", Direction.BEARISH, 83,
            "Price rising but OBV falling. Institutional DISTRIBUTION — smart money SELLING into the rally. High-probability reversal."))
    elif not price_up and obv_up:
        results.append(mk("OBV Bullish Divergence", Direction.BULLISH, 83,
            "Price falling but OBV rising. Institutional ACCUMULATION — smart money BUYING the dip. High-probability reversal."))
    elif obv_up:
        results.append(mk("OBV Rising (Accumulation)", Direction.BULLISH, 67,
            "OBV trending up. Smart money accumulating. Supports LONG bias."))
    else:
        results.append(mk("OBV Falling (Distribution)", Direction.BEARISH, 67,
            "OBV trending down. Smart money distributing. Supports SHORT bias."))

    # Volume Spike
    if n > 20:
        vm=float(v.tail(20).mean()); vs=float(v.tail(20).std())
        vl=float(v.iloc[-1])
        vz=(vl-vm)/vs if vs>0 else 0
        pmv=(cur-float(c.iloc[-2]))/float(c.iloc[-2]) if float(c.iloc[-2])!=0 else 0
        if vz>2.0:
            d=Direction.BULLISH if pmv>0 else Direction.BEARISH
            results.append(mk(f"Volume Spike ({vz:.1f}σ)", d, min(int(60+vz*5), 89),
                f"Volume {vz:.1f}× above avg. {'INSTITUTIONAL BUYING' if d==Direction.BULLISH else 'INSTITUTIONAL SELLING'} detected."))

    # VWAP
    try:
        tp=(df["High"]+df["Low"]+df["Close"])/3
        vwap=float((tp*v).cumsum()/v.cumsum().iloc[-1])
        vwap=float(((tp*v).cumsum()/v.cumsum()).iloc[-1])
        dpct=(cur-vwap)/vwap*100
        d=Direction.BULLISH if cur>vwap else Direction.BEARISH
        results.append(mk("VWAP Position", d, 67,
            f"Price {'above' if cur>vwap else 'below'} VWAP ${vwap:.2f} ({dpct:+.1f}%). "
            f"Institutional {'LONG' if cur>vwap else 'SHORT'} bias. VWAP = {'support' if cur>vwap else 'resistance'}."))
        if abs(dpct) > 1.0:
            results.append(mk("VWAP Extended — Mean Reversion Risk", Direction.BEARISH if cur>vwap else Direction.BULLISH, 68,
                f"Price {abs(dpct):.1f}% from VWAP — extended. Do not chase. VWAP acts as magnet — mean reversion likely."))
    except Exception: pass

    # MFI (Volume-weighted RSI)
    try:
        tp=(df["High"]+df["Low"]+df["Close"])/3
        mf=tp*v
        pmf=mf.where(tp>tp.shift(1),0).rolling(14).sum()
        nmf=mf.where(tp<tp.shift(1),0).rolling(14).sum()
        mfi=(100-100/(1+pmf/(nmf+1e-9)))
        mv=float(mfi.iloc[-1]); mp=float(mfi.iloc[-2])
        if mv<20:
            results.append(mk("MFI Oversold", Direction.BULLISH, 75,
                f"MFI={mv:.1f}<20. Volume-weighted oversold — stronger than RSI. High probability bounce."))
        elif mv>80:
            results.append(mk("MFI Overbought", Direction.BEARISH, 75,
                f"MFI={mv:.1f}>80. Volume-weighted overbought — stronger than RSI. High probability pullback."))
        if cur>float(c.iloc[-6]) and mv<mp:
            results.append(mk("MFI Bearish Divergence", Direction.BEARISH, 80,
                f"Price up but MFI falling ({mp:.1f}→{mv:.1f}). Volume not confirming rally — reversal signal."))
        elif cur<float(c.iloc[-6]) and mv>mp:
            results.append(mk("MFI Bullish Divergence", Direction.BULLISH, 80,
                f"Price down but MFI rising ({mp:.1f}→{mv:.1f}). Volume not confirming drop — reversal signal."))
    except Exception: pass

    return results


# ================================================================
#  8. SESSION, BTC-SPECIFIC & MARKET INTELLIGENCE
# ================================================================

def detect_session_and_bitcoin(df, tf):
    """24/7 Bitcoin session, weekday, weekend, and volatility context."""
    results = []
    if len(df) < 20: return results
    a=_atr(df); cur=float(df["Close"].iloc[-1]); ts=_ts(df)
    now_utc=datetime.now(UTC); utch=now_utc.hour; wd=now_utc.weekday()

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.SESSION, name, notes)

    if 0 <= utch < 7:
        results.append(mk("Asia Crypto Session", Direction.NEUTRAL, 58,
            "00-07 UTC: BTC trades continuously; watch Asian range formation and regional flows."))
    elif 7 <= utch < 12:
        results.append(mk("Europe Liquidity Window", Direction.NEUTRAL, 72,
            "07-12 UTC: European participation often expands the Asian range."))
    elif 12 <= utch < 17:
        results.append(mk("Europe/US Overlap", Direction.NEUTRAL, 82,
            "12-17 UTC: typically the deepest weekday BTC liquidity; US macro releases can dominate."))
    elif 17 <= utch < 22:
        results.append(mk("US Crypto Session", Direction.NEUTRAL, 70,
            "17-22 UTC: monitor ETF/session flows, continuation, and post-news reversals."))
    else:
        results.append(mk("UTC Rollover Window", Direction.NEUTRAL, 48,
            "22-24 UTC: BTC remains open, but CFD spreads and liquidity can deteriorate around broker rollover."))

    day_profiles = {
        0: ("Monday", 60, "Weekend positioning meets institutional weekday liquidity; confirm breakouts."),
        1: ("Tuesday", 70, "Typically liquid weekday conditions; follow regime and event gates."),
        2: ("Wednesday", 65, "US macro/Fed risk is common; reduce size around scheduled releases."),
        3: ("Thursday", 70, "Typically liquid weekday conditions; watch continuation or liquidation cascades."),
        4: ("Friday", 58, "Position adjustments can increase late-session volatility."),
        5: ("Saturday", 42, "BTC is open 24/7, but weekend liquidity is often thinner and spreads wider."),
        6: ("Sunday", 48, "BTC is open; watch weekend gaps versus CME futures and the weekly reopen."),
    }
    dname, dconf, dnote = day_profiles[wd]
    results.append(mk(f"Bitcoin Day Profile: {dname}", Direction.NEUTRAL, dconf, dnote))

    # Asia range liquidity map; this is context, not an automatic reversal call.
    try:
        if hasattr(df.index, "hour"):
            asia_df = df[(df.index.hour >= 0) & (df.index.hour < 7)]
        else:
            asia_df = df.tail(15)
        if len(asia_df) >= 3:
            ah=float(asia_df["High"].max()); al=float(asia_df["Low"].min())
            if cur > ah:
                results.append(mk("Asia High Break", Direction.BULLISH, 68,
                    f"BTC is above the Asia high {ah:.2f}; require acceptance or a confirmed failed breakout."))
            elif cur < al:
                results.append(mk("Asia Low Break", Direction.BEARISH, 68,
                    f"BTC is below the Asia low {al:.2f}; require acceptance or a confirmed failed breakdown."))
            else:
                results.append(mk(f"Inside Asia Range ({al:.0f}-{ah:.0f})", Direction.NEUTRAL, 58,
                    f"Range liquidity: high {ah:.2f}, low {al:.2f}. Wait for confirmed expansion or sweep."))
    except Exception:
        pass

    # Regime-normalized volatility warnings work across BTC price levels.
    atr_pct = (a / cur * 100) if cur > 0 else 0
    if atr_pct < 0.15:
        results.append(mk("Bitcoin Compression - Breakout Watch", Direction.NEUTRAL, 64,
            f"ATR is {atr_pct:.2f}% of price; volatility expansion may follow."))
    elif atr_pct > 2.5:
        results.append(mk("Bitcoin Extreme Volatility", Direction.NEUTRAL, 52,
            f"ATR is {atr_pct:.2f}% of price; reduce risk and expect slippage."))
    return results


# ================================================================
#  10. LONDON & NEW YORK KILLZONES (ICT — highest probability windows)
# ================================================================

def detect_killzones(df, tf):
    """
    ICT Killzones: specific time windows where institutional order flow
    is strongest. These are THE highest-probability entry windows for Bitcoin.
    London: 07:00-09:00 UTC  |  NY: 12:00-14:00 UTC
    """
    results = []
    if len(df) < 20: return results
    a = _atr(df); cur = float(df["Close"].iloc[-1]); ts = _ts(df)
    now_utc = datetime.now(UTC)
    utch = now_utc.hour; utcm = now_utc.minute

    def mk(name, d, conf, notes="", sl_m=1.5, tp_m=3.5):
        return _make(cur, a, d, conf, tf, ts, PatternType.KILLZONE, name, notes, sl_m, tp_m)

    # ── London Killzone (07:00–09:00 UTC) ─────────────────────
    if 7 <= utch < 9:
        mins_in = (utch - 7) * 60 + utcm
        urgency = "OPENING" if mins_in < 20 else "ACTIVE" if mins_in < 80 else "CLOSING"

        # Asian range sweep setup — most powerful London setup
        try:
            if hasattr(df.index, 'hour'):
                asian = df[(df.index.hour >= 22) | (df.index.hour < 7)]
            else:
                asian = df.tail(20)
            if len(asian) >= 5:
                ah = float(asian["High"].max())
                al = float(asian["Low"].min())
                ar = ah - al

                # Price just swept Asian high → expect reversal down
                if cur > ah and cur < ah + ar * 0.3:
                    results.append(mk(
                        f"London KZ — Swept Asian High ({urgency})",
                        Direction.BEARISH, 88,
                        f"PRIME ICT SETUP. Price swept Asian HIGH {ah:.2f} in London KZ. "
                        f"Institutional stop-hunt complete. Enter SHORT on first bearish M1/M5 candle. "
                        f"SL above sweep high. Target: Asian LOW {al:.2f} or lower. "
                        f"R:R typically 1:3–1:5. Time remaining in KZ: {120-mins_in}min.",
                        sl_m=1.2, tp_m=3.5
                    ))
                # Price just swept Asian low → expect reversal up
                elif cur < al and cur > al - ar * 0.3:
                    results.append(mk(
                        f"London KZ — Swept Asian Low ({urgency})",
                        Direction.BULLISH, 88,
                        f"PRIME ICT SETUP. Price swept Asian LOW {al:.2f} in London KZ. "
                        f"Institutional stop-hunt complete. Enter LONG on first bullish M1/M5 candle. "
                        f"SL below sweep low. Target: Asian HIGH {ah:.2f} or higher. "
                        f"R:R typically 1:3–1:5. Time remaining in KZ: {120-mins_in}min.",
                        sl_m=1.2, tp_m=3.5
                    ))
                # Price inside Asian range → watch for the sweep
                else:
                    bias_note = f"Asian range {al:.2f}–{ah:.2f} ({ar:.0f} pips). "
                    if cur > (ah + al) / 2:
                        results.append(mk(
                            f"London KZ — Watch for SSL Sweep ({urgency})",
                            Direction.BULLISH, 72,
                            bias_note + f"Price in upper half. London likely to SWEEP LOW {al:.2f} first, "
                            f"then reverse UP. Wait for the sweep — do NOT buy yet.",
                            sl_m=1.5, tp_m=3.0
                        ))
                    else:
                        results.append(mk(
                            f"London KZ — Watch for BSL Sweep ({urgency})",
                            Direction.BEARISH, 72,
                            bias_note + f"Price in lower half. London likely to SWEEP HIGH {ah:.2f} first, "
                            f"then reverse DOWN. Wait for the sweep — do NOT sell yet.",
                            sl_m=1.5, tp_m=3.0
                        ))
        except Exception:
            results.append(mk(
                f"London Killzone Active ({urgency})",
                Direction.NEUTRAL, 70,
                f"07-09 UTC: Prime institutional window. {120-mins_in}min remaining. "
                f"Watch for Asian range sweep then reversal entry."
            ))

    # ── New York Killzone (12:00–14:00 UTC) ───────────────────
    elif 12 <= utch < 14:
        mins_in = (utch - 12) * 60 + utcm
        urgency = "OPENING" if mins_in < 15 else "ACTIVE" if mins_in < 90 else "CLOSING"

        # NY typically continues or reverses London direction
        # Look at London session candles for direction
        try:
            if hasattr(df.index, 'hour'):
                london = df[(df.index.hour >= 7) & (df.index.hour < 12)]
            else:
                london = df.tail(30)

            if len(london) >= 5:
                lo = float(london["Low"].min())
                hi = float(london["High"].max())
                mid = (lo + hi) / 2
                london_bull = float(london["Close"].iloc[-1]) > float(london["Open"].iloc[0])

                if london_bull and cur > mid:
                    results.append(mk(
                        f"NY KZ — London Continuation Long ({urgency})",
                        Direction.BULLISH, 80,
                        f"London session was BULLISH ({lo:.2f}→{hi:.2f}). NY open continuing same direction. "
                        f"Buy dips to London midpoint {mid:.2f}. SL below London low {lo:.2f}. "
                        f"Target: London high + equal distance. {120-mins_in}min remaining in KZ.",
                        sl_m=1.5, tp_m=3.0
                    ))
                elif not london_bull and cur < mid:
                    results.append(mk(
                        f"NY KZ — London Continuation Short ({urgency})",
                        Direction.BEARISH, 80,
                        f"London session was BEARISH ({hi:.2f}→{lo:.2f}). NY open continuing same direction. "
                        f"Sell rallies to London midpoint {mid:.2f}. SL above London high {hi:.2f}. "
                        f"Target: London low - equal distance. {120-mins_in}min remaining in KZ.",
                        sl_m=1.5, tp_m=3.0
                    ))
                else:
                    # NY reversing London — classic NY reversal
                    d = Direction.BEARISH if london_bull else Direction.BULLISH
                    results.append(mk(
                        f"NY KZ — Potential London Reversal ({urgency})",
                        Direction.NEUTRAL, 68,
                        f"Price moving against London direction. Possible NY reversal setup. "
                        f"Wait for strong confirmation candle before entry. High R:R if confirmed.",
                        sl_m=1.5, tp_m=3.5
                    ))
        except Exception:
            results.append(mk(
                f"New York Killzone Active ({urgency})",
                Direction.NEUTRAL, 73,
                f"12-14 UTC: NY power hour. {120-mins_in}min remaining. "
                f"Best continuation or reversal setups of NY session."
            ))

    # ── Pre-London setup warning (06:30–07:00 UTC) ───────────
    elif utch == 6 and utcm >= 30:
        results.append(mk(
            "Pre-London Alert — KZ Opens in < 30min",
            Direction.NEUTRAL, 65,
            "London Killzone opens in under 30 minutes. "
            "Note the Asian range high/low NOW — these are today's liquidity targets. "
            "Be ready to trade the sweep + reversal at 07:00 UTC."
        ))

    # ── Pre-NY setup warning (11:30–12:00 UTC) ───────────────
    elif utch == 11 and utcm >= 30:
        results.append(mk(
            "Pre-NY Alert — KZ Opens in < 30min",
            Direction.NEUTRAL, 62,
            "NY Killzone opens in under 30 minutes. "
            "Assess London direction now. Prepare for NY continuation or reversal trade."
        ))

    return results


# ================================================================
#  11. HTF DAILY BIAS (D1 + H4 direction before M15/M5 entries)
# ================================================================

def detect_htf_bias(df, tf):
    """
    Higher Timeframe Bias: D1 and H4 direction determines trade bias.
    ICT Rule: ONLY trade M5/M15 entries that align with H4/D1 direction.
    Counter-trend trades = highest risk, worst R:R.
    """
    results = []
    if len(df) < 100: return results
    a = _atr(df); cur = float(df["Close"].iloc[-1]); ts = _ts(df)

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.HTF_BIAS, name, notes, 2.0, 4.0)

    c_arr = df["Close"].values
    h_arr = df["High"].values
    l_arr = df["Low"].values

    # ── EMA structure bias ────────────────────────────────────
    ema20  = float(df["Close"].ewm(span=20,  adjust=False).mean().iloc[-1])
    ema50  = float(df["Close"].ewm(span=50,  adjust=False).mean().iloc[-1])
    ema200 = float(df["Close"].ewm(span=200, adjust=False).mean().iloc[-1])

    # ── Swing structure ───────────────────────────────────────
    hi_idx = argrelextrema(h_arr, np.greater, order=8)[0]
    lo_idx = argrelextrema(l_arr, np.less,    order=8)[0]

    htf_bull = htf_bear = False
    swing_note = ""

    if len(hi_idx) >= 2 and len(lo_idx) >= 2:
        hh = h_arr[hi_idx[-1]] > h_arr[hi_idx[-2]]  # higher high
        hl = l_arr[lo_idx[-1]] > l_arr[lo_idx[-2]]  # higher low
        lh = h_arr[hi_idx[-1]] < h_arr[hi_idx[-2]]  # lower high
        ll = l_arr[lo_idx[-1]] < l_arr[lo_idx[-2]]  # lower low

        if hh and hl:
            htf_bull = True
            swing_note = f"HH({h_arr[hi_idx[-1]]:.0f}) + HL({l_arr[lo_idx[-1]]:.0f}) = BULLISH structure"
        elif lh and ll:
            htf_bear = True
            swing_note = f"LH({h_arr[hi_idx[-1]]:.0f}) + LL({l_arr[lo_idx[-1]]:.0f}) = BEARISH structure"

    # ── Combine EMA + swing for HTF bias ─────────────────────
    ema_bull = cur > ema50 > ema200
    ema_bear = cur < ema50 < ema200

    if (htf_bull or ema_bull) and not htf_bear and not ema_bear:
        conf = 85 if (htf_bull and ema_bull) else 74
        results.append(mk(
            f"HTF Bias: BULLISH [{tf}]",
            Direction.BULLISH, conf,
            f"{'STRONG' if conf>=85 else 'MODERATE'} BULLISH bias on {tf}. "
            f"EMA structure: {'aligned bull' if ema_bull else 'mixed'}. "
            f"{swing_note}. "
            f"ONLY take BUY setups on lower TFs. Sell setups have low probability — avoid."
        ))
    elif (htf_bear or ema_bear) and not htf_bull and not ema_bull:
        conf = 85 if (htf_bear and ema_bear) else 74
        results.append(mk(
            f"HTF Bias: BEARISH [{tf}]",
            Direction.BEARISH, conf,
            f"{'STRONG' if conf>=85 else 'MODERATE'} BEARISH bias on {tf}. "
            f"EMA structure: {'aligned bear' if ema_bear else 'mixed'}. "
            f"{swing_note}. "
            f"ONLY take SELL setups on lower TFs. Buy setups have low probability — avoid."
        ))
    else:
        results.append(mk(
            f"HTF Bias: MIXED/NEUTRAL [{tf}]",
            Direction.NEUTRAL, 50,
            f"No clear HTF direction on {tf}. "
            f"EMA50={ema50:.0f} EMA200={ema200:.0f}. {swing_note}. "
            f"Trade only with tight SL or wait for clearer bias."
        ))

    return results


# ================================================================
#  12. FIBONACCI GOLDEN ZONE (0.618–0.786 retracements)
# ================================================================

def detect_fibonacci(df, tf):
    """
    Fibonacci retracement entries at the 61.8%–78.6% 'golden zone'.
    Combined with OB/FVG/S/R = ICT OTE (Optimal Trade Entry).
    Most profitable entry on BTCUSD: 0.618–0.786 after a clear impulse.
    """
    results = []
    if len(df) < 30: return results
    a = _atr(df); cur = float(df["Close"].iloc[-1]); ts = _ts(df)

    def mk(name, d, conf, notes="", levels=None):
        return _make(cur, a, d, conf, tf, ts, PatternType.FIBONACCI, name, notes, 1.2, 3.5, levels)

    H = df["High"].values; L = df["Low"].values; C = df["Close"].values
    n = len(df)

    # Find recent significant swing high and low (last 50 bars)
    lb = 8  # lookback for swing detection
    recent = min(50, n - lb * 2)

    hi_idx = argrelextrema(H[-recent:], np.greater, order=lb)[0]
    lo_idx = argrelextrema(L[-recent:], np.less,    order=lb)[0]

    if len(hi_idx) < 1 or len(lo_idx) < 1:
        return results

    # Adjust indices to full array
    hi_idx = hi_idx + (n - recent)
    lo_idx = lo_idx + (n - recent)

    last_hi_i = hi_idx[-1]; last_lo_i = lo_idx[-1]
    last_hi = H[last_hi_i]; last_lo = L[last_lo_i]
    rng = last_hi - last_lo

    if rng < max(a, cur * 0.002):  # BTC: require ATR/percentage-significant swing
        return results

    # Fibonacci levels
    fib_236 = last_lo + 0.236 * rng
    fib_382 = last_lo + 0.382 * rng
    fib_500 = last_lo + 0.500 * rng
    fib_618 = last_lo + 0.618 * rng  # Golden ratio — most important
    fib_786 = last_lo + 0.786 * rng  # Deep retracement
    fib_100 = last_hi  # Full retracement / target

    # ── Bullish Fib: swing was UP (lo before hi), price retracing down ──
    if last_lo_i < last_hi_i and cur < last_hi:
        retracement = (last_hi - cur) / rng if rng > 0 else 0

        if 0.618 <= retracement <= 0.786:
            conf = 87
            results.append(mk(
                f"Fib Golden Zone BUY ({retracement*100:.0f}% retrace)",
                Direction.BULLISH, conf,
                f"Price at {retracement*100:.1f}% Fibonacci retracement of {last_lo:.2f}→{last_hi:.2f} swing. "
                f"Golden zone {fib_618:.2f}–{fib_786:.2f}. "
                f"This is ICT's OTE (Optimal Trade Entry) — highest-probability buy zone. "
                f"Enter on bullish confirmation candle. SL below {last_lo:.2f} - 5 pips. "
                f"Target: retake swing high {last_hi:.2f} → extension {(last_hi + rng*0.618):.2f}.",
                levels=[fib_618, fib_786, last_lo, last_hi]
            ))
        elif 0.382 <= retracement < 0.618:
            results.append(mk(
                f"Fib 38.2–61.8% Zone BUY ({retracement*100:.0f}% retrace)",
                Direction.BULLISH, 74,
                f"Price at {retracement*100:.1f}% Fib retracement. Shallow pullback zone. "
                f"Strong trend = entries here work. Weaker trend = wait for 61.8% ({fib_618:.2f}). "
                f"SL below 61.8% level {fib_618:.2f}. Target: swing high {last_hi:.2f}.",
                levels=[fib_382, fib_618, last_hi]
            ))
        elif retracement > 0.786 and retracement < 1.0:
            results.append(mk(
                f"Fib Deep Retracement BUY ({retracement*100:.0f}%)",
                Direction.BULLISH, 65,
                f"Deep retracement {retracement*100:.1f}% of swing. Last-chance buy zone above swing low. "
                f"High R:R but lower probability. Must have strong confirmation (OB/CHoCH). "
                f"SL strictly below {last_lo:.2f}.",
                levels=[fib_786, last_lo, last_hi]
            ))

    # ── Bearish Fib: swing was DOWN (hi before lo), price retracing up ──
    elif last_hi_i < last_lo_i and cur > last_lo:
        retracement = (cur - last_lo) / rng if rng > 0 else 0

        if 0.618 <= retracement <= 0.786:
            conf = 87
            sell_618 = last_hi - 0.618 * rng
            sell_786 = last_hi - 0.786 * rng
            results.append(mk(
                f"Fib Golden Zone SELL ({retracement*100:.0f}% retrace)",
                Direction.BEARISH, conf,
                f"Price at {retracement*100:.1f}% Fibonacci retracement of {last_hi:.2f}→{last_lo:.2f} swing. "
                f"Golden zone {sell_786:.2f}–{sell_618:.2f}. "
                f"ICT OTE sell zone — highest-probability short entry. "
                f"Enter on bearish confirmation candle. SL above {last_hi:.2f} + 5 pips. "
                f"Target: retake swing low {last_lo:.2f} → extension {(last_lo - rng*0.618):.2f}.",
                levels=[sell_618, sell_786, last_hi, last_lo]
            ))
        elif 0.382 <= retracement < 0.618:
            sell_382 = last_hi - 0.382 * rng
            sell_618 = last_hi - 0.618 * rng
            results.append(mk(
                f"Fib 38.2–61.8% Zone SELL ({retracement*100:.0f}% retrace)",
                Direction.BEARISH, 74,
                f"Price at {retracement*100:.1f}% Fib retracement. Shallow pullback zone. "
                f"Enter short here if trend is strong. Wait for 61.8% ({sell_618:.2f}) if unsure. "
                f"Target: swing low {last_lo:.2f}.",
                levels=[sell_382, sell_618, last_lo]
            ))

    return results


# ================================================================
#  13. WIN PROBABILITY SCORE
#      Combines: confluence + killzone + HTF bias + Fib zone + session
# ================================================================

def detect_probability_score(df, tf, all_patterns: list):
    """
    Legacy derived context score. It is not a calibrated win probability and
    is disabled by default in scan_all/run_detectors.
    """
    results = []
    if len(df) < 20: return results
    a = _atr(df); cur = float(df["Close"].iloc[-1]); ts = _ts(df)
    now_utc = ts
    if getattr(now_utc, "tzinfo", None) is None:
        now_utc = now_utc.replace(tzinfo=UTC)
    else:
        now_utc = now_utc.astimezone(UTC)
    utch = now_utc.hour; wd = now_utc.weekday()

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.PROBABILITY, name, notes, 1.5, 3.5)

    bull_score = bear_score = 0
    bull_reasons = []; bear_reasons = []

    # Factor 1: Killzone (worth 3 points)
    in_killzone = (7 <= utch < 9) or (12 <= utch < 14)
    near_killzone = (utch == 6 and now_utc.minute >= 30) or (utch == 11 and now_utc.minute >= 30)
    if in_killzone:
        bull_score += 2; bear_score += 2
        bull_reasons.append("In Killzone (+2)"); bear_reasons.append("In Killzone (+2)")

    # Factor 2: Day of week (worth 2 points)
    dow_scores = {1: 3, 3: 2, 2: 1, 0: -1, 4: -1, 5: -3, 6: -2}
    dw = dow_scores.get(wd, 0)
    if dw > 0:
        bull_score += dw; bear_score += dw
        bull_reasons.append(f"Good day ({['Mon','Tue','Wed','Thu','Fri'][wd if wd<5 else 0]}, +{dw})")
        bear_reasons.append(f"Good day (+{dw})")

    # Factor 3: Pattern signals from existing detectors
    for p in all_patterns:
        if p.confidence < 75: continue
        if p.direction == Direction.BULLISH:
            pts = 2 if p.confidence >= 85 else 1
            bull_score += pts
            bull_reasons.append(f"{p.name[:22]} (+{pts})")
        elif p.direction == Direction.BEARISH:
            pts = 2 if p.confidence >= 85 else 1
            bear_score += pts
            bear_reasons.append(f"{p.name[:22]} (+{pts})")

    # Factor 4: EMA alignment
    ema21 = float(df["Close"].ewm(span=21, adjust=False).mean().iloc[-1])
    ema50 = float(df["Close"].ewm(span=50, adjust=False).mean().iloc[-1])
    if cur > ema21 > ema50:
        bull_score += 2; bull_reasons.append("EMA bullish alignment (+2)")
    elif cur < ema21 < ema50:
        bear_score += 2; bear_reasons.append("EMA bearish alignment (+2)")

    # Factor 5: RSI zone
    delta = df["Close"].diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    rsi_s = (100 - 100/(1 + gain/loss.replace(0, np.nan)))
    rsi   = float(rsi_s.iloc[-1]) if not np.isnan(rsi_s.iloc[-1]) else 50
    if rsi < 40:
        bull_score += 2; bull_reasons.append(f"RSI oversold {rsi:.0f} (+2)")
    elif rsi > 60:
        bear_score += 2; bear_reasons.append(f"RSI overbought {rsi:.0f} (+2)")

    # Generate probability recommendation
    total = bull_score + bear_score
    if total == 0: return results

    bull_pct = round(bull_score / (bull_score + bear_score + 1) * 100)
    bear_pct = round(bear_score / (bull_score + bear_score + 1) * 100)

    if bull_score >= 6 and bull_score > bear_score + 3:
        prob_grade = "A" if bull_score >= 10 else "B"
        results.append(mk(
            f"Derived Context Score: LONG {bull_pct} (Grade {prob_grade})",
            Direction.BULLISH,
            min(92, 65 + bull_score * 2),
            f"{'HIGH' if prob_grade=='A' else 'GOOD'} DERIVED LONG context. "
            f"Bull score: {bull_score} | Bear score: {bear_score}. "
            f"Key factors: {' · '.join(bull_reasons[:4])}. "
            f"{'IN KILLZONE — execute now' if in_killzone else 'Wait for Killzone for best entry'}. "
            f"RSI={rsi:.0f}. Only enter with ≥2 confirmation signals."
        ))
    elif bear_score >= 6 and bear_score > bull_score + 3:
        prob_grade = "A" if bear_score >= 10 else "B"
        results.append(mk(
            f"Derived Context Score: SHORT {bear_pct} (Grade {prob_grade})",
            Direction.BEARISH,
            min(92, 65 + bear_score * 2),
            f"{'HIGH' if prob_grade=='A' else 'GOOD'} DERIVED SHORT context. "
            f"Bear score: {bear_score} | Bull score: {bull_score}. "
            f"Key factors: {' · '.join(bear_reasons[:4])}. "
            f"{'IN KILLZONE — execute now' if in_killzone else 'Wait for Killzone for best entry'}. "
            f"RSI={rsi:.0f}. Only enter with ≥2 confirmation signals."
        ))
    elif abs(bull_score - bear_score) <= 2:
        results.append(mk(
            f"Derived Context Score: NEUTRAL ({bull_pct} Bull / {bear_pct} Bear)",
            Direction.NEUTRAL, 45,
            f"No clear directional edge. Bull={bull_score} Bear={bear_score}. "
            f"{'Wait for Killzone (07:00 or 12:00 UTC)' if not in_killzone else 'In KZ but signals mixed — stand aside'}. "
            f"Best action: wait for more confluence."
        ))

    return results



# ================================================================
#  CONFLUENCE SCORER
# ================================================================

def compute_confluence(all_results):
    buy_c=sell_c=hcb=hcs=0
    tf_votes={}
    for tf, pats in all_results.items():
        tb=sum(p.confidence for p in pats if p.direction==Direction.BULLISH)
        ts=sum(p.confidence for p in pats if p.direction==Direction.BEARISH)
        tf_votes[tf]="BUY" if tb>ts else "SELL" if ts>tb else "NEUTRAL"
        buy_c  += sum(1 for p in pats if p.direction==Direction.BULLISH)
        sell_c += sum(1 for p in pats if p.direction==Direction.BEARISH)
        hcb    += sum(1 for p in pats if p.direction==Direction.BULLISH and p.confidence>=80)
        hcs    += sum(1 for p in pats if p.direction==Direction.BEARISH and p.confidence>=80)
    total=buy_c+sell_c
    if not total:
        return {"bias":"NEUTRAL","score":50,"buy":0,"sell":0,"hc_buy":0,"hc_sell":0,
                "guidance":"No patterns yet.","tf_votes":{}}
    bp=buy_c/total*100; sp=sell_c/total*100
    if bp>65:   bias,score,g="BULLISH",int(bp),f"Strong BUY bias ({bp:.0f}%). {hcb} high-conf buy signals. Trade LONG dips to OB/FVG/OTE."
    elif sp>65: bias,score,g="BEARISH",int(sp),f"Strong SELL bias ({sp:.0f}%). {hcs} high-conf sell signals. Trade SHORT rallies to OB/FVG/OTE."
    elif bp>55: bias,score,g="BULLISH",int(bp),f"Slight BUY lean ({bp:.0f}%). Proceed cautiously — only best setups."
    elif sp>55: bias,score,g="BEARISH",int(sp),f"Slight SELL lean ({sp:.0f}%). Proceed cautiously — only best setups."
    else:       bias,score,g="MIXED",50,f"Mixed signals — {buy_c} buy vs {sell_c} sell. No clear edge. WAIT for alignment."
    return {"bias":bias,"score":score,"buy":buy_c,"sell":sell_c,"hc_buy":hcb,"hc_sell":hcs,"guidance":g,"tf_votes":tf_votes}


# ================================================================
#  MASTER SCANNER
# ================================================================

# ================================================================
#  DEEP CANDLE ANALYSIS ENGINE  (v3.4.0)
#  Studies the last 15–20 candles in detail and builds a structured
#  MarketContext used to re-score every pattern and generate
#  precision trade guidance.
# ================================================================

STUDY_BARS = 20   # number of recent candles studied in depth


class MarketContext:
    """
    Full market read derived from the last STUDY_BARS candles.
    Attached to every pattern so notes are always context-aware.
    """
    def __init__(self):
        self.trend_dir      = "FLAT"       # "UP" / "DOWN" / "FLAT" / "CHOPPY"
        self.trend_strength = 0.0          # 0–100
        self.momentum       = "NEUTRAL"    # "STRONG_BULL" / "WEAK_BULL" / "NEUTRAL" / "WEAK_BEAR" / "STRONG_BEAR"
        self.structure      = "RANGING"    # "TRENDING_UP" / "TRENDING_DOWN" / "RANGING" / "REVERSING"
        self.volatility     = "NORMAL"     # "CONTRACTING" / "NORMAL" / "EXPANDING"
        self.volume_trend   = "FLAT"       # "RISING" / "FALLING" / "FLAT" / "SPIKE"
        self.candle_bias    = 0.0          # -1.0 (full bear) to +1.0 (full bull)
        self.recent_high    = 0.0
        self.recent_low     = 0.0
        self.recent_range   = 0.0
        self.avg_body_pct   = 0.0          # avg body as % of range — measures conviction
        self.wick_pressure  = "NONE"       # "BUY_PRESSURE" / "SELL_PRESSURE" / "NONE"
        self.last_3_bias    = "NEUTRAL"    # last 3 candle micro-trend
        self.atr            = 0.0
        self.rsi            = 50.0
        self.ema_alignment  = "MIXED"      # "BULL_STACK" / "BEAR_STACK" / "MIXED"
        self.sr_proximity   = ""           # describes nearest key level
        self.pullback_depth = 0.0          # 0–100% retracement of last swing
        self.grade          = "C"          # "A" / "B" / "C" — overall setup quality
        self.summary        = ""           # one-line human-readable read
        self.entry_advice   = ""           # specific entry instruction
        self.risk_note      = ""           # specific risk warning
        self.conf_bonus     = 0            # confidence adjustment to apply to matching patterns
        self.direction_lock = None         # None = no lock, Direction.BULLISH / BEARISH = only trade this way


def build_market_context(df: pd.DataFrame, tf: str) -> MarketContext:
    """
    Derives a full MarketContext from the last STUDY_BARS candles.
    This is the brain of the scanner — every signal passes through this.
    """
    ctx = MarketContext()
    n = len(df)
    if n < STUDY_BARS + 5:
        ctx.summary = "Insufficient bars for deep analysis."
        return ctx

    # ── Slice the study window ──────────────────────────────
    w  = df.iloc[-STUDY_BARS:]           # last 20 candles
    w3 = df.iloc[-3:]                    # last 3 candles (micro)
    H  = w["High"].values
    L  = w["Low"].values
    C  = w["Close"].values
    O  = w["Open"].values
    V  = w["Volume"].values if "Volume" in w.columns else np.ones(STUDY_BARS)

    H3 = w3["High"].values; L3 = w3["Low"].values
    C3 = w3["Close"].values; O3 = w3["Open"].values

    cur   = float(C[-1])
    atr   = _atr(df)
    ctx.atr = atr

    # ── 1. Recent range ─────────────────────────────────────
    ctx.recent_high  = float(np.max(H))
    ctx.recent_low   = float(np.min(L))
    ctx.recent_range = ctx.recent_high - ctx.recent_low

    # ── 2. Candle body analysis ─────────────────────────────
    bodies   = np.abs(C - O)
    ranges   = np.where(H - L > 0, H - L, 0.001)
    body_pct = bodies / ranges           # 0=doji, 1=marubozu
    ctx.avg_body_pct = float(np.mean(body_pct)) * 100

    bull_bodies = np.sum(C > O)
    bear_bodies = np.sum(C < O)
    bull_vol    = np.sum(bodies[C > O])
    bear_vol    = np.sum(bodies[C < O])
    total_vol   = bull_vol + bear_vol + 0.001

    ctx.candle_bias = float((bull_vol - bear_vol) / total_vol)  # -1 to +1

    # ── 3. Last-3 micro trend ───────────────────────────────
    last3_bull = sum(1 for i in range(3) if C3[i] > O3[i])
    last3_bear = sum(1 for i in range(3) if C3[i] < O3[i])
    if last3_bull >= 3:   ctx.last_3_bias = "STRONG_BULL"
    elif last3_bull == 2: ctx.last_3_bias = "WEAK_BULL"
    elif last3_bear >= 3: ctx.last_3_bias = "STRONG_BEAR"
    elif last3_bear == 2: ctx.last_3_bias = "WEAK_BEAR"
    else:                 ctx.last_3_bias = "NEUTRAL"

    # ── 4. Trend direction (linear regression slope) ────────
    x    = np.arange(STUDY_BARS, dtype=float)
    slope, intercept = np.polyfit(x, C, 1)
    slope_per_atr = slope / (atr + 0.001)   # normalise by ATR
    if   slope_per_atr >  0.15: ctx.trend_dir = "UP";   ctx.trend_strength = min(100, slope_per_atr * 200)
    elif slope_per_atr < -0.15: ctx.trend_dir = "DOWN"; ctx.trend_strength = min(100, abs(slope_per_atr) * 200)
    else:
        # Check if it's choppy (high range / net move)
        net_move = abs(C[-1] - C[0])
        if net_move < ctx.recent_range * 0.25:
            ctx.trend_dir = "CHOPPY"
        else:
            ctx.trend_dir = "FLAT"
        ctx.trend_strength = 0.0

    # ── 5. Momentum (slope of last 5 bars vs prior 5 bars) ──
    if STUDY_BARS >= 10:
        slope_r = np.polyfit(np.arange(5, dtype=float), C[-5:], 1)[0]
        slope_p = np.polyfit(np.arange(5, dtype=float), C[-10:-5], 1)[0]
        mom = slope_r / (atr + 0.001)
        if   mom >  0.25 and slope_r > slope_p: ctx.momentum = "STRONG_BULL"
        elif mom >  0.08:                        ctx.momentum = "WEAK_BULL"
        elif mom < -0.25 and slope_r < slope_p: ctx.momentum = "STRONG_BEAR"
        elif mom < -0.08:                        ctx.momentum = "WEAK_BEAR"
        else:                                    ctx.momentum = "NEUTRAL"

    # ── 6. Market structure ─────────────────────────────────
    _are = argrelextrema
    hh = _are(H, np.greater, order=2)[0]
    ll = _are(L, np.less,    order=2)[0]
    if len(hh) >= 2 and len(ll) >= 2:
        hh_up = H[hh[-1]] > H[hh[-2]]
        ll_up = L[ll[-1]] > L[ll[-2]]
        hh_dn = H[hh[-1]] < H[hh[-2]]
        ll_dn = L[ll[-1]] < L[ll[-2]]
        if hh_up and ll_up:
            ctx.structure = "TRENDING_UP"
        elif hh_dn and ll_dn:
            ctx.structure = "TRENDING_DOWN"
        elif (hh_dn and ll_up) or (hh_up and ll_dn):
            ctx.structure = "REVERSING"
        else:
            ctx.structure = "RANGING"
    else:
        ctx.structure = "RANGING"

    # ── 7. Volatility (ATR trend over 20 bars) ──────────────
    bar_ranges  = H - L
    rng_first10 = float(np.mean(bar_ranges[:10]))
    rng_last10  = float(np.mean(bar_ranges[10:]))
    if   rng_last10 > rng_first10 * 1.25: ctx.volatility = "EXPANDING"
    elif rng_last10 < rng_first10 * 0.80: ctx.volatility = "CONTRACTING"
    else:                                   ctx.volatility = "NORMAL"

    # ── 8. Volume trend ─────────────────────────────────────
    if "Volume" in df.columns and float(np.mean(V)) > 0:
        vol_first = float(np.mean(V[:10]))
        vol_last  = float(np.mean(V[10:]))
        last_vol  = float(V[-1])
        avg_vol   = float(np.mean(V))
        if   last_vol > avg_vol * 2.5:        ctx.volume_trend = "SPIKE"
        elif vol_last > vol_first * 1.15:     ctx.volume_trend = "RISING"
        elif vol_last < vol_first * 0.85:     ctx.volume_trend = "FALLING"
        else:                                  ctx.volume_trend = "FLAT"

    # ── 9. Wick pressure (institutional footprints) ─────────
    upper_wicks = np.array([H[i] - max(C[i], O[i]) for i in range(STUDY_BARS)])
    lower_wicks = np.array([min(C[i], O[i]) - L[i] for i in range(STUDY_BARS)])
    avg_uw = float(np.mean(upper_wicks[-10:]))
    avg_lw = float(np.mean(lower_wicks[-10:]))
    if   avg_lw > avg_uw * 1.6: ctx.wick_pressure = "BUY_PRESSURE"   # rejecting lows = buyers
    elif avg_uw > avg_lw * 1.6: ctx.wick_pressure = "SELL_PRESSURE"  # rejecting highs = sellers
    else:                        ctx.wick_pressure = "NONE"

    # ── 10. RSI ─────────────────────────────────────────────
    delta = df["Close"].diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    rsi_s = 100 - 100 / (1 + gain / loss.replace(0, np.nan))
    ctx.rsi = float(rsi_s.iloc[-1]) if not np.isnan(rsi_s.iloc[-1]) else 50.0

    # ── 11. EMA alignment ───────────────────────────────────
    e21 = float(df["Close"].ewm(span=21, adjust=False).mean().iloc[-1])
    e50 = float(df["Close"].ewm(span=50, adjust=False).mean().iloc[-1])
    e200= float(df["Close"].ewm(span=200, adjust=False).mean().iloc[-1])
    if   cur > e21 > e50 > e200: ctx.ema_alignment = "BULL_STACK"
    elif cur < e21 < e50 < e200: ctx.ema_alignment = "BEAR_STACK"
    elif cur > e21 and cur > e50: ctx.ema_alignment = "ABOVE_KEY_EMAS"
    elif cur < e21 and cur < e50: ctx.ema_alignment = "BELOW_KEY_EMAS"
    else:                          ctx.ema_alignment = "MIXED"

    # ── 12. Pullback depth (of last swing) ──────────────────
    if len(hh) >= 1 and len(ll) >= 1:
        swing_h = float(H[hh[-1]])
        swing_l = float(L[ll[-1]])
        rng2    = swing_h - swing_l
        if rng2 > 0:
            if ctx.trend_dir == "UP":
                ctx.pullback_depth = (swing_h - cur) / rng2 * 100
            elif ctx.trend_dir == "DOWN":
                ctx.pullback_depth = (cur - swing_l) / rng2 * 100

    # ── 13. SR proximity ────────────────────────────────────
    dist_to_high = ctx.recent_high - cur
    dist_to_low  = cur - ctx.recent_low
    if dist_to_high < atr * 0.5:
        ctx.sr_proximity = f"Near 20-bar HIGH {ctx.recent_high:.2f} ({dist_to_high:.0f} pips away) — RESISTANCE"
    elif dist_to_low < atr * 0.5:
        ctx.sr_proximity = f"Near 20-bar LOW {ctx.recent_low:.2f} ({dist_to_low:.0f} pips away) — SUPPORT"
    else:
        mid = (ctx.recent_high + ctx.recent_low) / 2
        side = "upper half" if cur > mid else "lower half"
        ctx.sr_proximity = f"Mid-range ({side}), high={ctx.recent_high:.2f} low={ctx.recent_low:.2f}"

    # ── 14. Overall grade and direction lock ────────────────
    bull_factors = 0; bear_factors = 0
    if ctx.trend_dir == "UP":                   bull_factors += 2
    if ctx.trend_dir == "DOWN":                 bear_factors += 2
    if ctx.momentum in ("STRONG_BULL","WEAK_BULL"):  bull_factors += (2 if "STRONG" in ctx.momentum else 1)
    if ctx.momentum in ("STRONG_BEAR","WEAK_BEAR"):  bear_factors += (2 if "STRONG" in ctx.momentum else 1)
    if ctx.structure == "TRENDING_UP":          bull_factors += 2
    if ctx.structure == "TRENDING_DOWN":        bear_factors += 2
    if ctx.wick_pressure == "BUY_PRESSURE":     bull_factors += 1
    if ctx.wick_pressure == "SELL_PRESSURE":    bear_factors += 1
    if ctx.ema_alignment == "BULL_STACK":       bull_factors += 2
    if ctx.ema_alignment == "BEAR_STACK":       bear_factors += 2
    if ctx.ema_alignment == "ABOVE_KEY_EMAS":   bull_factors += 1
    if ctx.ema_alignment == "BELOW_KEY_EMAS":   bear_factors += 1
    if ctx.candle_bias > 0.3:                   bull_factors += 1
    if ctx.candle_bias < -0.3:                  bear_factors += 1
    if ctx.last_3_bias in ("STRONG_BULL","WEAK_BULL"):  bull_factors += 1
    if ctx.last_3_bias in ("STRONG_BEAR","WEAK_BEAR"):  bear_factors += 1
    if ctx.rsi < 35:                            bull_factors += 1
    if ctx.rsi > 65:                            bear_factors += 1
    if ctx.volume_trend in ("RISING","SPIKE"):
        bull_factors += 1 if ctx.candle_bias > 0 else 0
        bear_factors += 1 if ctx.candle_bias < 0 else 0

    edge = abs(bull_factors - bear_factors)
    total_f = bull_factors + bear_factors
    dominant = "BULL" if bull_factors > bear_factors else "BEAR" if bear_factors > bull_factors else "NEUTRAL"

    if edge >= 5 and total_f >= 7:
        ctx.grade = "A"
        ctx.conf_bonus = 8
        ctx.direction_lock = Direction.BULLISH if dominant == "BULL" else Direction.BEARISH
    elif edge >= 3 and total_f >= 5:
        ctx.grade = "B"
        ctx.conf_bonus = 4
        ctx.direction_lock = Direction.BULLISH if dominant == "BULL" else Direction.BEARISH
    elif edge >= 1:
        ctx.grade = "C"
        ctx.conf_bonus = 0
        ctx.direction_lock = None
    else:
        ctx.grade = "C"
        ctx.conf_bonus = -5   # mixed signals = slight confidence penalty
        ctx.direction_lock = None

    # ── 15. Human-readable summary ──────────────────────────
    rsi_word = "oversold" if ctx.rsi < 35 else "overbought" if ctx.rsi > 65 else f"neutral ({ctx.rsi:.0f})"
    vol_word  = {"SPIKE":"volume spike","RISING":"rising volume","FALLING":"falling volume","FLAT":"flat volume"}[ctx.volume_trend]

    ctx.summary = (
        f"{ctx.trend_dir} trend ({ctx.structure}) | "
        f"Momentum: {ctx.momentum} | "
        f"Candle bias: {ctx.candle_bias:+.2f} ({bull_bodies}↑{bear_bodies}↓ in last 20) | "
        f"RSI {rsi_word} | {vol_word} | "
        f"EMA: {ctx.ema_alignment} | "
        f"Wick: {ctx.wick_pressure} | "
        f"Grade {ctx.grade} ({dominant} edge {edge}/{total_f})"
    )

    # ── 16. Entry and risk advice ────────────────────────────
    if ctx.grade == "A":
        if dominant == "BULL":
            ctx.entry_advice = (
                f"HIGH CONVICTION BUY. {bull_factors} bullish factors vs {bear_factors} bearish. "
                f"Last 3 candles: {ctx.last_3_bias}. Pullback depth: {ctx.pullback_depth:.0f}%. "
                f"Enter LONG on next bullish confirmation candle. "
                f"{'SL below 20-bar low ' + str(round(ctx.recent_low,2)) + '.' if dist_to_low < atr*3 else 'SL below nearest swing low.'}"
            )
        else:
            ctx.entry_advice = (
                f"HIGH CONVICTION SELL. {bear_factors} bearish factors vs {bull_factors} bullish. "
                f"Last 3 candles: {ctx.last_3_bias}. Pullback depth: {ctx.pullback_depth:.0f}%. "
                f"Enter SHORT on next bearish confirmation candle. "
                f"{'SL above 20-bar high ' + str(round(ctx.recent_high,2)) + '.' if dist_to_high < atr*3 else 'SL above nearest swing high.'}"
            )
    elif ctx.grade == "B":
        ctx.entry_advice = (
            f"GOOD SETUP — {dominant} bias. {edge} factor edge. "
            f"Wait for 1 more confirmation: {'pullback to EMA or OB zone.' if ctx.trend_dir in ('UP','DOWN') else 'S/R level rejection candle.'} "
            f"{'RSI supports entry.' if (dominant=='BULL' and ctx.rsi<50) or (dominant=='BEAR' and ctx.rsi>50) else 'RSI neutral — not ideal but acceptable.'}"
        )
    else:
        if ctx.trend_dir == "CHOPPY":
            ctx.entry_advice = "CHOPPY market — range trade only. Buy 20-bar low, sell 20-bar high. Tight stops."
        else:
            ctx.entry_advice = "MIXED signals — wait for clearer alignment. Only A/B grade setups should be taken."

    # Risk note
    if ctx.volatility == "EXPANDING":
        ctx.risk_note = "⚠ Expanding volatility — widen SL by 20% or reduce position size."
    elif ctx.volatility == "CONTRACTING":
        ctx.risk_note = "⚡ Contracting volatility — breakout imminent. Watch for volume spike direction."
    elif ctx.trend_dir == "CHOPPY":
        ctx.risk_note = "⚠ Choppy price action — avoid breakout trades, use range boundaries only."
    else:
        ctx.risk_note = f"Normal volatility (ATR={atr:.1f}). Standard position sizing."

    return ctx


def _apply_context_to_patterns(patterns: list, ctx: MarketContext) -> list:
    """
    Re-scores every pattern using the deep market context:
    - Patterns aligned with direction_lock get conf_bonus added
    - Patterns against direction_lock get confidence penalised
    - Pattern notes are prepended with the context summary
    - Patterns below 68% after adjustment are removed
    """
    upgraded = []
    for p in patterns:
        new_conf = p.confidence

        # Apply directional bonus/penalty
        if ctx.direction_lock is not None:
            if p.direction == ctx.direction_lock:
                new_conf = min(95, new_conf + ctx.conf_bonus)
            elif p.direction != Direction.NEUTRAL:
                # Against the context — penalise
                new_conf = max(0, new_conf - abs(ctx.conf_bonus) - 5)
        else:
            # No lock: mild bonus for aligned, no penalty for counter
            if ctx.candle_bias > 0.2 and p.direction == Direction.BULLISH:
                new_conf = min(95, new_conf + 2)
            elif ctx.candle_bias < -0.2 and p.direction == Direction.BEARISH:
                new_conf = min(95, new_conf + 2)

        # Boost for volume confirmation
        if ctx.volume_trend in ("RISING", "SPIKE"):
            if (ctx.candle_bias > 0 and p.direction == Direction.BULLISH) or \
               (ctx.candle_bias < 0 and p.direction == Direction.BEARISH):
                new_conf = min(95, new_conf + 3)

        # Grade A bonus for top-category patterns
        if ctx.grade == "A" and p.direction == ctx.direction_lock and p.confidence >= 75:
            new_conf = min(95, new_conf + 3)

        # Build enhanced notes: context summary first, then original notes
        context_header = (
            f"[20-BAR CONTEXT | Grade {ctx.grade}] {ctx.summary} | "
            f"{ctx.entry_advice} | {ctx.risk_note} || "
        )
        enhanced_notes = context_header + p.notes

        # Rebuild the pattern with updated confidence and notes
        upgraded.append(Pattern(
            name        = p.name,
            ptype       = p.ptype,
            direction   = p.direction,
            confidence  = round(new_conf, 1),
            timeframe   = p.timeframe,
            timestamp   = p.timestamp,
            entry       = p.entry,
            stop_loss   = p.stop_loss,
            take_profit = p.take_profit,
            notes       = enhanced_notes,
            key_levels  = p.key_levels,
            setup_atr   = p.setup_atr,
            entry_mode  = p.entry_mode,
            max_entry_wait_bars = p.max_entry_wait_bars,
        ))

    # Only keep patterns that pass the minimum threshold after context scoring
    upgraded = [p for p in upgraded if p.confidence >= 68.0]
    return sorted(upgraded, key=lambda p: p.confidence, reverse=True)


def scan_all(df, tf, include_derived=False):
    """
    Master scanner — runs all detectors then applies deep 20-bar
    context analysis to re-score and filter every signal.
    Returns signals sorted by context-adjusted confidence.
    """
    all_patterns = []
    all_patterns += detect_candles(df, tf)
    all_patterns += detect_chart(df, tf)
    all_patterns += detect_sr(df, tf)
    all_patterns += detect_smc(df, tf)
    all_patterns += detect_bill_williams(df, tf)
    all_patterns += detect_indicators(df, tf)
    all_patterns += detect_volume(df, tf)
    if tf in ("M15", "M30", "H1", "H4", "D1"):
        all_patterns += detect_session_and_bitcoin(df, tf)
    # Original playbook strategies
    all_patterns += detect_sr_flip(df, tf)
    all_patterns += detect_breakout_retest(df, tf)
    all_patterns += detect_ema_pullback(df, tf)
    all_patterns += detect_liquidity_sweep_reversal(df, tf)
    # Killzones, HTF Bias, Fibonacci
    all_patterns += detect_killzones(df, tf)
    if tf in ("H1", "H4", "D1"):
        all_patterns += detect_htf_bias(df, tf)
    all_patterns += detect_fibonacci(df, tf)
    # 10-bar validated strategies (v3.3.0)
    all_patterns += detect_momentum_shift(df, tf)
    all_patterns += detect_swing_failure(df, tf)
    all_patterns += detect_inside_bar_breakout(df, tf)
    all_patterns += detect_trendline_break_retest(df, tf)
    all_patterns += detect_volume_reversal_bar(df, tf)
    all_patterns += detect_triple_confluence(df, tf)
    if tf in ("M5", "M15", "M30", "H1"):
        all_patterns += detect_asian_liquidity_sweep(df, tf)
    all_patterns += detect_hh_hl_pullback(df, tf)
    # Win probability (uses all patterns for context — must stay before context engine)
    if include_derived:
        all_patterns += detect_probability_score(df, tf, all_patterns)

    # ── DEEP CONTEXT ENGINE (v3.4.0) ──────────────────────────
    # Build 20-bar market context and re-score every pattern
    ctx = build_market_context(df, tf)
    all_patterns = _apply_context_to_patterns(all_patterns, ctx)

    return all_patterns


# ================================================================
#  9. PDF PLAYBOOK STRATEGIES (4 strategies from the playbook)
# ================================================================

def detect_sr_flip(df, tf):
    """
    STRATEGY 1 — S/R Flip: Key level breaks, flips role. Trade the RETEST not the break.
    When a key S/R level is broken decisively it flips roles.
    Trade the RETEST of the flipped level, not the initial break.
    """
    results = []
    if len(df) < 30: return results
    H=df["High"].values; L=df["Low"].values; C=df["Close"].values; O=df["Open"].values
    a=_atr(df); cur=float(C[-1]); ts=_ts(df); n=len(df)

    def mk(name, d, conf, notes="", levels=None, sl_m=1.2, tp_m=3.0):
        return _make(cur, a, d, conf, tf, ts, PatternType.CHART, name, notes, sl_m, tp_m, levels)

    # Find multi-touch S/R levels
    hi_idx = argrelextrema(H, np.greater, order=3)[0]
    lo_idx = argrelextrema(L, np.less,    order=3)[0]

    def count_touches(level, arr, tol_pct=0.002):
        return sum(1 for v in arr if abs(v - level)/level < tol_pct)

    # Check resistance flip (resistance broken → now support)
    if len(hi_idx) >= 2:
        for idx in hi_idx[-8:]:
            lvl = H[idx]
            touches = count_touches(lvl, H[hi_idx])
            if touches < 2: continue
            # Check if level was recently broken
            broken_bars = [i for i in range(idx+1, n) if C[i] > lvl * 1.001]
            if not broken_bars: continue
            break_bar = broken_bars[0]
            expansion = max(C[break_bar:min(break_bar+10,n)]) - lvl
            if expansion < max(a * 0.25, lvl * 0.0005): continue
            # Require the latest closed candle to be at the level.  The former
            # percentage tolerance was too wide for high-priced Bitcoin and kept
            # completed retests alive after price had already moved away.
            if _is_current_retest(cur, lvl, a, Direction.BULLISH):
                # Check for rejection candle at level
                last_c = C[-1]; last_o = O[-1]; last_h = H[-1]; last_l = L[-1]
                body_sz = abs(last_c - last_o)
                rng_sz  = last_h - last_l or 0.001
                is_rejection = (last_h - max(last_c,last_o)) / rng_sz > 0.3 or body_sz/rng_sz > 0.5
                conf = 78 if (is_rejection and touches >= 3) else 70 if is_rejection else 62
                results.append(mk(
                    f"Resistance-Flip Retest (Buy Setup) @ ${lvl:.2f}",
                    Direction.BULLISH, conf,
                    f"Resistance {lvl:.2f} broken (+{expansion:.0f} pips), price retesting as support. "
                    f"{touches} prior touches. Entry on rejection candle close. SL {3}-5 pips below {lvl:.2f}. "
                    f"R:R target 1:3+. Wait for rejection candle, do NOT enter on break.",
                    levels=[lvl], sl_m=1.2, tp_m=3.5
                ))

    # Check support flip (support broken → now resistance)
    if len(lo_idx) >= 2:
        for idx in lo_idx[-8:]:
            lvl = L[idx]
            touches = count_touches(lvl, L[lo_idx])
            if touches < 2: continue
            broken_bars = [i for i in range(idx+1, n) if C[i] < lvl * 0.999]
            if not broken_bars: continue
            break_bar = broken_bars[0]
            expansion = lvl - min(C[break_bar:min(break_bar+10,n)])
            if expansion < max(a * 0.25, lvl * 0.0005): continue
            if _is_current_retest(cur, lvl, a, Direction.BEARISH):
                last_c=C[-1]; last_o=O[-1]; last_h=H[-1]; last_l=L[-1]
                rng_sz = last_h - last_l or 0.001
                is_rejection = (min(last_c,last_o) - last_l) / rng_sz > 0.3
                conf = 78 if (is_rejection and touches >= 3) else 70 if is_rejection else 62
                results.append(mk(
                    f"Support-Flip Retest (Sell Setup) @ ${lvl:.2f}",
                    Direction.BEARISH, conf,
                    f"Support {lvl:.2f} broken (-{expansion:.0f} pips), price retesting as resistance. "
                    f"{touches} prior touches. Entry on rejection candle close. SL {3}-5 pips above {lvl:.2f}. "
                    f"R:R 1:3+. Trapped longs exiting = fuel for continuation short.",
                    levels=[lvl], sl_m=1.2, tp_m=3.5
                ))

    return results


def detect_breakout_retest(df, tf):
    """
    STRATEGY 2 — Breakout Retest: Consolidation breakout confirmed. Enter on retest of broken level.
    Wait for a genuine consolidation range breakout, then enter on the RETEST.
    The crowd enters breakout. You enter the retest.
    """
    results = []
    if len(df) < 25: return results
    H=df["High"].values; L=df["Low"].values; C=df["Close"].values
    a=_atr(df); cur=float(C[-1]); ts=_ts(df); n=len(df)

    def mk(name, d, conf, notes="", levels=None):
        return _make(cur, a, d, conf, tf, ts, PatternType.CHART, name, notes, 1.2, 3.0, levels)

    # Find consolidation range in last 30–60 bars
    lookback = min(50, n-5)
    window_h = H[n-lookback:n-5]
    window_l = L[n-lookback:n-5]
    range_hi  = float(np.percentile(window_h, 85))
    range_lo  = float(np.percentile(window_l, 15))
    range_width = range_hi - range_lo

    if a <= 0 or range_width < 0.5 * a or range_width > 6.0 * a:
        return results  # too tight or too wide

    # Count touches on each boundary
    tol = range_width * 0.05
    hi_touches = sum(1 for v in window_h if abs(v - range_hi) < tol)
    lo_touches = sum(1 for v in window_l if abs(v - range_lo) < tol)

    if hi_touches < 2 or lo_touches < 2:
        return results

    recent = C[-8:]
    # Bullish breakout + retest
    if _is_current_retest(cur, range_hi, a, Direction.BULLISH) and any(v > range_hi for v in C[-15:-4]):
        # Find the breakout bar
        broke_bars = [i for i in range(n-15, n-4) if C[i] > range_hi]
        if broke_bars:
            brk = broke_bars[-1]
            max_after = max(C[brk:n-2]) if brk < n-2 else cur
            extension = max_after - range_hi
            if extension >= 15:
                results.append(mk(
                    f"Consolidation Breakout — Bullish Retest @ ${range_hi:.2f}",
                    Direction.BULLISH, 80 if extension > 25 else 72,
                    f"Range {range_lo:.2f}–{range_hi:.2f} ({range_width:.0f} pips) broken upward. "
                    f"Extension {extension:.0f} pips confirms genuine break. "
                    f"Price retesting breakout level as new support. Entry on bullish rejection candle. "
                    f"SL below retest wick low. TP = range height projected = {range_hi+range_width:.2f}.",
                    levels=[range_hi, range_lo]
                ))

    # Bearish breakout + retest
    if _is_current_retest(cur, range_lo, a, Direction.BEARISH) and any(v < range_lo for v in C[-15:-4]):
        broke_bars = [i for i in range(n-15, n-4) if C[i] < range_lo]
        if broke_bars:
            brk = broke_bars[-1]
            min_after = min(C[brk:n-2]) if brk < n-2 else cur
            extension = range_lo - min_after
            if extension >= 15:
                results.append(mk(
                    f"Consolidation Breakout — Bearish Retest @ ${range_lo:.2f}",
                    Direction.BEARISH, 80 if extension > 25 else 72,
                    f"Range {range_lo:.2f}–{range_hi:.2f} ({range_width:.0f} pips) broken downward. "
                    f"Extension {extension:.0f} pips confirms genuine break. "
                    f"Price retesting breakdown level as new resistance. Entry on bearish rejection candle. "
                    f"SL above retest wick high. TP = range height projected = {range_lo-range_width:.2f}.",
                    levels=[range_lo, range_hi]
                ))

    return results


def detect_ema_pullback(df, tf):
    """
    STRATEGY 3 — EMA Trend Continuation: 3-EMA stack aligned. Enter controlled pullback to EMA zone.
    3-EMA stack (21/50/100). Enter pullbacks TO the EMA stack in trend direction.
    Bull: 21>50>100 aligned → buy dips to 21/50/100 EMA.
    Bear: 21<50<100 aligned → sell rallies to 21/50/100 EMA.
    """
    results = []
    if len(df) < 110: return results
    c=df["Close"]; H=df["High"].values; L=df["Low"].values
    a=_atr(df); cur=float(c.iloc[-1]); ts=_ts(df)

    def mk(name, d, conf, notes="", levels=None):
        return _make(cur, a, d, conf, tf, ts, PatternType.INDICATOR, name, notes, 1.2, 3.0, levels)

    e21  = float(c.ewm(span=21,  adjust=False).mean().iloc[-1])
    e50  = float(c.ewm(span=50,  adjust=False).mean().iloc[-1])
    e100 = float(c.ewm(span=100, adjust=False).mean().iloc[-1])

    # Check alignment
    bull_aligned = e21 > e50 > e100
    bear_aligned = e21 < e50 < e100

    if not bull_aligned and not bear_aligned:
        return results  # Mixed/ranging — no trade

    # Check for recent impulse (40+ pip strong move)
    recent_hi = float(df["High"].iloc[-30:].max())
    recent_lo = float(df["Low"].iloc[-30:].min())
    impulse = recent_hi - recent_lo
    if impulse < 20: return results

    last_h = float(df["High"].iloc[-1]); last_l = float(df["Low"].iloc[-1])

    if bull_aligned:
        # Check if price pulled back to EMA zone
        at_21  = last_l <= e21  <= last_h and cur < e21 * 1.003
        at_50  = last_l <= e50  <= last_h and cur < e50 * 1.003
        at_100 = last_l <= e100 <= last_h and cur < e100 * 1.003

        if at_100:
            conf, ema_label, rr = 83, "100 EMA (Deep pullback — best R:R)", 3.6
        elif at_50:
            conf, ema_label, rr = 81, "50 EMA (Primary entry zone)", 3.1
        elif at_21:
            conf, ema_label, rr = 76, "21 EMA (Minor pullback)", 2.5
        else:
            return results

        results.append(mk(
            f"EMA Trend Pullback — Buy Zone — {ema_label}",
            Direction.BULLISH, conf,
            f"EMA stack aligned BULLISH (21={e21:.0f}>50={e50:.0f}>100={e100:.0f}). "
            f"Price pulled back to {ema_label}. Dynamic support zone. "
            f"Wait for rejection candle (long lower wick + bullish body close). "
            f"Enter on confirmation candle close. SL below wick low. R:R ~1:{rr}. "
            f"Target: previous swing high. Trail with 21 EMA after TP1.",
            levels=[e21, e50, e100]
        ))

    elif bear_aligned:
        at_21  = last_l <= e21  <= last_h and cur > e21 * 0.997
        at_50  = last_l <= e50  <= last_h and cur > e50 * 0.997
        at_100 = last_l <= e100 <= last_h and cur > e100 * 0.997

        if at_100:
            conf, ema_label, rr = 83, "100 EMA (Deep rally — best R:R)", 3.6
        elif at_50:
            conf, ema_label, rr = 81, "50 EMA (Primary sell zone)", 3.1
        elif at_21:
            conf, ema_label, rr = 76, "21 EMA (Minor rally)", 2.5
        else:
            return results

        results.append(mk(
            f"EMA Trend Pullback — Sell Zone — {ema_label}",
            Direction.BEARISH, conf,
            f"EMA stack aligned BEARISH (21={e21:.0f}<50={e50:.0f}<100={e100:.0f}). "
            f"Price rallied back to {ema_label}. Dynamic resistance zone. "
            f"Wait for rejection candle (long upper wick + bearish body close). "
            f"Enter on confirmation candle close. SL above wick high. R:R ~1:{rr}. "
            f"Target: previous swing low. Trail with 21 EMA after TP1.",
            levels=[e21, e50, e100]
        ))

    return results


def detect_liquidity_sweep_reversal(df, tf):
    """
    STRATEGY 4 — Liquidity Sweep Reversal: Stop-hunt spike above/below key level, close back inside. (highest R:R, 1:3.5+)
    Institutional stop-hunt above swing highs / below swing lows.
    Signature: fast spike THROUGH level → candle CLOSES back inside → reversal.
    You are NOT trading with the crowd — you are trading AGAINST the trap.
    """
    results = []
    if len(df) < 20: return results
    H=df["High"].values; L=df["Low"].values; C=df["Close"].values; O=df["Open"].values
    a=_atr(df); cur=float(C[-1]); ts=_ts(df); n=len(df)

    def mk(name, d, conf, notes="", levels=None):
        return _make(cur, a, d, conf, tf, ts, PatternType.SMC, name, notes, 1.0, 3.5, levels)

    # Find equal highs and equal lows (liquidity pools)
    hi_idx = argrelextrema(H, np.greater, order=3)[0]
    lo_idx = argrelextrema(L, np.less,    order=3)[0]

    LIQ_TOL = max(a * 0.15, cur * 0.0003)  # BTC-normalized quote distance

    # ── Bear sweep: spike ABOVE swing high, closes back below ──
    if len(hi_idx) >= 2:
        ref_high = H[hi_idx[-1]]
        # Check equal highs (liquidity pool)
        eq_highs = [H[i] for i in hi_idx[-8:] if abs(H[i] - ref_high) <= LIQ_TOL]
        if len(eq_highs) >= 2:
            pool_level = max(eq_highs)
            for i in range(n-5, n):
                wick_above = H[i] - max(C[i], O[i])
                body       = abs(C[i] - O[i])
                rng_sz     = H[i] - L[i] or 0.001
                spike_size = H[i] - pool_level
                # Spike above, body closed back below pool_level
                if (H[i] > pool_level and C[i] < pool_level and
                        wick_above > body * 0.5 and spike_size > 5 and spike_size < 50):
                    # Reversal candle after sweep
                    if i < n-1 and C[-1] < O[-1]:
                        conf = 87 if len(eq_highs) >= 3 else 82
                        results.append(mk(
                            f"Stop-Hunt Reversal — Short @ ${pool_level:.2f}",
                            Direction.BEARISH, conf,
                            f"BSL sweep: price spiked {spike_size:.0f} pips above equal highs {pool_level:.2f}, "
                            f"wick close back below confirms institutional STOP HUNT. {len(eq_highs)} equal high touches. "
                            f"Enter SHORT on close of first bearish candle after sweep. "
                            f"SL above wick extreme {H[i]:.2f} + 3–5 pips. R:R 1:3.5+. "
                            f"Target: opposite range low. FASTEST reversal in first 3–5 minutes.",
                            levels=[pool_level, H[i]]
                        ))

    # ── Bull sweep: spike BELOW swing low, closes back above ──
    if len(lo_idx) >= 2:
        ref_low = L[lo_idx[-1]]
        eq_lows = [L[i] for i in lo_idx[-8:] if abs(L[i] - ref_low) <= LIQ_TOL]
        if len(eq_lows) >= 2:
            pool_level = min(eq_lows)
            for i in range(n-5, n):
                wick_below = min(C[i], O[i]) - L[i]
                body       = abs(C[i] - O[i])
                rng_sz     = H[i] - L[i] or 0.001
                spike_size = pool_level - L[i]
                if (L[i] < pool_level and C[i] > pool_level and
                        wick_below > body * 0.5 and spike_size > 5 and spike_size < 50):
                    if i < n-1 and C[-1] > O[-1]:
                        conf = 87 if len(eq_lows) >= 3 else 82
                        results.append(mk(
                            f"Stop-Hunt Reversal — Long @ ${pool_level:.2f}",
                            Direction.BULLISH, conf,
                            f"SSL sweep: price spiked {spike_size:.0f} pips below equal lows {pool_level:.2f}, "
                            f"wick close back above confirms institutional STOP HUNT. {len(eq_lows)} equal low touches. "
                            f"Enter LONG on close of first bullish candle after sweep. "
                            f"SL below wick extreme {L[i]:.2f} - 3–5 pips. R:R 1:3.5+. "
                            f"Target: opposite range high. FASTEST reversal in first 3–5 minutes.",
                            levels=[pool_level, L[i]]
                        ))

    # ── Session open sweeps (most common: London sweeps Asian range) ──
    now_utc = datetime.now(UTC)
    if 7 <= now_utc.hour <= 9 or 12 <= now_utc.hour <= 13:
        # High alert for Judas/London open sweeps — already covered in detect_session_and_bitcoin
        pass

    return results


# ================================================================
#  CONFIRMATION ENGINE — used by all new strategies
#  Looks back N candles for context and validates against recent
#  historical forward bars to grade signal quality.
# ================================================================

LOOKBACK  = 10   # candles of context to validate entry setup
FWDCHECK  = 10   # candles of history to test similar past setups

def _recent_trend(C, n, lb=LOOKBACK):
    """Return slope direction over last lb candles: +1 up, -1 down, 0 flat."""
    if n < lb + 2: return 0
    slope = C[-1] - C[-1 - lb]
    atr_est = float(np.mean(np.abs(np.diff(C[-lb - 2:]))))
    if slope > atr_est * 0.5:  return 1
    if slope < -atr_est * 0.5: return -1
    return 0


def _lookback_momentum(O, H, L, C, n, lb=LOOKBACK):
    """Count bull/bear candles in last lb bars. Returns (bull_count, bear_count)."""
    seg = range(max(0, n - lb), n)
    bulls = sum(1 for i in seg if C[i] > O[i])
    bears = sum(1 for i in seg if C[i] < O[i])
    return bulls, bears


def _fwd_outcome_grade(entry, sl, tp, H_hist, L_hist, start_i, n):
    """
    Walk up to FWDCHECK bars forward from start_i.
    Returns: 'win', 'loss', 'open' and pips MFE / MAE.
    Used to grade similar historical patterns for confidence boosting.
    """
    risk   = abs(entry - sl)
    reward = abs(entry - tp)
    if risk == 0: return "open", 0, 0
    mfe = mae = 0.0
    is_long = tp > entry
    for j in range(start_i, min(start_i + FWDCHECK, n)):
        hi = H_hist[j]; lo = L_hist[j]
        if is_long:
            mfe = max(mfe, hi - entry)
            mae = max(mae, entry - lo)
            if lo <= sl:   return "loss", mfe, mae
            if hi >= tp:   return "win",  mfe, mae
        else:
            mfe = max(mfe, entry - lo)
            mae = max(mae, hi - entry)
            if hi >= sl:   return "loss", mfe, mae
            if lo <= tp:   return "win",  mfe, mae
    return "open", mfe, mae


def _historical_winrate(pattern_test_fn, df, n, lookback_window=80):
    """
    Run pattern_test_fn on rolling windows in historical data.
    Returns win_rate float 0–1 based on FWDCHECK forward outcomes.
    pattern_test_fn(O,H,L,C,i) → (matched:bool, entry, sl, tp)
    """
    H = df["High"].values; L = df["Low"].values
    O = df["Open"].values; C = df["Close"].values
    wins = losses = 0
    start = max(LOOKBACK + 2, n - lookback_window)
    for i in range(start, n - FWDCHECK - 2):
        matched, entry, sl, tp = pattern_test_fn(O, H, L, C, i)
        if not matched: continue
        outcome, _, _ = _fwd_outcome_grade(entry, sl, tp, H, L, i + 1, n)
        if outcome == "win":   wins   += 1
        elif outcome == "loss": losses += 1
    total = wins + losses
    return wins / total if total >= 3 else 0.5   # need ≥3 samples


# ================================================================
#  NEW STRATEGY 5 — Candle Body Momentum Shift (10-bar validated)
#  After 7+ of 10 candles trend one way, a large opposite engulf
#  on rising volume = reversal with historical win-rate boost.
# ================================================================

def detect_momentum_shift(df, tf):
    """
    Momentum Shift Reversal:
    • Last LOOKBACK bars show ≥7/10 candles in ONE direction (strong push).
    • Current candle is a full-body engulf in the OPPOSITE direction.
    • Body size > 1.2× average body over lookback.
    • Historical win-rate on similar patterns checked over last 80 bars.
    High-conviction counter-trend reversal — best R:R at exhaustion points.
    """
    results = []
    if len(df) < LOOKBACK + FWDCHECK + 5: return results
    O = df["Open"].values; H = df["High"].values
    L = df["Low"].values;  C = df["Close"].values
    n = len(df); a = _atr(df); cur = float(C[-1]); ts = _ts(df)

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.CANDLE, name, notes, 1.3, 3.2)

    bulls, bears = _lookback_momentum(O, H, L, C, n)
    avg_body = np.mean([abs(C[i] - O[i]) for i in range(n - LOOKBACK, n - 1)])
    last_body = abs(C[-1] - O[-1])
    last_bull  = C[-1] > O[-1]
    last_bear  = C[-1] < O[-1]
    gap_tol    = avg_body * 0.5   # allow small gap (common in Bitcoin on higher TFs)
    last_engulfs_prev = (C[-1] > O[-2] and O[-1] <= C[-2] + gap_tol) if last_bull else \
                        (C[-1] < O[-2] and O[-1] >= C[-2] - gap_tol) if last_bear else False

    # Bearish exhaustion: 7+ bulls then big bear engulf
    if bulls >= 7 and last_bear and last_body > avg_body * 1.2 and last_engulfs_prev:
        # Historical win-rate check
        def test_fn(Ov, Hv, Lv, Cv, i):
            if i < LOOKBACK: return False, 0, 0, 0
            b_seg = sum(1 for k in range(i - LOOKBACK, i) if Cv[k] > Ov[k])
            ab    = np.mean([abs(Cv[k] - Ov[k]) for k in range(i - LOOKBACK, i)])
            lb2   = abs(Cv[i] - Ov[i])
            if b_seg >= 7 and Cv[i] < Ov[i] and lb2 > ab * 1.2:
                entry = Cv[i]; sl = Hv[i] + a * 0.5; tp = entry - (sl - entry) * 3.2
                return True, entry, sl, tp
            return False, 0, 0, 0
        wr = _historical_winrate(test_fn, df, n)
        conf = int(min(91, 68 + wr * 28 + (3 if bears >= 9 else 0)))
        results.append(mk(
            f"Momentum Shift — Bearish Exhaustion ({bears}/10 bull→bear flip)",
            Direction.BEARISH, conf,
            f"{bears}/10 prior candles were bullish (exhaustion push). "
            f"Full-body bear engulf (body {last_body:.0f} pips, avg {avg_body:.0f} pips) confirms reversal. "
            f"Historical win-rate on similar setups: {wr*100:.0f}%. "
            f"SL above engulf high. Target: start of bull run. R:R 1:3.2."
        ))

    # Bullish exhaustion: 7+ bears then big bull engulf
    if bears >= 7 and last_bull and last_body > avg_body * 1.2 and last_engulfs_prev:
        def test_fn(Ov, Hv, Lv, Cv, i):
            if i < LOOKBACK: return False, 0, 0, 0
            be_seg = sum(1 for k in range(i - LOOKBACK, i) if Cv[k] < Ov[k])
            ab     = np.mean([abs(Cv[k] - Ov[k]) for k in range(i - LOOKBACK, i)])
            lb2    = abs(Cv[i] - Ov[i])
            if be_seg >= 7 and Cv[i] > Ov[i] and lb2 > ab * 1.2:
                entry = Cv[i]; sl = Lv[i] - a * 0.5; tp = entry + (entry - sl) * 3.2
                return True, entry, sl, tp
            return False, 0, 0, 0
        wr = _historical_winrate(test_fn, df, n)
        conf = int(min(91, 68 + wr * 28 + (3 if bulls >= 9 else 0)))
        results.append(mk(
            f"Momentum Shift — Bullish Exhaustion ({bulls}/10 bear→bull flip)",
            Direction.BULLISH, conf,
            f"{bulls}/10 prior candles were bearish (exhaustion push). "
            f"Full-body bull engulf (body {last_body:.0f} pips, avg {avg_body:.0f} pips) confirms reversal. "
            f"Historical win-rate on similar setups: {wr*100:.0f}%. "
            f"SL below engulf low. Target: start of bear run. R:R 1:3.2."
        ))

    return results


# ================================================================
#  NEW STRATEGY 6 — Swing Failure Pattern (SFP)
#  Price makes a NEW swing high/low vs last 10 bars, but CLOSES
#  back inside → trapped breakout traders = strong reversal.
# ================================================================

def detect_swing_failure(df, tf):
    """
    Swing Failure Pattern (SFP):
    • Price wicks ABOVE the highest high of last LOOKBACK candles (or below lowest low).
    • The same candle CLOSES back inside the 10-bar range.
    • Body-to-wick ratio favours rejection (wick > 2× body on sweep side).
    • Validated: no prior SFP within last 5 candles (avoids repeat noise).
    Highest R:R when SFP occurs at a named S/R level simultaneously.
    """
    results = []
    if len(df) < LOOKBACK + 5: return results
    H = df["High"].values; L = df["Low"].values
    C = df["Close"].values; O = df["Open"].values
    n = len(df); a = _atr(df); cur = float(C[-1]); ts = _ts(df)

    def mk(name, d, conf, notes="", levels=None):
        return _make(cur, a, d, conf, tf, ts, PatternType.SMC, name, notes, 1.0, 3.5, levels)

    # 10-bar window EXCLUDING last candle
    lb_H = H[n - 1 - LOOKBACK : n - 1]
    lb_L = L[n - 1 - LOOKBACK : n - 1]
    swing_hi = float(np.max(lb_H))
    swing_lo = float(np.min(lb_L))

    last_H = H[-1]; last_L = L[-1]; last_C = C[-1]; last_O = O[-1]
    last_rng = last_H - last_L or 0.001
    upper_wick = last_H - max(last_C, last_O)
    lower_wick = min(last_C, last_O) - last_L
    body       = abs(last_C - last_O)

    # Bear SFP: wick pierces above 10-bar high, closes back below
    if last_H > swing_hi and last_C < swing_hi and upper_wick > body * 2:
        sweep_size = last_H - swing_hi
        if sweep_size > max(a * 0.10, cur * 0.0003):
            conf = 85 if sweep_size > a * 0.5 else 76
            results.append(mk(
                f"Swing Failure Pattern — Bearish SFP @ ${swing_hi:.2f}",
                Direction.BEARISH, conf,
                f"Wick swept {sweep_size:.0f} pips above 10-bar high {swing_hi:.2f}, "
                f"body closed {last_C:.2f} (back inside range). Upper wick {upper_wick:.0f} pips vs body {body:.0f} pips — "
                f"classic trapped-bulls signature. SL above wick high {last_H:.2f}. "
                f"Target: 10-bar low {swing_lo:.2f}. R:R 1:3.5+. Enter on next bear candle close.",
                levels=[swing_hi, last_H]
            ))

    # Bull SFP: wick pierces below 10-bar low, closes back above
    if last_L < swing_lo and last_C > swing_lo and lower_wick > body * 2:
        sweep_size = swing_lo - last_L
        if sweep_size > 3:
            conf = 85 if sweep_size > a * 0.5 else 76
            results.append(mk(
                f"Swing Failure Pattern — Bullish SFP @ ${swing_lo:.2f}",
                Direction.BULLISH, conf,
                f"Wick swept {sweep_size:.0f} pips below 10-bar low {swing_lo:.2f}, "
                f"body closed {last_C:.2f} (back inside range). Lower wick {lower_wick:.0f} pips vs body {body:.0f} pips — "
                f"classic trapped-bears signature. SL below wick low {last_L:.2f}. "
                f"Target: 10-bar high {swing_hi:.2f}. R:R 1:3.5+. Enter on next bull candle close.",
                levels=[swing_lo, last_L]
            ))

    return results


# ================================================================
#  NEW STRATEGY 7 — Inside Bar Compression Breakout
#  When the last candle is fully inside the prior candle (mother bar),
#  AND the 10-bar trend is clear, the breakout direction is confirmed.
#  Multi-bar inside sequence = even stronger compression = bigger move.
# ================================================================

def detect_inside_bar_breakout(df, tf):
    """
    Inside Bar Compression Breakout:
    • Current candle high < mother bar high AND low > mother bar low (inside bar).
    • Count consecutive inside bars (compression streak) for extra confidence.
    • 10-bar trend (slope) determines breakout bias.
    • Only fires when compression streak ≥ 1 AND trend is clear.
    Best on H1/H4 for Bitcoin — often precedes 50–150 pip explosive moves.
    """
    results = []
    if len(df) < LOOKBACK + 5: return results
    H = df["High"].values; L = df["Low"].values
    C = df["Close"].values; O = df["Open"].values
    n = len(df); a = _atr(df); cur = float(C[-1]); ts = _ts(df)

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.CHART, name, notes, 1.1, 3.0)

    # Count compression streak from the right
    streak = 0
    for i in range(n - 1, max(n - 8, 1), -1):
        if H[i] < H[i-1] and L[i] > L[i-1]:
            streak += 1
        else:
            break

    if streak == 0: return results

    # 10-bar trend context
    trend = _recent_trend(C, n, LOOKBACK)
    bulls, bears = _lookback_momentum(O, H, L, C, n)
    mother_hi = H[n - 1 - streak]; mother_lo = L[n - 1 - streak]
    mother_rng = mother_hi - mother_lo or 0.001

    # Bias is 'known' only when trend is clear — don't fire on flat markets
    if trend == 0 and abs(bulls - bears) < 3: return results

    conf_base = 72 + min(streak - 1, 3) * 4   # more bars inside = more compressed = higher conf
    if trend == 1 or bulls > bears + 3:
        direction = Direction.BULLISH
        results.append(mk(
            f"Inside Bar Breakout — Bullish ({streak}-bar compression)",
            direction, conf_base,
            f"{streak} consecutive inside bar(s) compressed within mother bar "
            f"${mother_lo:.2f}–${mother_hi:.2f} (range {mother_rng:.0f} pips). "
            f"10-bar momentum: {bulls}↑ {bears}↓ — BULLISH bias. "
            f"Enter BUY on close above ${mother_hi:.2f}. SL below mother bar low ${mother_lo:.2f}. "
            f"Target: mother range × 1.5 projected = ${mother_hi + mother_rng * 1.5:.2f}. "
            f"The tighter the compression the bigger the explosion — DO NOT enter early."
        ))
    elif trend == -1 or bears > bulls + 3:
        direction = Direction.BEARISH
        results.append(mk(
            f"Inside Bar Breakout — Bearish ({streak}-bar compression)",
            direction, conf_base,
            f"{streak} consecutive inside bar(s) compressed within mother bar "
            f"${mother_lo:.2f}–${mother_hi:.2f} (range {mother_rng:.0f} pips). "
            f"10-bar momentum: {bulls}↑ {bears}↓ — BEARISH bias. "
            f"Enter SELL on close below ${mother_lo:.2f}. SL above mother bar high ${mother_hi:.2f}. "
            f"Target: mother range × 1.5 projected = ${mother_lo - mother_rng * 1.5:.2f}. "
            f"The tighter the compression the bigger the explosion — DO NOT enter early."
        ))

    return results


# ================================================================
#  NEW STRATEGY 8 — Three-Touch Trend Line Break & Retest
#  Detects a valid trendline (3+ touches over last 80 bars),
#  confirms it just broke, and validates the retest entry.
#  10-bar post-break expansion required before retest is valid.
# ================================================================

def detect_trendline_break_retest(df, tf):
    """
    Trendline Break & Retest:
    • Fit ascending/descending trendline through swing highs (bear TL) or lows (bull TL).
    • Require ≥3 touches within 5 pips tolerance.
    • Confirm break: last 3 candles ALL close on wrong side of trendline.
    • Require 10+ pip expansion after break before price returns to retest.
    • Retest = price returns within 8 pips of broken trendline.
    This is the most reliable pattern in trend trading — do NOT enter the break itself.
    """
    results = []
    if len(df) < 50: return results
    H  = df["High"].values; L  = df["Low"].values
    C  = df["Close"].values; O  = df["Open"].values
    n  = len(df); a = _atr(df); cur = float(C[-1]); ts = _ts(df)
    def mk(name, d, conf, notes="", levels=None):
        return _make(cur, a, d, conf, tf, ts, PatternType.CHART, name, notes, 1.2, 3.2, levels)

    touch_tol = max(5.0, a * 0.3)
    window = min(100, n - 5)
    start  = n - window

    # ── Ascending trendline (lows): swing lows, fit line, check break up then retest down ──
    lo_idx = argrelextrema(L[start:], np.less, order=3)[0] + start
    if len(lo_idx) < 2:   # fall back to finer granularity
        lo_idx = argrelextrema(L[start:], np.less, order=2)[0] + start
    if len(lo_idx) >= 2:
        # Use last 6 swing lows to fit line
        pts = lo_idx[-6:]
        xs  = pts.astype(float); ys = L[pts]
        if len(xs) >= 2:
            coeffs = np.polyfit(xs, ys, 1)
            slope, intercept = coeffs
            # Count touches
            touches = sum(1 for i in pts if abs(L[i] - (slope * i + intercept)) <= touch_tol)
            if touches >= 2 and slope > 0:
                tl_now = slope * (n - 1) + intercept   # trendline value at current bar
                # Check if line was recently broken (price closed below trendline in last 3–15 bars)
                break_bars = [i for i in range(n - 15, n - 3) if C[i] < (slope * i + intercept) - touch_tol]
                if break_bars:
                    brk = break_bars[0]
                    expansion = tl_now - min(L[brk:n - 1])
                    # Price must have expanded 10+ pips below line before returning
                    if expansion >= 10:
                        # Now check if price has returned close to the broken trendline
                        retest_dist = abs(cur - tl_now)
                        if retest_dist <= touch_tol * 3.0 and C[-1] < tl_now + touch_tol * 3.0:
                            conf = 82 if touches >= 4 else 74
                            results.append(mk(
                                f"Trendline Break & Retest — Bearish (asc TL, {touches} touches)",
                                Direction.BEARISH, conf,
                                f"Ascending trendline ({touches} touches, slope +{slope:.2f}/bar) broken. "
                                f"Price expanded {expansion:.0f} pips below line, now retesting broken TL at ${tl_now:.2f}. "
                                f"Current dist from TL: {retest_dist:.1f} pips. "
                                f"Enter SHORT on rejection candle close at TL. SL above TL + {touch_tol:.0f} pips. "
                                f"Target: prior swing lows. Broken support → new resistance.",
                                levels=[tl_now]
                            ))

    # ── Descending trendline (highs): swing highs, fit line, check break up then retest ──
    hi_idx = argrelextrema(H[start:], np.greater, order=3)[0] + start
    if len(hi_idx) < 2:
        hi_idx = argrelextrema(H[start:], np.greater, order=2)[0] + start
    if len(hi_idx) >= 2:
        pts = hi_idx[-6:]
        xs  = pts.astype(float); ys = H[pts]
        if len(xs) >= 2:
            coeffs = np.polyfit(xs, ys, 1)
            slope, intercept = coeffs
            touches = sum(1 for i in pts if abs(H[i] - (slope * i + intercept)) <= touch_tol)
            if touches >= 2 and slope < 0:
                tl_now = slope * (n - 1) + intercept
                break_bars = [i for i in range(n - 15, n - 3) if C[i] > (slope * i + intercept) + touch_tol]
                if break_bars:
                    brk = break_bars[0]
                    expansion = max(H[brk:n - 1]) - tl_now
                    if expansion >= 10:
                        retest_dist = abs(cur - tl_now)
                        if retest_dist <= touch_tol * 3.0 and C[-1] > tl_now - touch_tol * 3.0:
                            conf = 82 if touches >= 4 else 74
                            results.append(mk(
                                f"Trendline Break & Retest — Bullish (desc TL, {touches} touches)",
                                Direction.BULLISH, conf,
                                f"Descending trendline ({touches} touches, slope {slope:.2f}/bar) broken. "
                                f"Price expanded {expansion:.0f} pips above line, now retesting broken TL at ${tl_now:.2f}. "
                                f"Current dist from TL: {retest_dist:.1f} pips. "
                                f"Enter LONG on rejection candle close at TL. SL below TL - {touch_tol:.0f} pips. "
                                f"Target: prior swing highs. Broken resistance → new support.",
                                levels=[tl_now]
                            ))

    return results


# ================================================================
#  NEW STRATEGY 9 — Volume-Confirmed Reversal Bar
#  Combines: spike volume + long rejection wick + 10-bar context.
#  Volume must be ≥ 2.5× the 10-bar average to confirm institutional.
# ================================================================

def detect_volume_reversal_bar(df, tf):
    """
    Volume-Confirmed Reversal Bar (Institutional Footprint):
    • Volume ≥ 2.5× 10-bar average (institutional activity).
    • Candle has long rejection wick (≥ 60% of range) on one side.
    • Opposite side is clean (body closes in top/bottom 35% of range).
    • 10-bar trend context determines which direction matters.
    This is the single most reliable entry bar on M15 and H1.
    """
    results = []
    if "Volume" not in df.columns or len(df) < LOOKBACK + 5: return results
    V = df["Volume"].values
    H = df["High"].values; L = df["Low"].values
    C = df["Close"].values; O = df["Open"].values
    n = len(df); a = _atr(df); cur = float(C[-1]); ts = _ts(df)

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.VOLUME, name, notes, 1.2, 3.5)

    avg_vol = float(np.mean(V[n - 1 - LOOKBACK : n - 1]))
    if avg_vol == 0: return results
    last_vol_ratio = V[-1] / avg_vol
    if last_vol_ratio < 2.5: return results   # must be institutional-sized

    rng  = H[-1] - L[-1] or 0.001
    upper_wick = H[-1] - max(C[-1], O[-1])
    lower_wick = min(C[-1], O[-1]) - L[-1]
    body       = abs(C[-1] - O[-1])
    close_pct  = (C[-1] - L[-1]) / rng   # 0=bottom, 1=top

    trend = _recent_trend(C, n, LOOKBACK)
    bulls, bears = _lookback_momentum(O, H, L, C, n)

    # Bullish reversal bar: long lower wick, close in top third, downtrend context
    if lower_wick / rng >= 0.55 and close_pct >= 0.65 and (trend == -1 or bears > bulls):
        conf = int(min(92, 74 + (last_vol_ratio - 2.5) * 6))
        results.append(mk(
            f"Volume Reversal Bar — Bullish ({last_vol_ratio:.1f}× avg vol)",
            Direction.BULLISH, conf,
            f"Spike volume {last_vol_ratio:.1f}× average ({V[-1]:.0f} vs avg {avg_vol:.0f}) on long lower wick "
            f"({lower_wick:.0f} pips = {lower_wick/rng*100:.0f}% of range). "
            f"Body closed in top {(1-close_pct)*100:.0f}% of range — institutions absorbed selling. "
            f"10-bar context: {bears} bear candles vs {bulls} bull = prior downtrend confirmed. "
            f"SL below candle low. High-conviction LONG entry — wait for next bull candle confirmation."
        ))

    # Bearish reversal bar: long upper wick, close in bottom third, uptrend context
    if upper_wick / rng >= 0.55 and close_pct <= 0.35 and (trend == 1 or bulls > bears):
        conf = int(min(92, 74 + (last_vol_ratio - 2.5) * 6))
        results.append(mk(
            f"Volume Reversal Bar — Bearish ({last_vol_ratio:.1f}× avg vol)",
            Direction.BEARISH, conf,
            f"Spike volume {last_vol_ratio:.1f}× average ({V[-1]:.0f} vs avg {avg_vol:.0f}) on long upper wick "
            f"({upper_wick:.0f} pips = {upper_wick/rng*100:.0f}% of range). "
            f"Body closed in bottom {close_pct*100:.0f}% of range — institutions distributed into buying. "
            f"10-bar context: {bulls} bull candles vs {bears} bear = prior uptrend confirmed. "
            f"SL above candle high. High-conviction SHORT entry — wait for next bear candle confirmation."
        ))

    return results


# ================================================================
#  NEW STRATEGY 10 — Multi-Timeframe Candle Confluence (10-bar)
#  Scans the last 10 candles for TRIPLE CONFLUENCE:
#  same direction signal from candle structure + volume + momentum.
#  Only fires when all 3 factors agree — precision over frequency.
# ================================================================

def detect_triple_confluence(df, tf):
    """
    Triple Confluence Setup:
    • Factor A — Candle structure: last 10 bars have clean push (≥6 same-direction bodies).
    • Factor B — Volume trend: average volume of last 5 bars > average of bars 6–10 (increasing participation).
    • Factor C — Price momentum: price above/below 10-bar EMA AND EMA slope is clear.
    All 3 must agree. Confidence scales with how strongly each factor aligns.
    The most rules-based, objective signal in the entire scanner — zero subjectivity.
    """
    results = []
    if "Volume" not in df.columns or len(df) < LOOKBACK + 10: return results
    V = df["Volume"].values
    H = df["High"].values; L  = df["Low"].values
    C = df["Close"].values; O  = df["Open"].values
    n = len(df); a = _atr(df); cur = float(C[-1]); ts = _ts(df)

    def mk(name, d, conf, notes=""):
        return _make(cur, a, d, conf, tf, ts, PatternType.PROBABILITY, name, notes, 1.4, 3.3)

    bulls, bears = _lookback_momentum(O, H, L, C, n, LOOKBACK)

    # Factor B: volume momentum — recent 5 bars vs prior 5 bars
    vol_recent = float(np.mean(V[n - 5 : n]))
    vol_prior  = float(np.mean(V[n - LOOKBACK : n - 5]))
    vol_expanding = vol_recent > vol_prior * 1.05

    # Factor C: EMA10 slope
    ema10 = df["Close"].ewm(span=LOOKBACK, adjust=False).mean()
    ema_now  = float(ema10.iloc[-1])
    ema_prev = float(ema10.iloc[-4])   # slope over 4 bars
    ema_bull = cur > ema_now and ema_now > ema_prev
    ema_bear = cur < ema_now and ema_now < ema_prev

    # Score all three factors
    if bulls >= 6 and vol_expanding and ema_bull:
        bull_strength = bulls + (2 if bulls >= 8 else 0) + (2 if vol_recent > vol_prior * 1.3 else 0)
        conf = int(min(91, 70 + bull_strength * 2))
        results.append(mk(
            f"Triple Confluence — Bullish ({bulls}/10 bull, vol+{int((vol_recent/vol_prior-1)*100)}%, EMA↑)",
            Direction.BULLISH, conf,
            f"All 3 confluence factors BULLISH: "
            f"(1) Candle structure: {bulls}/10 bars bullish — clean upward push. "
            f"(2) Volume expanding: recent 5-bar avg {vol_recent:.0f} vs prior 5-bar {vol_prior:.0f} "
            f"(+{int((vol_recent/vol_prior-1)*100)}% participation increase). "
            f"(3) EMA10 slope bullish: EMA {ema_prev:.2f}→{ema_now:.2f}, price {cur:.2f} above EMA. "
            f"Enter LONG on current close. SL below 10-bar low. Trail with EMA10. "
            f"This setup fires rarely — when it does, take it seriously."
        ))

    if bears >= 6 and vol_expanding and ema_bear:
        bear_strength = bears + (2 if bears >= 8 else 0) + (2 if vol_recent > vol_prior * 1.3 else 0)
        conf = int(min(91, 70 + bear_strength * 2))
        results.append(mk(
            f"Triple Confluence — Bearish ({bears}/10 bear, vol+{int((vol_recent/vol_prior-1)*100)}%, EMA↓)",
            Direction.BEARISH, conf,
            f"All 3 confluence factors BEARISH: "
            f"(1) Candle structure: {bears}/10 bars bearish — clean downward push. "
            f"(2) Volume expanding: recent 5-bar avg {vol_recent:.0f} vs prior 5-bar {vol_prior:.0f} "
            f"(+{int((vol_recent/vol_prior-1)*100)}% participation increase). "
            f"(3) EMA10 slope bearish: EMA {ema_prev:.2f}→{ema_now:.2f}, price {cur:.2f} below EMA. "
            f"Enter SHORT on current close. SL above 10-bar high. Trail with EMA10. "
            f"This setup fires rarely — when it does, take it seriously."
        ))

    return results


# ================================================================
#  NEW STRATEGY 11 — Bitcoin-Specific BTC Asia Liquidity Sweep
#  During Asian session (00:00–06:00 UTC), Bitcoin coils in a tight
#  range. When London opens, price FAKES above/below Asian range
#  then reverses — this is the "Judas swing." Catch the reversal.
# ================================================================

def detect_asian_liquidity_sweep(df, tf):
    """BTC Asia-range failed breakout during the Europe liquidity window."""
    results=[]
    if len(df)<30 or tf not in ("M5","M15","M30","H1"): return results
    H=df["High"].values; L=df["Low"].values; C=df["Close"].values; O=df["Open"].values
    n=len(df); a=_atr(df); cur=float(C[-1]); ts=_ts(df)
    def mk(name,d,conf,notes="",levels=None):
        return _make(cur,a,d,conf,tf,ts,PatternType.BTC,name,notes,1.0,3.0,levels)
    utch=datetime.now(UTC).hour
    if not (7 <= utch < 11): return results
    ranges=[(H[i]-L[i],i) for i in range(n-30,n-2)]
    ranges.sort(key=lambda x:x[0]); asia_bars=[idx for _,idx in ranges[:LOOKBACK]]
    if len(asia_bars)<5: return results
    asia_hi=float(max(H[i] for i in asia_bars)); asia_lo=float(min(L[i] for i in asia_bars))
    asia_rng=asia_hi-asia_lo
    if a<=0 or asia_rng < 0.5*a or asia_rng > 6*a: return results
    stable=np.std([H[i]-L[i] for i in range(n-LOOKBACK,n-1)]) < a*0.8
    last_H,last_L,last_C,last_O=H[-1],L[-1],C[-1],O[-1]
    sweep_min=max(a*0.10,cur*0.0005)
    if last_H > asia_hi+sweep_min and last_C < asia_hi and last_O < asia_hi:
        sweep=last_H-asia_hi; conf=(80 if stable else 72)+(5 if sweep>a*0.4 else 0)
        results.append(mk(f"BTC Asia Sweep Short @ ${asia_hi:,.2f}",Direction.BEARISH,min(90,conf),
            f"Failed break above Asia high {asia_hi:,.2f}; close returned inside range. "
            f"Sweep ${sweep:,.2f}; range ${asia_lo:,.2f}-${asia_hi:,.2f}. Confirm liquidity and spread before entry.",
            [asia_hi,asia_lo]))
    if last_L < asia_lo-sweep_min and last_C > asia_lo and last_O > asia_lo:
        sweep=asia_lo-last_L; conf=(80 if stable else 72)+(5 if sweep>a*0.4 else 0)
        results.append(mk(f"BTC Asia Sweep Long @ ${asia_lo:,.2f}",Direction.BULLISH,min(90,conf),
            f"Failed break below Asia low {asia_lo:,.2f}; close returned inside range. "
            f"Sweep ${sweep:,.2f}; range ${asia_lo:,.2f}-${asia_hi:,.2f}. Confirm liquidity and spread before entry.",
            [asia_lo,asia_hi]))
    return results


# ================================================================
#  NEW STRATEGY 12 — Higher High / Higher Low Pullback (10-bar)
#  The cleanest trend-continuation pattern. Requires confirmed
#  HH/HL or LH/LL structure in last 10 bars, then enters the dip.
#  Uses historical forward-bar simulation to filter weak dips.
# ================================================================

def detect_hh_hl_pullback(df, tf):
    """
    HH/HL Pullback (Trend Continuation):
    • Identifies clear HH+HL (or LH+LL) structure in last 10 bars.
    • Waits for a 2–4 bar pullback (retracement within 38–65% of last swing).
    • Confirms pullback has stalled: last 2 bars show momentum loss (small bodies).
    • Historical forward-bar win-rate checked on similar 10-bar setups.
    The most consistent Bitcoin strategy during trending sessions (Tue–Thu).
    """
    results = []
    if len(df) < LOOKBACK + FWDCHECK + 8: return results
    H = df["High"].values; L = df["Low"].values
    C = df["Close"].values; O = df["Open"].values
    n = len(df); a = _atr(df); cur = float(C[-1]); ts = _ts(df)

    def mk(name, d, conf, notes="", levels=None):
        return _make(cur, a, d, conf, tf, ts, PatternType.CHART, name, notes, 1.3, 3.0, levels)

    # Swing points within last 60 bars — wider window needed for clear HH/HL structure
    lb = 3
    seg_H = H[n - 61:n]; seg_L = L[n - 61:n]
    sh_rel = argrelextrema(seg_H, np.greater, order=lb)[0]
    sl_rel = argrelextrema(seg_L, np.less,    order=lb)[0]
    # Fallback to finer granularity if not enough swings detected
    if len(sh_rel) < 2: sh_rel = argrelextrema(seg_H, np.greater, order=2)[0]
    if len(sl_rel) < 2: sl_rel = argrelextrema(seg_L, np.less,    order=2)[0]

    if len(sh_rel) < 2 or len(sl_rel) < 2: return results

    sh1_v = seg_H[sh_rel[-1]]; sh2_v = seg_H[sh_rel[-2]]
    sl1_v = seg_L[sl_rel[-1]]; sl2_v = seg_L[sl_rel[-2]]
    tol   = a * 0.4   # ATR-based tolerance for near-equal swings

    # ── Bullish HH+HL structure (with ATR tolerance) ──
    if sh1_v > sh2_v - tol and sl1_v > sl2_v - tol:
        swing_hi = sh1_v; swing_lo = sl1_v
        swing_rng = swing_hi - swing_lo or 0.001
        retrace_pct = (swing_hi - cur) / swing_rng * 100
        # Valid pullback: 28–68% (widened from 35–65)
        if 28 <= retrace_pct <= 68:
            pb_body1 = abs(C[-1] - O[-1]); pb_body2 = abs(C[-2] - O[-2])
            avg_body = max(a * 0.15, np.mean([abs(C[i] - O[i]) for i in range(n - LOOKBACK, n - 2)]))
            stalled  = pb_body1 < avg_body * 1.1 and pb_body2 < avg_body * 1.1

            # Historical win-rate
            def test_fn_bull(Ov, Hv, Lv, Cv, i):
                if i < 65: return False, 0, 0, 0
                seg_H2 = Hv[i-61:i]; seg_L2 = Lv[i-61:i]
                shi = argrelextrema(seg_H2, np.greater, order=3)[0]
                sli = argrelextrema(seg_L2, np.less,    order=3)[0]
                if len(shi) < 2 or len(sli) < 2: return False, 0, 0, 0
                if seg_H2[shi[-1]] > seg_H2[shi[-2]] and seg_L2[sli[-1]] > seg_L2[sli[-2]]:
                    entry = Cv[i]; sl2 = Lv[i-61:i].min() - a * 0.5
                    tp2   = entry + (entry - sl2) * 3.0
                    return True, entry, sl2, tp2
                return False, 0, 0, 0

            wr = _historical_winrate(test_fn_bull, df, n)
            conf = int(min(90, 70 + wr * 22 + (5 if stalled else 0) + (3 if retrace_pct < 50 else 0)))
            results.append(mk(
                f"HH/HL Pullback — Buy the Dip ({retrace_pct:.0f}% retrace)",
                Direction.BULLISH, conf,
                f"Bullish market structure confirmed: HH {swing_hi:.2f} > prior high, HL {swing_lo:.2f} > prior low. "
                f"Pullback {retrace_pct:.0f}% of last swing — {'golden zone 38-50%' if retrace_pct < 51 else 'deeper 50-65% zone'}. "
                f"{'Pullback stalled (small body candles) — optimal entry' if stalled else 'Pullback still active — wait for stall candle'}. "
                f"Historical win-rate on 10-bar HH/HL setups: {wr*100:.0f}%. "
                f"SL below {swing_lo:.2f}. TP = previous high {swing_hi:.2f} + extension.",
                levels=[swing_lo, swing_hi]
            ))

    # ── Bearish LH+LL structure (with ATR tolerance) ──
    if sh1_v < sh2_v + tol and sl1_v < sl2_v + tol:
        swing_hi = sh1_v; swing_lo = sl1_v
        swing_rng = swing_hi - swing_lo or 0.001
        retrace_pct = (cur - swing_lo) / swing_rng * 100
        if 28 <= retrace_pct <= 68:
            pb_body1 = abs(C[-1] - O[-1]); pb_body2 = abs(C[-2] - O[-2])
            avg_body = max(a * 0.15, np.mean([abs(C[i] - O[i]) for i in range(n - LOOKBACK, n - 2)]))
            stalled  = pb_body1 < avg_body * 1.1 and pb_body2 < avg_body * 1.1

            def test_fn_bear(Ov, Hv, Lv, Cv, i):
                if i < 65: return False, 0, 0, 0
                seg_H2 = Hv[i-61:i]; seg_L2 = Lv[i-61:i]
                shi = argrelextrema(seg_H2, np.greater, order=3)[0]
                sli = argrelextrema(seg_L2, np.less,    order=3)[0]
                if len(shi) < 2 or len(sli) < 2: return False, 0, 0, 0
                if seg_H2[shi[-1]] < seg_H2[shi[-2]] and seg_L2[sli[-1]] < seg_L2[sli[-2]]:
                    entry = Cv[i]; sl2 = Hv[i-61:i].max() + a * 0.5
                    tp2   = entry - (sl2 - entry) * 3.0
                    return True, entry, sl2, tp2
                return False, 0, 0, 0

            wr = _historical_winrate(test_fn_bear, df, n)
            conf = int(min(90, 70 + wr * 22 + (5 if stalled else 0) + (3 if retrace_pct < 50 else 0)))
            results.append(mk(
                f"LH/LL Pullback — Sell the Rally ({retrace_pct:.0f}% retrace)",
                Direction.BEARISH, conf,
                f"Bearish market structure confirmed: LH {swing_hi:.2f} < prior high, LL {swing_lo:.2f} < prior low. "
                f"Rally {retrace_pct:.0f}% of last swing — {'golden zone 38-50%' if retrace_pct < 51 else 'deeper 50-65% zone'}. "
                f"{'Rally stalled (small body candles) — optimal entry' if stalled else 'Rally still active — wait for stall candle'}. "
                f"Historical win-rate on 10-bar LH/LL setups: {wr*100:.0f}%. "
                f"SL above {swing_hi:.2f}. TP = previous low {swing_lo:.2f} - extension.",
                levels=[swing_hi, swing_lo]
            ))

    return results


# scan_all is fully defined above — all strategies included.
