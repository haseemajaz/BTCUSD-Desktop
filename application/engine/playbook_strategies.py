"""Explicit, separately trackable BTCUSD strategy playbooks.

Each playbook uses closed candles only and emits a normal Pattern object so the
same filters, voter, risk controls, ledger, and backtester apply.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from patterns import Pattern, PatternType, Direction


def _atr_series(df, period=14):
    h, l, c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def _adx(df, period=14):
    h, l, c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    up, down = h.diff(), -l.diff()
    plus = up.where((up > down) & (up > 0), 0.0)
    minus = down.where((down > up) & (down > 0), 0.0)
    atr = tr.rolling(period).mean()
    pdi = 100 * plus.rolling(period).mean() / atr.replace(0, np.nan)
    mdi = 100 * minus.rolling(period).mean() / atr.replace(0, np.nan)
    dx = 100 * (pdi-mdi).abs() / (pdi+mdi).replace(0, np.nan)
    value = dx.rolling(period).mean().iloc[-1]
    return float(value) if pd.notna(value) else 20.0


def _pattern(name, ptype, direction, confidence, tf, timestamp,
             entry, stop, target, notes, levels=None):
    return Pattern(
        name=name, ptype=ptype, direction=direction,
        confidence=float(confidence), timeframe=tf, timestamp=timestamp,
        entry=round(float(entry), 2), stop_loss=round(float(stop), 2),
        take_profit=round(float(target), 2), notes=notes,
        key_levels=list(levels or []),
    )


def detect_trend_pullback(df, tf):
    if df is None or len(df) < 210:
        return []
    c, h, l, o = df["Close"], df["High"], df["Low"], df["Open"]
    e20 = c.ewm(span=20, adjust=False).mean()
    e50 = c.ewm(span=50, adjust=False).mean()
    e200 = c.ewm(span=200, adjust=False).mean()
    atr = float(_atr_series(df).iloc[-1])
    adx = _adx(df)
    cur, ts = float(c.iloc[-1]), df.index[-1].to_pydatetime()
    out = []
    touched20 = float(l.iloc[-3:].min()) <= float(e20.iloc[-1]) + 0.20*atr
    bull = cur > e20.iloc[-1] > e50.iloc[-1] > e200.iloc[-1]
    bear = cur < e20.iloc[-1] < e50.iloc[-1] < e200.iloc[-1]
    if adx >= 22 and bull and touched20 and c.iloc[-1] > o.iloc[-1]:
        stop = float(l.iloc[-6:].min()) - 0.20*atr
        risk = cur-stop
        if risk > 0:
            out.append(_pattern(
                "PB:TREND_PULLBACK_LONG", PatternType.CHART, Direction.BULLISH,
                min(91, 76+adx/5), tf, ts, cur, stop, cur+2.5*risk,
                f"EMA20>50>200, ADX={adx:.1f}, pullback recovered above EMA20.",
                [float(e20.iloc[-1]), float(e50.iloc[-1])],
            ))
    touched20_short = float(h.iloc[-3:].max()) >= float(e20.iloc[-1]) - 0.20*atr
    if adx >= 22 and bear and touched20_short and c.iloc[-1] < o.iloc[-1]:
        stop = float(h.iloc[-6:].max()) + 0.20*atr
        risk = stop-cur
        if risk > 0:
            out.append(_pattern(
                "PB:TREND_PULLBACK_SHORT", PatternType.CHART, Direction.BEARISH,
                min(91, 76+adx/5), tf, ts, cur, stop, cur-2.5*risk,
                f"EMA20<50<200, ADX={adx:.1f}, pullback rejected below EMA20.",
                [float(e20.iloc[-1]), float(e50.iloc[-1])],
            ))
    return out


def detect_donchian_breakout(df, tf, lookback=20):
    if df is None or len(df) < lookback + 20:
        return []
    c, h, l, o = df["Close"], df["High"], df["Low"], df["Open"]
    atrs = _atr_series(df)
    atr = float(atrs.iloc[-2])
    prior_high = float(h.iloc[-lookback-1:-1].max())
    prior_low = float(l.iloc[-lookback-1:-1].min())
    cur, ts = float(c.iloc[-1]), df.index[-1].to_pydatetime()
    current_range = float(h.iloc[-1]-l.iloc[-1])
    volume_ok = True
    if "Volume" in df:
        avg = float(df["Volume"].iloc[-21:-1].mean())
        volume_ok = avg <= 0 or float(df["Volume"].iloc[-1]) >= 1.15*avg
    expansion = current_range >= 1.10*max(atr, 1e-9)
    out = []
    if cur > prior_high and c.iloc[-1] > o.iloc[-1] and expansion and volume_ok:
        stop = prior_high - 0.60*atr
        risk = cur-stop
        out.append(_pattern(
            "PB:DONCHIAN_BREAKOUT_LONG", PatternType.CHART, Direction.BULLISH,
            82, tf, ts, cur, stop, cur+3*risk,
            f"Closed above {lookback}-bar high {prior_high:.2f}; range/ATR={current_range/max(atr,1e-9):.2f}.",
            [prior_high],
        ))
    if cur < prior_low and c.iloc[-1] < o.iloc[-1] and expansion and volume_ok:
        stop = prior_low + 0.60*atr
        risk = stop-cur
        out.append(_pattern(
            "PB:DONCHIAN_BREAKOUT_SHORT", PatternType.CHART, Direction.BEARISH,
            82, tf, ts, cur, stop, cur-3*risk,
            f"Closed below {lookback}-bar low {prior_low:.2f}; range/ATR={current_range/max(atr,1e-9):.2f}.",
            [prior_low],
        ))
    return out


def detect_range_mean_reversion(df, tf, lookback=30):
    if df is None or len(df) < lookback + 30 or _adx(df) >= 20:
        return []
    h, l, c, o = df["High"], df["Low"], df["Close"], df["Open"]
    atr = float(_atr_series(df).iloc[-1])
    top = float(h.iloc[-lookback-1:-1].max())
    bottom = float(l.iloc[-lookback-1:-1].min())
    width = top-bottom
    if width <= 2*atr:
        return []
    cur, ts = float(c.iloc[-1]), df.index[-1].to_pydatetime()
    midpoint = (top+bottom)/2
    lower_wick = min(float(o.iloc[-1]), cur)-float(l.iloc[-1])
    upper_wick = float(h.iloc[-1])-max(float(o.iloc[-1]), cur)
    body = abs(cur-float(o.iloc[-1]))
    out = []
    if cur <= bottom+0.18*width and lower_wick >= 1.5*max(body, 1e-9):
        stop = min(float(l.iloc[-1]), bottom)-0.25*atr
        risk = cur-stop
        if risk > 0 and (midpoint-cur)/risk >= 2:
            out.append(_pattern(
                "PB:RANGE_REVERSION_LONG", PatternType.SR, Direction.BULLISH,
                78, tf, ts, cur, stop, midpoint,
                f"ADX={_adx(df):.1f}; rejection near range low {bottom:.2f}.",
                [bottom, midpoint, top],
            ))
    if cur >= top-0.18*width and upper_wick >= 1.5*max(body, 1e-9):
        stop = max(float(h.iloc[-1]), top)+0.25*atr
        risk = stop-cur
        if risk > 0 and (cur-midpoint)/risk >= 2:
            out.append(_pattern(
                "PB:RANGE_REVERSION_SHORT", PatternType.SR, Direction.BEARISH,
                78, tf, ts, cur, stop, midpoint,
                f"ADX={_adx(df):.1f}; rejection near range high {top:.2f}.",
                [bottom, midpoint, top],
            ))
    return out


def detect_liquidity_sweep(df, tf, lookback=20):
    if df is None or len(df) < lookback + 20:
        return []
    h, l, c, o = df["High"], df["Low"], df["Close"], df["Open"]
    atr = float(_atr_series(df).iloc[-1])
    prior_high = float(h.iloc[-lookback-1:-1].max())
    prior_low = float(l.iloc[-lookback-1:-1].min())
    cur, ts = float(c.iloc[-1]), df.index[-1].to_pydatetime()
    body = abs(cur-float(o.iloc[-1]))
    upper = float(h.iloc[-1])-max(cur, float(o.iloc[-1]))
    lower = min(cur, float(o.iloc[-1]))-float(l.iloc[-1])
    out = []
    if h.iloc[-1] > prior_high and cur < prior_high and upper >= 1.5*max(body, 1e-9):
        stop = float(h.iloc[-1])+0.20*atr
        risk = stop-cur
        out.append(_pattern(
            "PB:LIQUIDITY_SWEEP_SHORT", PatternType.SMC, Direction.BEARISH,
            84, tf, ts, cur, stop, cur-3*risk,
            f"Swept {prior_high:.2f} and closed back below with rejection wick.",
            [prior_high, float(h.iloc[-1])],
        ))
    if l.iloc[-1] < prior_low and cur > prior_low and lower >= 1.5*max(body, 1e-9):
        stop = float(l.iloc[-1])-0.20*atr
        risk = cur-stop
        out.append(_pattern(
            "PB:LIQUIDITY_SWEEP_LONG", PatternType.SMC, Direction.BULLISH,
            84, tf, ts, cur, stop, cur+3*risk,
            f"Swept {prior_low:.2f} and closed back above with rejection wick.",
            [prior_low, float(l.iloc[-1])],
        ))
    return out


def detect_breakout_retest(df, tf, lookback=20):
    if df is None or len(df) < lookback + 25:
        return []
    h, l, c, o = df["High"], df["Low"], df["Close"], df["Open"]
    atr = float(_atr_series(df).iloc[-1])
    cur, ts = float(c.iloc[-1]), df.index[-1].to_pydatetime()
    out = []
    # Level is measured before the two-bar breakout/retest sequence.
    resistance = float(h.iloc[-lookback-3:-3].max())
    support = float(l.iloc[-lookback-3:-3].min())
    broke_up = max(float(c.iloc[-3]), float(c.iloc[-2])) > resistance+0.10*atr
    retest_up = float(l.iloc[-1]) <= resistance+0.25*atr and cur > resistance and cur > o.iloc[-1]
    if broke_up and retest_up:
        stop = min(float(l.iloc[-1]), resistance-0.35*atr)
        risk = cur-stop
        out.append(_pattern(
            "PB:BREAKOUT_RETEST_LONG", PatternType.CHART, Direction.BULLISH,
            81, tf, ts, cur, stop, cur+2.5*risk,
            f"Resistance {resistance:.2f} broke and held as support.",
            [resistance],
        ))
    broke_down = min(float(c.iloc[-3]), float(c.iloc[-2])) < support-0.10*atr
    retest_down = float(h.iloc[-1]) >= support-0.25*atr and cur < support and cur < o.iloc[-1]
    if broke_down and retest_down:
        stop = max(float(h.iloc[-1]), support+0.35*atr)
        risk = stop-cur
        out.append(_pattern(
            "PB:BREAKOUT_RETEST_SHORT", PatternType.CHART, Direction.BEARISH,
            81, tf, ts, cur, stop, cur-2.5*risk,
            f"Support {support:.2f} broke and held as resistance.",
            [support],
        ))
    return out


PLAYBOOKS = {
    "trend_pullback": detect_trend_pullback,
    "donchian_breakout": detect_donchian_breakout,
    "range_mean_reversion": detect_range_mean_reversion,
    "liquidity_sweep": detect_liquidity_sweep,
    "breakout_retest": detect_breakout_retest,
}


def detect_playbooks(df, tf):
    results = []
    for detector in PLAYBOOKS.values():
        results.extend(detector(df, tf))
    return results