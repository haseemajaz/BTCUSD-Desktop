"""Experimental Japanese chart studies and simplified ChanLun structure.

These studies are disabled by default until broker-specific walk-forward and
forward-demo evidence is available.  They never bypass the normal safety gates.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from patterns import Pattern, PatternType, Direction


def _atr(df, n=14):
    h, l, c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    value = tr.rolling(n).mean().iloc[-1]
    return float(value) if pd.notna(value) else float((h-l).mean())


def _make(name, ptype, direction, confidence, df, tf, stop, target, notes, levels=()):
    entry = float(df["Close"].iloc[-1])
    return Pattern(
        name=name, ptype=ptype, direction=direction, confidence=confidence,
        timeframe=tf, timestamp=df.index[-1].to_pydatetime(),
        entry=round(entry, 2), stop_loss=round(float(stop), 2),
        take_profit=round(float(target), 2), notes=notes,
        key_levels=list(levels),
    )


def heikin_ashi(df):
    ha_close = df[["Open", "High", "Low", "Close"]].mean(axis=1)
    ha_open = pd.Series(index=df.index, dtype=float)
    ha_open.iloc[0] = (float(df["Open"].iloc[0])+float(df["Close"].iloc[0]))/2
    for i in range(1, len(df)):
        ha_open.iloc[i] = (ha_open.iloc[i-1]+ha_close.iloc[i-1])/2
    ha_high = pd.concat([df["High"], ha_open, ha_close], axis=1).max(axis=1)
    ha_low = pd.concat([df["Low"], ha_open, ha_close], axis=1).min(axis=1)
    return pd.DataFrame({
        "Open": ha_open, "High": ha_high, "Low": ha_low, "Close": ha_close,
    })


def detect_heikin_ashi_transition(df, tf):
    if df is None or len(df) < 60:
        return []
    ha = heikin_ashi(df)
    atr = _atr(df)
    cur = float(df["Close"].iloc[-1])
    red = ha["Close"] < ha["Open"]
    green = ha["Close"] > ha["Open"]
    out = []
    if red.iloc[-3] and red.iloc[-2] and green.iloc[-1]:
        no_lower = abs(ha["Open"].iloc[-1]-ha["Low"].iloc[-1]) <= 0.05*atr
        if no_lower:
            stop = float(df["Low"].iloc[-5:].min())-0.2*atr
            risk = cur-stop
            if risk > 0:
                out.append(_make(
                    "JP:HEIKIN_ASHI_REVERSAL_LONG", PatternType.CANDLE,
                    Direction.BULLISH, 77, df, tf, stop, cur+2.5*risk,
                    "Two bearish HA candles followed by strong green HA candle without lower wick.",
                ))
    if green.iloc[-3] and green.iloc[-2] and red.iloc[-1]:
        no_upper = abs(ha["High"].iloc[-1]-ha["Open"].iloc[-1]) <= 0.05*atr
        if no_upper:
            stop = float(df["High"].iloc[-5:].max())+0.2*atr
            risk = stop-cur
            if risk > 0:
                out.append(_make(
                    "JP:HEIKIN_ASHI_REVERSAL_SHORT", PatternType.CANDLE,
                    Direction.BEARISH, 77, df, tf, stop, cur-2.5*risk,
                    "Two bullish HA candles followed by strong red HA candle without upper wick.",
                ))
    return out


def detect_ichimoku_breakout(df, tf):
    if df is None or len(df) < 90:
        return []
    h, l, c = df["High"], df["Low"], df["Close"]
    tenkan = (h.rolling(9).max()+l.rolling(9).min())/2
    kijun = (h.rolling(26).max()+l.rolling(26).min())/2
    span_a = ((tenkan+kijun)/2).shift(26)
    span_b = ((h.rolling(52).max()+l.rolling(52).min())/2).shift(26)
    cloud_top = float(max(span_a.iloc[-1], span_b.iloc[-1]))
    cloud_bottom = float(min(span_a.iloc[-1], span_b.iloc[-1]))
    cur, prev, atr = float(c.iloc[-1]), float(c.iloc[-2]), _atr(df)
    out = []
    if prev <= cloud_top < cur and tenkan.iloc[-1] > kijun.iloc[-1]:
        stop = min(float(kijun.iloc[-1]), cloud_bottom)-0.2*atr
        risk = cur-stop
        if risk > 0:
            out.append(_make(
                "JP:ICHIMOKU_KUMO_BREAKOUT_LONG", PatternType.INDICATOR,
                Direction.BULLISH, 82, df, tf, stop, cur+3*risk,
                "Close broke above historical Kumo; Tenkan is above Kijun.",
                [cloud_bottom, cloud_top, float(kijun.iloc[-1])],
            ))
    if prev >= cloud_bottom > cur and tenkan.iloc[-1] < kijun.iloc[-1]:
        stop = max(float(kijun.iloc[-1]), cloud_top)+0.2*atr
        risk = stop-cur
        if risk > 0:
            out.append(_make(
                "JP:ICHIMOKU_KUMO_BREAKOUT_SHORT", PatternType.INDICATOR,
                Direction.BEARISH, 82, df, tf, stop, cur-3*risk,
                "Close broke below historical Kumo; Tenkan is below Kijun.",
                [cloud_bottom, cloud_top, float(kijun.iloc[-1])],
            ))
    return out


def _three_line_break_lines(closes):
    lines = []
    for value in map(float, closes):
        if not lines:
            lines.append(("UP", value, value))
            continue
        recent = lines[-3:]
        highs = [max(x[1], x[2]) for x in recent]
        lows = [min(x[1], x[2]) for x in recent]
        last_close = lines[-1][2]
        if value > max(highs):
            lines.append(("UP", last_close, value))
        elif value < min(lows):
            lines.append(("DOWN", last_close, value))
    return lines


def detect_three_line_break(df, tf):
    if df is None or len(df) < 50:
        return []
    lines = _three_line_break_lines(df["Close"].iloc[-100:])
    if len(lines) < 4:
        return []
    last, previous = lines[-1], lines[-2]
    cur, atr = float(df["Close"].iloc[-1]), _atr(df)
    if previous[0] == "DOWN" and last[0] == "UP":
        stop = min(float(df["Low"].iloc[-10:].min()), last[1])-0.2*atr
        risk = cur-stop
        return [_make(
            "JP:THREE_LINE_BREAK_LONG", PatternType.CHART, Direction.BULLISH,
            76, df, tf, stop, cur+2.5*risk,
            "Three-Line Break reversal from down line to up line.",
        )] if risk > 0 else []
    if previous[0] == "UP" and last[0] == "DOWN":
        stop = max(float(df["High"].iloc[-10:].max()), last[1])+0.2*atr
        risk = stop-cur
        return [_make(
            "JP:THREE_LINE_BREAK_SHORT", PatternType.CHART, Direction.BEARISH,
            76, df, tf, stop, cur-2.5*risk,
            "Three-Line Break reversal from up line to down line.",
        )] if risk > 0 else []
    return []


def detect_chanlun_zone_breakout(df, tf):
    """Simplified ChanLun-inspired confirmed fractals and overlap zone."""
    if df is None or len(df) < 80:
        return []
    h, l, c = df["High"].to_numpy(), df["Low"].to_numpy(), df["Close"].to_numpy()
    fractals = []
    for i in range(1, len(df)-1):
        if h[i] > h[i-1] and h[i] > h[i+1]:
            fractals.append((i, "TOP", float(h[i])))
        elif l[i] < l[i-1] and l[i] < l[i+1]:
            fractals.append((i, "BOTTOM", float(l[i])))
    # Collapse consecutive same-side fractals to the more extreme point.
    alternating = []
    for point in fractals:
        if alternating and alternating[-1][1] == point[1]:
            better = (
                point[2] > alternating[-1][2] if point[1] == "TOP"
                else point[2] < alternating[-1][2]
            )
            if better:
                alternating[-1] = point
        else:
            alternating.append(point)
    if len(alternating) < 6:
        return []
    points = alternating[-6:]
    ranges = [
        (min(points[i][2], points[i+1][2]), max(points[i][2], points[i+1][2]))
        for i in range(2, 5)
    ]
    zone_low = max(x[0] for x in ranges)
    zone_high = min(x[1] for x in ranges)
    if zone_low >= zone_high:
        return []
    cur, prev, atr = float(c[-1]), float(c[-2]), _atr(df)
    out = []
    if prev <= zone_high < cur:
        stop = zone_low-0.2*atr
        risk = cur-stop
        if risk > 0:
            out.append(_make(
                "CN:CHANLUN_ZONE_BREAKOUT_LONG", PatternType.SMC,
                Direction.BULLISH, 75, df, tf, stop, cur+2.5*risk,
                "Simplified confirmed-fractal overlap zone broke upward.",
                [zone_low, zone_high],
            ))
    if prev >= zone_low > cur:
        stop = zone_high+0.2*atr
        risk = stop-cur
        if risk > 0:
            out.append(_make(
                "CN:CHANLUN_ZONE_BREAKOUT_SHORT", PatternType.SMC,
                Direction.BEARISH, 75, df, tf, stop, cur-2.5*risk,
                "Simplified confirmed-fractal overlap zone broke downward.",
                [zone_low, zone_high],
            ))
    return out


ASIAN_STUDIES = {
    "heikin_ashi": detect_heikin_ashi_transition,
    "ichimoku": detect_ichimoku_breakout,
    "three_line_break": detect_three_line_break,
    "chanlun_simplified": detect_chanlun_zone_breakout,
}


def detect_asian_studies(df, tf):
    results = []
    for detector in ASIAN_STUDIES.values():
        results.extend(detector(df, tf))
    return results