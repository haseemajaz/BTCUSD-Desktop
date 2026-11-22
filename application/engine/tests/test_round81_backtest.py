"""Round 81 Bundle 3: the backtest-core tranche.

backtest.py sat at 74% - the lowest core engine module after
Round 80's scanner tranche. These tests drive the real seams
the module exposes: scan_all is stubbed at backtest's own
namespace (the same detector seam the live scanner uses),
filter_confirmed_entries is stubbed to identity at its home
module (run() imports it per call), and run_backtest runs
against a fake MT5Feed with RESULTS_FILE redirected - no
production code changes, no assertion weakened.
"""
import io
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np
import pandas as pd

import backtest
from backtest import (
    BacktestTrade, Backtester, _infer_timeframe, _legacy_control,
    analyze_results, confluence_score, data_fingerprint, detect_regime,
    monte_carlo, run_backtest,
)
from patterns import Direction


def mk(close, width=0.5, freq="1h"):
    close = np.asarray(close, dtype=float)
    idx = pd.date_range("2026-01-01", periods=len(close), freq=freq, tz="UTC")
    return pd.DataFrame({
        "Open": close - 0.1, "High": close + width, "Low": close - width,
        "Close": close, "Volume": np.full(len(close), 10.0)}, index=idx)


def quiet(fn, *a, **kw):
    with redirect_stdout(io.StringIO()):
        return fn(*a, **kw)


class LegacyControlTests(unittest.TestCase):
    def test_bool_and_garbage_rejected(self):
        for bad in (True, "abc", object()):
            with self.subTest(bad=type(bad).__name__):
                with self.assertRaises(ValueError):
                    _legacy_control(bad, "control")

    def test_nonfinite_real_rejected(self):
        with self.assertRaises(ValueError):
            _legacy_control(float("inf"), "control")

    def test_underflowing_decimal_text_rejected(self):
        with self.assertRaises(ValueError):
            _legacy_control("1e-400", "control")

    def test_numeric_forms_accepted(self):
        self.assertEqual(_legacy_control("68.5", "c"), 68.5)
        self.assertEqual(_legacy_control(Decimal("2.5"), "c"), 2.5)
        self.assertEqual(_legacy_control(7, "c"), 7.0)


class InferTimeframeTests(unittest.TestCase):
    def test_non_datetime_index_rejected(self):
        df = mk([100, 101, 102])
        df.index = pd.RangeIndex(3)
        with self.assertRaises(ValueError):
            _infer_timeframe(df)

    def test_duplicate_timestamps_rejected(self):
        df = mk([100, 101, 102])
        df.index = pd.DatetimeIndex([df.index[0], df.index[0], df.index[2]])
        with self.assertRaises(ValueError):
            _infer_timeframe(df)

    def test_irregular_spacing_rejected(self):
        df = mk([100, 101, 102, 103])
        idx = [df.index[0], df.index[1], df.index[2],
               df.index[2] + pd.Timedelta(hours=3)]
        df.index = pd.DatetimeIndex(idx)
        with self.assertRaises(ValueError):
            _infer_timeframe(df)

    def test_supported_interval_inferred(self):
        self.assertEqual(_infer_timeframe(mk([100, 101], freq="5min")), "M5")


class RegimeTests(unittest.TestCase):
    def test_trending_up_and_down(self):
        n = 250
        up = mk(100 + np.linspace(0, 40, n) + np.sin(np.arange(n) / 6) * 0.3)
        down = mk(140 - np.linspace(0, 40, n) + np.sin(np.arange(n) / 6) * 0.3)
        self.assertEqual(detect_regime(up)["regime"], "TRENDING_UP")
        self.assertEqual(detect_regime(down)["regime"], "TRENDING_DOWN")

    def test_volatile(self):
        df = mk(100 + np.linspace(0, 5, 250) + np.sin(np.arange(250) / 6))
        df.loc[df.index[-20:], "High"] = df["Close"].iloc[-20:] + 8
        df.loc[df.index[-20:], "Low"] = df["Close"].iloc[-20:] - 8
        self.assertEqual(detect_regime(df)["regime"], "VOLATILE")

    def test_ranging(self):
        rng = np.random.default_rng(11)
        df = mk(100 + rng.normal(0, 0.4, 250), width=0.15)
        self.assertEqual(detect_regime(df)["regime"], "RANGING")

    def test_breakout(self):
        n = 250
        width = np.concatenate([np.full(80, 2.0), np.full(120, 0.15),
                                np.full(35, 0.5), np.full(15, 1.05)])
        close = 100 + np.sin(np.arange(n) / 1.2) * 1.6
        close = close - (close[-1] - 100)
        idx = pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC")
        df = pd.DataFrame({
            "Open": close - 0.1, "High": close + width, "Low": close - width,
            "Close": close, "Volume": np.full(n, 10.0)}, index=idx)
        self.assertEqual(detect_regime(df)["regime"], "BREAKOUT")

    def test_neutral(self):
        n = 250
        df = mk(100 + np.sin(np.arange(n) / 25) * 2 + np.linspace(0, 1, n),
                width=1.0)
        self.assertEqual(detect_regime(df)["regime"], "NEUTRAL")


