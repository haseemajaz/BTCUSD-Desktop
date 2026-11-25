"""Round 82 Bundle 1: patterns.py second tranche.

The Round 82 audit measured patterns.py at 72% with the tail
shaped as hundreds of scattered single-line detector arms.
The Round 78 tranche drove detectors over random-walk
regimes; the playbook detectors (HH/HL pullback, SR flip,
liquidity sweep, EMA pullback, trendline break...) need
deliberate geometry a random walk rarely produces, which is
exactly why they dominate the missed list. This tranche
builds structured price paths - rising/falling zigzags with
measured pullbacks, range sweeps, double-tested levels with
breakout-retests, inside-bar compressions, capitulation
bars - and drives every detector plus scan_all and
build_market_context over them, pinning the named patterns
each path is built to fire.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import patterns
from patterns import (
    Direction, Pattern, PatternType, _make, build_market_context,
    compute_confluence, detect_asian_liquidity_sweep,
    detect_breakout_retest, detect_ema_pullback, detect_fibonacci,
    detect_hh_hl_pullback, detect_inside_bar_breakout, detect_killzones,
    detect_liquidity_sweep_reversal, detect_momentum_shift,
    detect_probability_score, detect_sr_flip,
    detect_swing_failure, detect_trendline_break_retest,
    detect_triple_confluence, detect_volume_reversal_bar, scan_all,
)
from test_round78_patterns_core import DETECTORS, frame


def ohlc(closes, *, spread=0.4, volume=100.0, start="2026-01-05 00:00",
         freq="h", opens=None):
    return frame(closes, start=start, freq=freq, spread=spread,
                 volume=volume, opens=opens)


def interp(points, total):
    """Linear-interpolate a close path through (index, price) points."""
    xs = np.array([p[0] for p in points], dtype=float)
    ys = np.array([p[1] for p in points], dtype=float)
    return np.interp(np.arange(total), xs, ys)


def sawtooth_history(n=110, start_price=100.0, rise=22.0, amp=4.0, period=24):
    t = np.arange(n)
    trend = np.linspace(0, rise, n)
    tri = amp * (2 * np.abs(2 * ((t / period) % 1) - 1) - 1) * -1
    return start_price + trend + tri


def zigzag_up():
    """HH/HL structure: swings 120->128 high, 116->124 low, then a
    ~50% pullback ending in two small-body bars."""
    hist = sawtooth_history(110, 100.0, 16.0)
    tail = interp([(0, 118), (10, 116), (22, 128), (34, 124), (46, 133),
                   (54, 129.5), (58, 128.6), (60, 128.5)], 61)
    closes = np.concatenate([hist, tail])
    opens = np.concatenate([closes[:-1], closes[-1:]])
    opens[-1] = closes[-1] - 0.05  # small final bodies (stall)
    opens[-2] = closes[-2] + 0.04
    return ohlc(closes, opens=opens)


def zigzag_down():
    """LH/LL mirror: highs 182->174, lows 186->178, ~50% rally."""
    hist = sawtooth_history(110, 200.0, -16.0)
    tail = interp([(0, 184), (10, 186), (22, 174), (34, 178), (46, 169),
                   (54, 172.5), (58, 173.4), (60, 173.5)], 61)
    closes = np.concatenate([hist, tail])
    opens = np.concatenate([closes[:-1], closes[-1:]])
    opens[-1] = closes[-1] + 0.05
    opens[-2] = closes[-2] - 0.04
    return ohlc(closes, opens=opens)


def sweep_up():
    """Equal lows pool (~99.95) from a square-wave range. The
    sweep bar sits at n-3 (spike 5.5 below the pool, closes
    back above). The final bar wicks slightly LOWER (94.0)
    at the very edge - an edge bar can never be an argrelextrema
    extremum, so the last true swing low stays a pool low and
    the sweep bar is not an extremum either."""
    # 6-bar close cycle with opens above closes: lows strictly
    # follow closes, giving strict pool minima at 99.75-100.05
    closes = np.tile([100.3, 102.9, 100.0, 102.9, 100.2, 102.9],
                     19).astype(float)[:110]
    closes = np.concatenate([closes, [100.6, 101.3, 101.8, 101.0]])
    df = ohlc(closes, spread=0.5, opens=closes + 0.6)
    df.iloc[-3, df.columns.get_loc("Low")] = 94.4    # the sweep
    df.iloc[-3, df.columns.get_loc("Open")] = 100.9
    df.iloc[-1, df.columns.get_loc("Low")] = 94.0    # edge wick, lower
    df.iloc[-1, df.columns.get_loc("Open")] = 100.7  # final bar bullish
    return df


def sweep_down():
    """Mirror: equal highs pool (~103.05); sweep at n-3 spikes
    5.5 above and closes back below; final bar wicks higher
    at the edge so neither it nor the sweep is an extremum."""
    closes = np.tile([102.7, 100.1, 103.0, 100.1, 102.8, 100.1],
                     19).astype(float)[:110]
    closes = np.concatenate([closes, [102.4, 101.7, 101.2, 102.0]])
    df = ohlc(closes, spread=0.5, opens=closes - 0.6)
    df.iloc[-3, df.columns.get_loc("High")] = 108.6  # the sweep
    df.iloc[-3, df.columns.get_loc("Open")] = 102.1
    df.iloc[-1, df.columns.get_loc("High")] = 109.0  # edge wick, higher
    df.iloc[-1, df.columns.get_loc("Open")] = 102.3  # final bar bearish
    return df


def sr_flip_up():
    """Resistance 110 rejected twice, breakout to 112.5, then a
    retest that ENDS at the level (current-retest gate)."""
    closes = interp([(0, 100), (30, 108), (40, 110), (48, 106.5),
                     (62, 110), (70, 107), (86, 112.5), (94, 111.0),
                     (102, 110.6), (110, 110.4)], 111)
    # opens just below closes: highs/lows then strictly follow
    # closes, so interp turning points register as extrema
    return ohlc(closes, spread=0.5, opens=closes - 0.05)


def sr_flip_down():
    """Support 100 rejected twice, breakdown to 97.5, retest
    from below ends at the level."""
    closes = interp([(0, 120), (30, 104), (40, 100), (48, 103.5),
                     (62, 100), (70, 103), (86, 97.5), (94, 99.0),
                     (102, 99.4), (110, 99.6)], 111)
    return ohlc(closes, spread=0.5, opens=closes - 0.05)


def ema_pullback_up():
    """Smooth climb, shallow dip, resumption bar."""
    base = 100 * np.exp(np.linspace(0, 0.34, 150))
    dip = np.concatenate([base, base[-1] * np.array(
        [0.995, 0.988, 0.984, 0.986, 0.994, 1.004, 1.012])])
    return ohlc(dip, spread=0.5)


def ema_pullback_down():
    base = 140 * np.exp(-np.linspace(0, 0.30, 150))
    rally = np.concatenate([base, base[-1] * np.array(
        [1.005, 1.012, 1.016, 1.014, 1.006, 0.996, 0.988])])
    return ohlc(rally, spread=0.5)


def inside_bar_break_up():
    """Uptrend, wide mother bar, and the path ENDS inside the
    compression (the detector fires pre-breakout, on the
    streak counted from the last bar)."""
    closes = interp([(0, 100), (60, 118), (80, 121)], 81)
    closes = np.concatenate([closes, [122.0, 121.7, 121.8]])
    df = ohlc(closes, spread=0.6)
    df.iloc[-3, df.columns.get_loc("High")] = 124.0  # mother bar
    df.iloc[-3, df.columns.get_loc("Low")] = 120.0
    df.iloc[-2, df.columns.get_loc("High")] = 122.9  # strictly nested
    df.iloc[-2, df.columns.get_loc("Low")] = 121.2
    df.iloc[-1, df.columns.get_loc("High")] = 122.6
    df.iloc[-1, df.columns.get_loc("Low")] = 121.5
    return df


def inside_bar_break_down():
    closes = interp([(0, 140), (60, 122), (80, 119)], 81)
    closes = np.concatenate([closes, [118.0, 118.3, 118.2]])
    df = ohlc(closes, spread=0.6)
    df.iloc[-3, df.columns.get_loc("High")] = 120.0
    df.iloc[-3, df.columns.get_loc("Low")] = 116.0
    df.iloc[-2, df.columns.get_loc("High")] = 118.8
    df.iloc[-2, df.columns.get_loc("Low")] = 117.1
    df.iloc[-1, df.columns.get_loc("High")] = 118.5
    df.iloc[-1, df.columns.get_loc("Low")] = 117.4
    return df


def momentum_shift_up():
    """8 of 10 bars down, then a large bullish engulfing bar on
    doubled volume."""
    closes = np.concatenate([
        120 + np.cumsum(np.full(60, 0.1)),
        np.linspace(126, 118, 10),
        [121.5]])
    vols = np.full(len(closes), 100.0)
    vols[-1] = 260.0
    opens = np.concatenate([closes[:-1], closes[-1:]])
    opens[-1] = 117.8  # engulfing open below prior close
    return ohlc(closes, volume=vols, opens=opens, spread=0.5)


def volume_reversal_up():
    """Capitulation: hard fall, final bar huge range + volume
    spike, closes near its high."""
    closes = np.concatenate([np.linspace(130, 104, 90),
                             [102.0, 100.5, 103.8]])
    vols = np.full(len(closes), 100.0)
    vols[-1] = 700.0
    df = ohlc(closes, volume=vols, spread=0.5)
    df.iloc[-1, df.columns.get_loc("Low")] = 98.0
    df.iloc[-1, df.columns.get_loc("High")] = 104.6
    return df


def trendline_break_up():
    """Three falling swing highs define a descending trendline;
    price breaks above it and retests from above."""
    closes = interp([(0, 118), (20, 124), (34, 112), (52, 118),
                     (66, 107), (84, 112.5), (92, 108.5), (100, 110.5),
                     (108, 113.5)], 109)
    return ohlc(closes, spread=0.5)


PATHS = {
    "zigzag_up": zigzag_up, "zigzag_down": zigzag_down,
    "sweep_up": sweep_up, "sweep_down": sweep_down,
    "sr_flip_up": sr_flip_up, "sr_flip_down": sr_flip_down,
    "ema_pullback_up": ema_pullback_up,
    "ema_pullback_down": ema_pullback_down,
    "inside_bar_break_up": inside_bar_break_up,
    "inside_bar_break_down": inside_bar_break_down,
    "momentum_shift_up": momentum_shift_up,
    "volume_reversal_up": volume_reversal_up,
    "trendline_break_up": trendline_break_up,
}

EXTRA_DETECTORS = [
    detect_asian_liquidity_sweep, detect_breakout_retest,
    detect_ema_pullback, detect_fibonacci, detect_hh_hl_pullback,
    detect_inside_bar_breakout, detect_killzones,
    detect_liquidity_sweep_reversal, detect_momentum_shift,
    detect_sr_flip, detect_swing_failure,
    detect_trendline_break_retest, detect_triple_confluence,
    detect_volume_reversal_bar,
]


class StructuredPathContractTests(unittest.TestCase):
    def test_no_detector_raises_on_structured_paths(self):
        for name, gen in PATHS.items():
            df = gen()
            for det in DETECTORS + EXTRA_DETECTORS:
                with self.subTest(path=name, detector=det.__name__):
                    out = det(df, "H1")
                    self.assertIsInstance(out, list)
                    for p in out:
                        self.assertIsInstance(p, Pattern)

    def test_scan_all_and_context_on_structured_paths(self):
        for name, gen in PATHS.items():
            with self.subTest(path=name):
                df = gen()
                out = scan_all(df, "H1")
                self.assertIsInstance(out, list)
                ctx = build_market_context(df, "H1")
                self.assertIsNotNone(ctx)


class NamedPatternTests(unittest.TestCase):
    def names(self, df, det):
        return [p.name for p in det(df, "H1")]

    def test_hh_hl_pullback_fires_both_directions(self):
        bull = self.names(zigzag_up(), detect_hh_hl_pullback)
        self.assertTrue(any("HH/HL Pullback" in n for n in bull), bull)
        bear = self.names(zigzag_down(), detect_hh_hl_pullback)
        self.assertTrue(any("LH/LL Pullback" in n for n in bear), bear)

    def test_liquidity_sweep_reversal_fires(self):
        up = detect_liquidity_sweep_reversal(sweep_up(), "H1")
        self.assertTrue(any(p.direction == Direction.BULLISH for p in up), up)
        down = detect_liquidity_sweep_reversal(sweep_down(), "H1")
        self.assertTrue(any(p.direction == Direction.BEARISH for p in down), down)

    def test_sr_flip_fires_both_directions(self):
        bull = self.names(sr_flip_up(), detect_sr_flip)
        self.assertTrue(any("Resistance-Flip" in n for n in bull), bull)
        bear = self.names(sr_flip_down(), detect_sr_flip)
        self.assertTrue(any("Support-Flip" in n for n in bear), bear)

    def test_inside_bar_breakout_fires_both_directions(self):
        bull = self.names(inside_bar_break_up(), detect_inside_bar_breakout)
        self.assertTrue(any("Bullish" in n for n in bull), bull)
        bear = self.names(inside_bar_break_down(), detect_inside_bar_breakout)
        self.assertTrue(any("Bearish" in n for n in bear), bear)


def pinned_clock(hour, minute=0):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 1, 5, hour, minute, tzinfo=timezone.utc)
    return patch.object(patterns, "datetime", FixedDateTime)


def kz_frame(closes, start):
    return frame(closes, start=start, freq="h", spread=0.5)


class KillzoneClockTests(unittest.TestCase):
    """detect_killzones reads the WALL clock, so the clock is
    pinned and the frame geometry is built per window."""

    def asian_frame(self, tail):
        # 10 filler bars (12:00-21:00), then hours 22:00 ->
        # 06:00 oscillate 100-104 (the Asian range), then the
        # London-open tail bars. >= 20 bars for the length gate.
        filler = np.full(10, 101.5)
        asian = np.tile([101.0, 103.5, 100.5, 103.0], 3)[:9]
        closes = np.concatenate([filler, asian, tail])
        return kz_frame(closes, "2026-01-04 12:00")

    def test_london_swept_asian_high(self):
        with pinned_clock(8, 10):
            df = self.asian_frame([103.8, 104.5])  # cur just above ah~103.75
            out = detect_killzones(df, "H1")
        self.assertTrue(any("Swept Asian High" in p.name for p in out), out)

    def test_london_swept_asian_low(self):
        with pinned_clock(8, 10):
            df = self.asian_frame([100.2, 99.5])   # cur just below al~100.25
            out = detect_killzones(df, "H1")
        self.assertTrue(any("Swept Asian Low" in p.name for p in out), out)

    def test_london_watch_upper_and_lower_half(self):
        with pinned_clock(7, 5):
            up = detect_killzones(self.asian_frame([102.8, 103.0]), "H1")
            dn = detect_killzones(self.asian_frame([101.2, 100.9]), "H1")
        self.assertTrue(any("Watch for SSL" in p.name for p in up), up)
        self.assertTrue(any("Watch for BSL" in p.name for p in dn), dn)

    def london_ny_frame(self, london_closes, tail):
        pre = np.full(14, 100.0)                      # prior-day filler
        closes = np.concatenate([pre, london_closes, tail])
        # London bars must land on hours 7-11: start 17:00 the
        # day before so bar 14 is 07:00.
        return kz_frame(closes, "2026-01-04 17:00")

    def test_ny_continuation_long(self):
        london = np.linspace(100, 108, 5)             # bullish London
        with pinned_clock(12, 30):
            df = self.london_ny_frame(london, [107.5])
            out = detect_killzones(df, "H1")
        self.assertTrue(any("Continuation Long" in p.name for p in out), out)

    def test_ny_continuation_short(self):
        london = np.linspace(108, 100, 5)             # bearish London
        with pinned_clock(12, 30):
            df = self.london_ny_frame(london, [100.5])
            out = detect_killzones(df, "H1")
        self.assertTrue(any("Continuation Short" in p.name for p in out), out)

    def test_ny_reversal_when_price_fights_london(self):
        london = np.linspace(100, 108, 5)             # bullish London
        with pinned_clock(13, 0):
            df = self.london_ny_frame(london, [101.0])  # cur below mid
            out = detect_killzones(df, "H1")
        self.assertTrue(any("Reversal" in p.name for p in out), out)

    def test_pre_session_alerts(self):
        df = kz_frame(np.full(24, 100.0), "2026-01-05 00:00")
        with pinned_clock(6, 45):
            pre_london = detect_killzones(df, "H1")
        with pinned_clock(11, 45):
            pre_ny = detect_killzones(df, "H1")
        self.assertTrue(any("Pre-London" in p.name for p in pre_london))
        self.assertTrue(any("Pre-NY" in p.name for p in pre_ny))

    def test_outside_windows_is_empty(self):
        df = kz_frame(np.full(24, 100.0), "2026-01-05 00:00")
        with pinned_clock(16, 0):
            self.assertEqual(detect_killzones(df, "H1"), [])


class AsianSweepClockTests(unittest.TestCase):
    def quiet_tail_frame(self, last):
        closes = np.tile([100.6, 101.4], 20).astype(float)
        closes = np.concatenate([closes, [last]])
        return frame(closes, freq="15min", spread=0.4)

    def test_asian_sweep_short(self):
        df = self.quiet_tail_frame(101.0)
        df.iloc[-1, df.columns.get_loc("High")] = 103.2  # sweep above range
        df.iloc[-1, df.columns.get_loc("Open")] = 101.2
        with pinned_clock(8, 30):
            out = detect_asian_liquidity_sweep(df, "M15")
        self.assertTrue(any("Asia Sweep Short" in p.name for p in out), out)

    def test_asian_sweep_long(self):
        df = self.quiet_tail_frame(101.0)
        df.iloc[-1, df.columns.get_loc("Low")] = 98.8    # sweep below range
        df.iloc[-1, df.columns.get_loc("Open")] = 100.8
        with pinned_clock(8, 30):
            out = detect_asian_liquidity_sweep(df, "M15")
        self.assertTrue(any("Asia Sweep Long" in p.name for p in out), out)

    def test_asian_sweep_needs_europe_window(self):
        df = self.quiet_tail_frame(101.0)
        df.iloc[-1, df.columns.get_loc("High")] = 103.2
        with pinned_clock(15, 30):
            self.assertEqual(detect_asian_liquidity_sweep(df, "M15"), [])


def fake_pattern(direction, conf, name="Fake Signal"):
    return _make(100.0, 1.0, direction, conf, "H1",
                 pd.Timestamp("2026-01-06 08:00", tz="UTC"),
                 PatternType.CHART, name)


class ProbabilityScoreTests(unittest.TestCase):
    def test_bullish_grade_a_in_tuesday_killzone(self):
        # Last bar Tue 2026-01-06 08:00 UTC (killzone + best DOW).
        closes = np.linspace(100, 112, 30)
        df = frame(closes, start="2026-01-05 03:00", freq="h")
        pats = [fake_pattern(Direction.BULLISH, 90, "Strong Bull"),
                fake_pattern(Direction.BULLISH, 88, "Second Bull")]
        out = detect_probability_score(df, "H1", pats)
        self.assertTrue(any("LONG" in p.name for p in out), out)

    def test_bearish_score(self):
        closes = np.linspace(112, 100, 30)
        df = frame(closes, start="2026-01-05 03:00", freq="h")
        pats = [fake_pattern(Direction.BEARISH, 90, "Strong Bear"),
                fake_pattern(Direction.BEARISH, 88, "Second Bear")]
        out = detect_probability_score(df, "H1", pats)
        self.assertTrue(any("SHORT" in p.name for p in out), out)

    def test_neutral_when_no_edge(self):
        closes = np.full(30, 100.0)  # Saturday 15:00 UTC last bar
        df = frame(closes, start="2026-01-02 10:00", freq="h")
        pats = [fake_pattern(Direction.BULLISH, 80, "Lone Bull")]
        out = detect_probability_score(df, "H1", pats)
        self.assertTrue(any("NEUTRAL" in p.name for p in out), out)


class ConfluenceTests(unittest.TestCase):
    def pats(self, specs):
        return [fake_pattern(d, c) for d, c in specs]

    def test_empty_is_neutral_50(self):
        out = compute_confluence({})
        self.assertEqual(out["bias"], "NEUTRAL")
        self.assertEqual(out["score"], 50)

    def test_strong_and_slight_biases(self):
        B, S = Direction.BULLISH, Direction.BEARISH
        strong_buy = compute_confluence({"H1": self.pats([(B, 90)] * 4 + [(S, 70)])})
        self.assertEqual(strong_buy["bias"], "BULLISH")
        self.assertGreater(strong_buy["score"], 65)
        strong_sell = compute_confluence({"H1": self.pats([(S, 90)] * 4 + [(B, 70)])})
        self.assertEqual(strong_sell["bias"], "BEARISH")
        slight_buy = compute_confluence({"H1": self.pats([(B, 70)] * 3 + [(S, 70)] * 2)})
        self.assertEqual(slight_buy["bias"], "BULLISH")
        slight_sell = compute_confluence({"H1": self.pats([(S, 70)] * 3 + [(B, 70)] * 2)})
        self.assertEqual(slight_sell["bias"], "BEARISH")
        mixed = compute_confluence({"H1": self.pats([(B, 70), (S, 70)])})
        self.assertEqual(mixed["bias"], "MIXED")


class EmaPullbackEngineeredTests(unittest.TestCase):
    """The last bar is engineered around the computed EMA50 so
    it straddles the level the detector tests."""

    def build(self, rising):
        closes = (100 * np.exp(np.linspace(0, 0.8, 150)) if rising
                  else 260 * np.exp(-np.linspace(0, 1.2, 150)))
        df = ohlc(closes, spread=0.5)
        c = df.columns.get_loc("Close")
        o = df.columns.get_loc("Open")
        h = df.columns.get_loc("High")
        l = df.columns.get_loc("Low")
        # Two passes: editing the last close moves the EMA
        # itself, so engineer, recompute, and engineer again.
        for _ in range(2):
            e50 = float(df["Close"].ewm(span=50, adjust=False).mean().iloc[-1])
            if rising:
                df.iloc[-1, c] = e50 * 0.997  # safely under e50*1.003
                df.iloc[-1, o] = e50 + 0.4
            else:
                df.iloc[-1, c] = e50 * 1.003  # safely over e50*0.997
                df.iloc[-1, o] = e50 - 0.4
            df.iloc[-1, h] = e50 + 1.2
            df.iloc[-1, l] = e50 - 1.2
        return df

    def test_bull_pullback_to_ema_zone_fires(self):
        out = detect_ema_pullback(self.build(True), "H1")
        self.assertTrue(any("Buy Zone" in p.name for p in out), out)

    def test_bear_rally_to_ema_zone_fires(self):
        out = detect_ema_pullback(self.build(False), "H1")
        self.assertTrue(any("Sell Zone" in p.name for p in out), out)


def fib_path(end_close, rising=True):
    """Clean swing inside the detector's last-50 window
    (order-8 extrema): lo 100 -> hi 130 (bull) then retrace
    to end_close."""
    if rising:
        closes = interp([(0, 106), (24, 100), (44, 130), (63, end_close)], 64)
    else:
        closes = interp([(0, 124), (24, 130), (44, 100), (63, end_close)], 64)
    # opens just below closes so turning points are true extrema
    return ohlc(closes, spread=0.4, opens=closes - 0.05)


class FibonacciZoneTests(unittest.TestCase):
    def names(self, df):
        return [p.name for p in detect_fibonacci(df, "H1")]

    def test_bull_zones(self):
        self.assertTrue(any("Golden Zone BUY" in n
                            for n in self.names(fib_path(109.0))))
        self.assertTrue(any("38.2" in n
                            for n in self.names(fib_path(115.0))))
        self.assertTrue(any("Deep Retracement" in n
                            for n in self.names(fib_path(103.6))))

    def test_bear_zones(self):
        self.assertTrue(any("Golden Zone SELL" in n
                            for n in self.names(fib_path(121.0, rising=False))))
        self.assertTrue(any("38.2" in n
                            for n in self.names(fib_path(115.0, rising=False))))


def trendline_path(break_up=True):
    """Five clean touches on the line so the least-squares fit
    (which also sees the break extreme) stays close to it."""
    if break_up:
        # descending TL touches at bars 10/30/50/70/88
        closes = interp([(0, 148), (10, 160), (20, 150), (30, 155),
                         (40, 145), (50, 150), (60, 140), (70, 145),
                         (78, 136), (88, 141), (94, 133), (100, 157),
                         (104, 140)], 105)
    else:
        # ascending TL touches (lows) at bars 10/30/50/70/88
        closes = interp([(0, 82), (10, 80), (20, 90), (30, 85),
                         (40, 95), (50, 90), (60, 100), (70, 95),
                         (78, 104), (88, 99.5), (94, 107), (100, 76),
                         (104, 90)], 105)
    return ohlc(closes, spread=0.5, opens=closes - 0.05)


class TrendlineBreakTests(unittest.TestCase):
    def test_descending_trendline_break_retest_bullish(self):
        out = detect_trendline_break_retest(trendline_path(True), "H1")
        self.assertTrue(any("Bullish (desc TL" in p.name for p in out), out)

    def test_ascending_trendline_break_retest_bearish(self):
        out = detect_trendline_break_retest(trendline_path(False), "H1")
        self.assertTrue(any("Bearish (asc TL" in p.name for p in out), out)


if __name__ == "__main__":
    unittest.main()
