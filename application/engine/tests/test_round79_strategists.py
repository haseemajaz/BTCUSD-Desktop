"""Round 79 Bundle 2: coverage for the strategy layer.

The Round 79 audit found the coverage tail one layer above
patterns.py: playbook_strategies.py at 56% with whole strategy
bodies unexecuted (lines 49-81, 124-157) and mtf_engine.py at
55% with the MTFDecisionFunction.__call__ pipeline (74-118)
never run end to end. Both are deterministic functions of OHLC
frames, so the Round 78 synthetic-regime recipe applies: build
frames whose tails are engineered so each playbook's documented
conditions hold, and assert the emitted Pattern geometry
(direction, entry/stop/target ordering) rather than mere counts.

The MTF tests run the real detector + signal-filter pipeline
over synthetic frames (no MT5), including the closed-candle
alignment rule that prevents look-ahead, a blocking news gate,
and a pass-through router.
"""
import sys
import unittest
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import playbook_strategies as pb
from mtf_engine import MTFDecisionFunction, closed_history, timeframe_delta


def frame(closes, spread=0.35, seed=3, vol=1000.0, freq="15min"):
    closes = np.asarray(closes, dtype=float)
    rng = np.random.default_rng(seed)
    opens = np.empty_like(closes)
    opens[0] = closes[0]
    opens[1:] = closes[:-1]
    wick = np.abs(rng.normal(0, spread, len(closes)))
    highs = np.maximum(opens, closes) + wick
    lows = np.minimum(opens, closes) - wick
    idx = pd.date_range("2026-01-01", periods=len(closes), freq=freq, tz="UTC")
    return pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes,
         "Volume": np.full(len(closes), float(vol))}, index=idx)


def set_bar(df, pos, **fields):
    for col, value in fields.items():
        df.iloc[pos, df.columns.get_loc(col)] = value


def names(out):
    return [p.name for p in out]


class TrendPullbackTests(unittest.TestCase):
    def _trend(self, rising):
        n = 300
        t = np.arange(n)
        closes = (100 + 0.22 * t if rising else 400 - 0.22 * t) + 6 * np.sin(t / 40)
        df = frame(closes)
        e20 = float(df["Close"].ewm(span=20, adjust=False).mean().iloc[-1])
        s = 1 if rising else -1
        set_bar(df, -3, Close=e20 + s * 1.0,
                **({"Low": e20 - 0.5} if rising else {"High": e20 + 0.5}))
        set_bar(df, -2, Close=e20 + s * 2.0)
        set_bar(df, -1, Open=e20 + s * 1.5, Close=e20 + s * 3.0,
                **({"High": e20 + 3.4} if rising else {"Low": e20 - 3.4}))
        return df

    def test_long_fires_with_valid_geometry(self):
        out = pb.detect_trend_pullback(self._trend(True), "H1")
        self.assertEqual(names(out), ["PB:TREND_PULLBACK_LONG"])
        p = out[0]
        self.assertLess(p.stop_loss, p.entry)
        self.assertGreater(p.take_profit, p.entry)

    def test_short_fires_with_valid_geometry(self):
        out = pb.detect_trend_pullback(self._trend(False), "H1")
        self.assertEqual(names(out), ["PB:TREND_PULLBACK_SHORT"])
        p = out[0]
        self.assertGreater(p.stop_loss, p.entry)
        self.assertLess(p.take_profit, p.entry)

    def test_ranging_frame_fires_nothing(self):
        t = np.arange(300)
        df = frame(100 + 2 * np.sin(t / 9.0))
        self.assertEqual(pb.detect_trend_pullback(df, "H1"), [])

    def test_short_frame_and_none(self):
        self.assertEqual(pb.detect_trend_pullback(frame([100.0] * 50), "H1"), [])
        self.assertEqual(pb.detect_trend_pullback(None, "H1"), [])


class DonchianBreakoutTests(unittest.TestCase):
    def _breakout(self, up):
        df = frame(np.concatenate([np.full(59, 100.0), [103.0]]), spread=0.1)
        if up:
            set_bar(df, -1, Open=100.2, High=103.6, Low=100.0, Volume=1400.0)
        else:
            set_bar(df, -1, Open=99.8, Close=97.0, High=100.0, Low=96.4,
                    Volume=1400.0)
        return df

    def test_long(self):
        out = pb.detect_donchian_breakout(self._breakout(True), "H1")
        self.assertEqual(names(out), ["PB:DONCHIAN_BREAKOUT_LONG"])
        self.assertGreater(out[0].take_profit, out[0].entry)

    def test_short(self):
        out = pb.detect_donchian_breakout(self._breakout(False), "H1")
        self.assertEqual(names(out), ["PB:DONCHIAN_BREAKOUT_SHORT"])
        self.assertLess(out[0].take_profit, out[0].entry)

    def test_no_volume_column_still_fires(self):
        df = self._breakout(False).drop(columns=["Volume"])
        self.assertEqual(names(pb.detect_donchian_breakout(df, "H1")),
                         ["PB:DONCHIAN_BREAKOUT_SHORT"])

    def test_flat_frame_and_short_frame(self):
        self.assertEqual(pb.detect_donchian_breakout(frame([100.0] * 60), "H1"), [])
        self.assertEqual(pb.detect_donchian_breakout(frame([100.0] * 10), "H1"), [])
        self.assertEqual(pb.detect_donchian_breakout(None, "H1"), [])