class ConfluenceTests(unittest.TestCase):
    def sig(self, name, ptype="CHART", direction=Direction.BULLISH):
        return NS(name=name, direction=direction, ptype=NS(value=ptype))

    def test_all_categories_grade_a_plus(self):
        signals = [
            self.sig("Consolidation Breakout"),
            self.sig("EMA Stack Bullish"),
            self.sig("RSI Divergence"),
            self.sig("Bullish BOS"),
            self.sig("Engulfing", ptype="CANDLE"),
            self.sig("Round Number Bounce"),
            self.sig("OBV Rising"),
            self.sig("London Open", ptype="SESSION"),
            self.sig("OTE Zone Retest"),
            self.sig("Alligator Eating"),
        ]
        result = confluence_score(signals, "BUY")
        self.assertEqual(result["score"], 10)
        self.assertEqual(result["grade"], "A+")

    def test_partial_and_empty_grades(self):
        three = [self.sig("EMA Cross"), self.sig("MACD Cross"),
                 self.sig("Engulfing", ptype="CANDLE")]
        self.assertEqual(confluence_score(three, "BUY")["grade"], "B")
        self.assertEqual(confluence_score([], "BUY")["grade"], "F")
        two = [self.sig("EMA Cross"), self.sig("MACD Cross")]
        self.assertEqual(confluence_score(two, "BUY")["grade"], "C")
        five = three + [self.sig("VWAP Reclaim"), self.sig("FVG Fill")]
        self.assertEqual(confluence_score(five, "BUY")["grade"], "A")

    def test_opposite_direction_ignored(self):
        bear = [self.sig("EMA Cross", direction=Direction.BEARISH)]
        self.assertEqual(confluence_score(bear, "BUY")["score"], 0)
        self.assertEqual(confluence_score(bear, "SELL")["score"], 1)


def trade(direction="BUY", entry=100.0, sl=99.0, tp=102.0, **kw):
    base = dict(id=1, strategy="t", ptype="CHART", direction=direction,
                timeframe="M5", entry=entry, stop_loss=sl, take_profit=tp,
                rr=2.0, confidence=80.0, bar_index=0, timestamp="x")
    base.update(kw)
    return BacktestTrade(**base)


def sim_frame(rows):
    arr = np.array(rows, dtype=float)  # (open, high, low, close) per bar
    idx = pd.date_range("2026-01-01", periods=len(rows), freq="5min", tz="UTC")
    return pd.DataFrame({"Open": arr[:, 0], "High": arr[:, 1],
                         "Low": arr[:, 2], "Close": arr[:, 3],
                         "Volume": np.full(len(rows), 10.0)}, index=idx)