class RangeMeanReversionTests(unittest.TestCase):
    def _range(self):
        t = np.arange(90)
        rng = np.random.default_rng(11)
        closes = 100 + 4.5 * np.sin(t / 1.1) + rng.normal(0, 0.3, 90)
        return frame(closes, spread=0.15)

    def test_long_at_range_low(self):
        df = self._range()
        lo = float(df["Low"].iloc[-31:-1].min())
        set_bar(df, -1, Open=lo + 0.3, Close=lo + 0.4, High=lo + 0.55, Low=lo - 0.25)
        out = pb.detect_range_mean_reversion(df, "H1")
        self.assertEqual(names(out), ["PB:RANGE_REVERSION_LONG"])
        self.assertGreater(out[0].take_profit, out[0].entry)  # target = midpoint

    def test_short_at_range_high(self):
        df = self._range()
        hi = float(df["High"].iloc[-31:-1].max())
        set_bar(df, -1, Open=hi - 0.3, Close=hi - 0.4, Low=hi - 0.55, High=hi + 0.25)
        out = pb.detect_range_mean_reversion(df, "H1")
        self.assertEqual(names(out), ["PB:RANGE_REVERSION_SHORT"])
        self.assertLess(out[0].take_profit, out[0].entry)

    def test_trending_frame_rejected_by_adx_gate(self):
        df = frame(100 + 0.3 * np.arange(90))
        self.assertEqual(pb.detect_range_mean_reversion(df, "H1"), [])

    def test_narrow_range_rejected(self):
        t = np.arange(90)
        df = frame(100 + 0.3 * np.sin(t / 1.1), spread=0.05)
        self.assertEqual(pb.detect_range_mean_reversion(df, "H1"), [])

    def test_short_frame(self):
        self.assertEqual(pb.detect_range_mean_reversion(frame([100.0] * 30), "H1"), [])


class LiquiditySweepTests(unittest.TestCase):
    def _base(self):
        return frame(np.full(60, 100.0), spread=0.1)

    def test_sweep_short(self):
        df = self._base()
        ph = float(df["High"].iloc[-21:-1].max())
        set_bar(df, -1, Open=100.1, Close=99.9, High=ph + 1.8, Low=99.7)
        out = pb.detect_liquidity_sweep(df, "H1")
        self.assertEqual(names(out), ["PB:LIQUIDITY_SWEEP_SHORT"])
        self.assertGreater(out[0].stop_loss, out[0].entry)

    def test_sweep_long(self):
        df = self._base()
        pl = float(df["Low"].iloc[-21:-1].min())
        set_bar(df, -1, Open=99.9, Close=100.1, Low=pl - 1.8, High=100.3)
        out = pb.detect_liquidity_sweep(df, "H1")
        self.assertEqual(names(out), ["PB:LIQUIDITY_SWEEP_LONG"])
        self.assertLess(out[0].stop_loss, out[0].entry)

    def test_no_sweep_no_signal(self):
        self.assertEqual(pb.detect_liquidity_sweep(self._base(), "H1"), [])
        self.assertEqual(pb.detect_liquidity_sweep(frame([100.0] * 10), "H1"), [])


class BreakoutRetestTests(unittest.TestCase):
    def _base(self):
        return frame(np.full(50, 100.0), spread=0.2)

    def test_retest_long(self):
        df = self._base()
        res = float(df["High"].iloc[-23:-3].max())
        set_bar(df, -3, Close=res + 0.6)
        set_bar(df, -2, Close=res + 0.8)
        set_bar(df, -1, Open=res + 0.4, Close=res + 1.0, Low=res - 0.1, High=res + 1.2)
        out = pb.detect_breakout_retest(df, "H1")
        self.assertEqual(names(out), ["PB:BREAKOUT_RETEST_LONG"])
        self.assertIn(round(res, 2), [round(x, 2) for x in out[0].key_levels])

    def test_retest_short(self):
        df = self._base()
        sup = float(df["Low"].iloc[-23:-3].min())
        set_bar(df, -3, Close=sup - 0.6)
        set_bar(df, -2, Close=sup - 0.8)
        set_bar(df, -1, Open=sup - 0.4, Close=sup - 1.0, High=sup + 0.1, Low=sup - 1.2)
        out = pb.detect_breakout_retest(df, "H1")
        self.assertEqual(names(out), ["PB:BREAKOUT_RETEST_SHORT"])

    def test_no_breakout_no_signal(self):
        self.assertEqual(pb.detect_breakout_retest(self._base(), "H1"), [])
        self.assertEqual(pb.detect_breakout_retest(frame([100.0] * 10), "H1"), [])


class PlaybookAggregateTests(unittest.TestCase):
    def test_detect_playbooks_covers_registry(self):
        self.assertEqual(set(pb.PLAYBOOKS), {
            "trend_pullback", "donchian_breakout", "range_mean_reversion",
            "liquidity_sweep", "breakout_retest"})
        df = frame(np.full(50, 100.0), spread=0.2)
        sup = float(df["Low"].iloc[-23:-3].min())
        set_bar(df, -3, Close=sup - 0.6)
        set_bar(df, -2, Close=sup - 0.8)
        set_bar(df, -1, Open=sup - 0.4, Close=sup - 1.0, High=sup + 0.1, Low=sup - 1.2)
        self.assertIn("PB:BREAKOUT_RETEST_SHORT", names(pb.detect_playbooks(df, "H1")))

    def test_helpers(self):
        df = frame(100 + np.sin(np.arange(60) / 5.0), freq="1h")
        self.assertEqual(len(pb._atr_series(df)), 60)
        adx = pb._adx(df)
        self.assertTrue(0.0 <= adx <= 100.0)


class MTFEngineTests(unittest.TestCase):
    def _frames(self):
        t = np.arange(400)
        base = frame(100 + 0.15 * t + 5 * np.sin(t / 30))
        h1 = frame(100 + 0.5 * np.arange(120) + 4 * np.sin(np.arange(120) / 9),
                   freq="1h")
        h4 = frame(100 + 1.2 * np.arange(80) + 5 * np.sin(np.arange(80) / 7),
                   freq="4h")
        return base, {"H1": h1, "H4": h4, "M5": base}

    def test_timeframe_delta(self):
        self.assertEqual(timeframe_delta("M15"), timedelta(minutes=15))
        self.assertEqual(timeframe_delta("H4"), timedelta(hours=4))

    def test_closed_history_excludes_unclosed_candles(self):
        _, frames = self._frames()
        base, _ = self._frames()
        decision = base.index[-1] + timedelta(minutes=15)
        closed = closed_history(frames["H1"], "H1", decision)
        self.assertLess(len(closed), len(frames["H1"]))
        self.assertTrue(
            all(ts + timedelta(hours=1) <= decision for ts in closed.index))

    def test_call_runs_pipeline_and_returns_base_candidates(self):
        base, frames = self._frames()
        fn = MTFDecisionFunction(frames)
        out = fn(base)
        self.assertIsInstance(out, list)
        self.assertGreaterEqual(len(out), 1)

    def test_call_empty_history(self):
        base, frames = self._frames()
        fn = MTFDecisionFunction(frames)
        self.assertEqual(fn(base.iloc[:0]), [])

    def test_news_gate_blocks(self):
        class Gate:
            class Decision:
                blocked = True

            def evaluate(self, when):
                return self.Decision()

        base, frames = self._frames()
        fn = MTFDecisionFunction(frames, news_gate=Gate())
        self.assertEqual(fn(base), [])

    def test_router_and_passing_gate(self):
        class Gate:
            class Decision:
                blocked = False

            def evaluate(self, when):
                return self.Decision()

        class Router:
            def filter_results(self, filtered, regime):
                return filtered, None

        base, frames = self._frames()
        fn = MTFDecisionFunction(frames, news_gate=Gate(), router=Router())
        self.assertGreaterEqual(len(fn(base)), 1)

    def test_short_htf_frame_degrades_to_none(self):
        base, frames = self._frames()
        fn = MTFDecisionFunction({"H1": frames["H1"].iloc[:30]})
        self.assertIsInstance(fn(base), list)

    def test_constructor_validation(self):
        for kwargs in (
                {"frames": []},
                {"frames": {}, "scan_timeframes": "M15"},
                {"frames": {}, "base_timeframe": "X9"},
                {"frames": {}, "min_confidence": 101},
                {"frames": {}, "min_confidence": float("nan")},
                {"frames": {}, "min_grade": "Z"},
                {"frames": {}, "include_experimental": "yes"},
        ):
            with self.assertRaises(ValueError, msg=str(kwargs)):
                MTFDecisionFunction(**kwargs)


if __name__ == "__main__":
    unittest.main()