class SimulateTests(unittest.TestCase):
    def setUp(self):
        self.bt = Backtester(lookback_bars=2, min_bars_forward=5)

    def run_sim(self, tr, rows, start=0):
        self.bt._simulate(tr, sim_frame(rows), start)
        return tr

    def test_buy_intrabar_stop(self):
        tr = self.run_sim(trade(), [(100, 101, 99.5, 100.5),
                                    (100.5, 101, 98.5, 99.0)])
        self.assertEqual((tr.outcome, tr.pnl_r), ("loss", -1.0))

    def test_buy_gap_through_stop(self):
        tr = self.run_sim(trade(), [(100, 101, 99.5, 100.5),
                                    (98.0, 98.5, 97.5, 98.0)])
        self.assertEqual((tr.outcome, tr.exit_price, tr.pnl_r),
                         ("loss", 98.0, -2.0))

    def test_buy_target(self):
        tr = self.run_sim(trade(), [(100, 101, 99.5, 100.5),
                                    (100.5, 102.5, 100.0, 102.0)])
        self.assertEqual((tr.outcome, tr.pnl_r), ("win", 2.0))

    def test_buy_expired_marks_to_last_close(self):
        rows = [(100, 100.8, 99.6, 100.4)] * 4 + [(100.4, 101.0, 99.8, 101.0)]
        tr = self.run_sim(trade(), rows)
        self.assertEqual((tr.outcome, tr.pnl_r), ("expired", 1.0))

    def test_sell_intrabar_stop(self):
        tr = self.run_sim(trade("SELL", sl=101.0, tp=98.0),
                          [(100, 100.5, 99.5, 99.8),
                           (99.8, 101.5, 99.0, 100.5)])
        self.assertEqual((tr.outcome, tr.pnl_r), ("loss", -1.0))

    def test_sell_gap_through_stop(self):
        tr = self.run_sim(trade("SELL", sl=101.0, tp=98.0),
                          [(100, 100.5, 99.5, 99.8),
                           (102.0, 102.5, 101.5, 102.0)])
        self.assertEqual((tr.outcome, tr.exit_price, tr.pnl_r),
                         ("loss", 102.0, -2.0))

    def test_sell_target(self):
        tr = self.run_sim(trade("SELL", sl=101.0, tp=98.0),
                          [(100, 100.5, 99.5, 99.8),
                           (99.8, 100.2, 97.5, 98.0)])
        self.assertEqual((tr.outcome, tr.pnl_r), ("win", 2.0))

    def test_sell_expired(self):
        rows = [(100, 100.4, 99.4, 99.6)] * 4 + [(99.6, 100.0, 99.0, 99.0)]
        tr = self.run_sim(trade("SELL", sl=101.0, tp=98.0), rows)
        self.assertEqual((tr.outcome, tr.pnl_r), ("expired", 1.0))


def pattern(name="Test Pattern", direction=Direction.BULLISH, signal="BUY",
            confidence=80.0, stop=99.0, target=102.0, timestamp=None):
    return NS(name=name, direction=direction, signal=signal,
              confidence=confidence, stop_loss=stop, take_profit=target,
              ptype=NS(value="CHART"), timestamp=timestamp)


class RunLoopTests(unittest.TestCase):
    def frame(self, n=14):
        close = 100 + np.linspace(0, 1.3, n)
        return mk(close, width=0.4, freq="5min")

    def run_with(self, emit, frame=None):
        bt = Backtester(lookback_bars=5, min_bars_forward=3)
        df = self.frame() if frame is None else frame
        with patch.object(backtest, "scan_all",
                          lambda sub, tf: emit(len(sub), sub)), \
             patch("signal_lifecycle.filter_confirmed_entries",
                   lambda pats: (pats, {})):
            return quiet(bt.run, df, "M5", min_confidence=68.0)

    def test_valid_buy_becomes_trade(self):
        df = self.frame()
        nxt = float(df["Open"].iloc[8])
        trades = self.run_with(
            lambda n, sub: [pattern(stop=nxt - 1, target=nxt + 2,
                                    timestamp=sub.index[-1])] if n == 8 else [],
            frame=df)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0].direction, "BUY")

    def test_filters_reject(self):
        df = self.frame()
        nxt = float(df["Open"].iloc[8])
        cases = {
            "low confidence": pattern(confidence=50.0),
            "neutral": pattern(direction=Direction.NEUTRAL),
            "nan confidence": pattern(confidence=float("nan")),
            "text confidence": pattern(confidence="high"),
            "bad geometry": pattern(stop=nxt + 1, target=nxt + 2),
        }
        for label, pat in cases.items():
            with self.subTest(label=label):
                pat.timestamp = df.index[7]
                trades = self.run_with(
                    lambda n, sub, p=pat: [p] if n == 8 else [], frame=df)
                self.assertEqual(trades, [])

    def test_duplicate_signal_fires_once(self):
        df = self.frame()
        nxt = float(df["Open"].iloc[8])
        pat = pattern(stop=nxt - 1, target=nxt + 2, timestamp=df.index[7])
        trades = self.run_with(
            lambda n, sub: [pat] if n in (8, 9) else [], frame=df)
        self.assertEqual(len(trades), 1)

    def test_detector_failure_aborts(self):
        bt = Backtester(lookback_bars=5, min_bars_forward=3)
        with patch.object(backtest, "scan_all",
                          side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                quiet(bt.run, self.frame(), "M5")


class BacktesterGuardTests(unittest.TestCase):
    def test_init_validation(self):
        for kw in (dict(lookback_bars=1), dict(lookback_bars=True),
                   dict(min_bars_forward=0)):
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError):
                    Backtester(**kw)

    def test_run_validation(self):
        bt = Backtester(lookback_bars=5, min_bars_forward=3)
        df = mk(100 + np.linspace(0, 1, 14), width=0.4, freq="5min")
        with self.assertRaises(ValueError):
            bt.run(df, "X9")
        with self.assertRaises(ValueError):
            quiet(bt.run, df, "M5", min_confidence=101)
        with self.assertRaises(ValueError):
            quiet(bt.run, df, "M5", min_confidence="abc")

    def test_short_frame_returns_empty(self):
        bt = Backtester(lookback_bars=5, min_bars_forward=3)
        df = mk(100 + np.linspace(0, 0.7, 8), width=0.4, freq="5min")
        self.assertEqual(quiet(bt.run, df, "M5"), [])


class AnalyzeResultsTests(unittest.TestCase):
    def valid(self, **kw):
        base = dict(outcome="win", pnl_r=2.0, exit_price=102.0)
        base.update(kw)
        return trade(**base)

    def test_invalid_trades_rejected(self):
        cases = {
            "unresolved outcome": self.valid(outcome="pending"),
            "bad direction": self.valid(direction="HOLD"),
            "non-finite": self.valid(pnl_r=float("nan")),
            "win with negative R": self.valid(pnl_r=-1.0),
            "loss with positive R": self.valid(outcome="loss", pnl_r=1.0),
        }
        for label, tr in cases.items():
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    analyze_results([tr])

    def test_all_expired_has_no_decided_stats(self):
        tr = self.valid(outcome="expired", pnl_r=0.5)
        result = analyze_results([tr])
        self.assertEqual(result["win_rate"], 0)
        # total_trades counts DECIDED trades by design (line 646:
        # expired observations are disclosed, not counted as trades).
        self.assertEqual(result["total_trades"], 0)


class MonteCarloTests(unittest.TestCase):
    def test_invalid_configurations_rejected(self):
        for args in ((101, 2.0, -1.0), (50, -1.0, -1.0), (50, 0.0, -1.0),
                     (50, 2.0, 0.0)):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    monte_carlo(*args, n_trades=2, n_simulations=2)

    def test_valid_small_run(self):
        result = monte_carlo(50, 2.0, -1.0, n_trades=3, n_simulations=2)
        self.assertEqual(result["n_simulations"], 2)
        self.assertIn("p50", result)


class FingerprintTests(unittest.TestCase):
    def test_empty_and_none_frames(self):
        empty = data_fingerprint({})
        self.assertEqual(len(empty), 64)
        self.assertEqual(data_fingerprint({"M5": None}), empty)

    def test_real_frame_changes_digest(self):
        self.assertNotEqual(data_fingerprint({"M5": mk([100, 101, 102])}),
                            data_fingerprint({}))


class RunBacktestTests(unittest.TestCase):
    def test_argument_validation(self):
        for kw in (dict(timeframes="M5"), dict(timeframes=[]),
                   dict(timeframes=["M5", "M5"]), dict(timeframes=["M5"], bars=100),
                   dict(timeframes=["M5"], bars=181, min_confidence=101)):
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError):
                    quiet(run_backtest, **kw)

    def test_unavailable_mt5_returns_none(self):
        with patch.object(backtest, "MT5_AVAILABLE", False):
            self.assertIsNone(quiet(run_backtest, timeframes=["M5"], bars=200))

    def test_full_run_with_fake_feed(self):
        close = 100 + np.linspace(0, 30, 250)
        frame = mk(close, width=0.8, freq="5min")

        def emit(n, sub):
            if n in (160, 175):
                nxt = 100 + (n / 250) * 30 - 0.1
                return [pattern(stop=nxt - 1, target=nxt + 1.5,
                                timestamp=sub.index[-1])]
            return []

        feed = NS(connect=lambda: True, disconnect=lambda: None,
                  get_ohlcv=lambda tf, bars=500: frame if tf == "M5" else None)
        with TemporaryDirectory() as tmp, \
             patch.object(backtest, "MT5_AVAILABLE", True), \
             patch.object(backtest, "MT5Feed", lambda sym: feed, create=True), \
             patch.object(backtest, "RESULTS_FILE", Path(tmp) / "r.json"), \
             patch.object(backtest, "scan_all",
                          lambda sub, tf: emit(len(sub), sub)), \
             patch("signal_lifecycle.filter_confirmed_entries",
                   lambda pats: (pats, {})):
            results = quiet(run_backtest, timeframes=["M5", "M15"], bars=250)
        self.assertIsNotNone(results)
        self.assertEqual(results["total_trades"], 2)
        self.assertEqual(results["engine"]["name"], "legacy")
        self.assertEqual(len(results["engine"]["data_fingerprint"]), 64)
        self.assertIn("monte_carlo", results)


if __name__ == "__main__":
    unittest.main()
