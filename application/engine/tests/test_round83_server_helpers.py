"""Round 83 Bundle 3: server confluence helpers + route error arms,
with the signal_filter regime/bias rider.

Baseline (Round 82 extraction): server.py 85.3% with the missed lines
concentrated in _score_conf / _save_best_setups_to_db (lines ~1407-1456),
api_position_size and the db-route guards; signal_filter.py 81.3% with
its regime-classifier and HTF-bias arms unhit. The helpers are driven
directly with crafted signal dicts (save_setup / setup_already_fired
patched in the server namespace — no real DB writes), routes through
the Flask test client, and the regime arms with probed frame crafts.
api_db_clear is only exercised on its rejection arms — the real
deletion path is never invoked from tests.
"""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import server
from signal_filter import compute_htf_bias, compute_regime


def sig(name, direction="BULLISH", conf=90.0, rr=2.0, tf="M15", type_="",
        entry=100000.0):
    return {"name": name, "direction": direction, "confidence": conf,
            "rr": rr, "timeframe": tf, "type": type_, "entry": entry,
            "sl": entry - 500, "tp": entry + 1000, "notes": "note"}


def category_signals(conf=90.0):
    """One matched signal per confluence category family."""
    return [
        sig("Support-Flip Reversal", conf=conf),
        sig("EMA Stack Bullish", conf=conf),
        sig("RSI Oversold Bounce", conf=conf),
        sig("BOS Break Confirmed", conf=conf),
        sig("Engulfing Candle", conf=conf, type_="CANDLE"),
        sig("Round Number Bounce", conf=conf),
        sig("VWAP Reclaim", conf=conf),
        sig("OTE Zone Entry", conf=conf),
        sig("Killzone London Sweep", conf=conf),
        sig("Fib Retracement Hold", conf=conf),
        sig("London Session", conf=conf, type_="SESSION"),
    ]


class ScoreConfTests(unittest.TestCase):
    def test_counts_distinct_categories_for_matching_direction(self):
        score, cats = server._score_conf(category_signals(), "BUY")
        self.assertGreaterEqual(score, 8)
        self.assertIn("strategy", cats)
        self.assertIn("fibonacci", cats)

    def test_direction_and_rr_gates(self):
        signals = category_signals()
        score, _ = server._score_conf(signals, "SELL")
        self.assertEqual(score, 0)
        low_rr = [dict(s, rr=1.0) for s in signals]
        score, _ = server._score_conf(low_rr, "BUY")
        self.assertEqual(score, 0)

    def test_malformed_signal_is_swallowed_per_category(self):
        signals = category_signals()
        signals.append({"direction": "BULLISH", "rr": 2.0})  # no name/type
        score, _ = server._score_conf(signals, "BUY")
        self.assertGreaterEqual(score, 8)


class SaveBestSetupsTests(unittest.TestCase):
    def run_save(self, signals, fired=False, save_error=None):
        saves = []

        def fake_save(payload):
            if save_error:
                raise save_error
            saves.append(payload)
            return 42

        with patch.object(server, "setup_already_fired",
                          return_value=fired), \
             patch.object(server, "save_setup", side_effect=fake_save):
            server._save_best_setups_to_db(signals)
        return saves

    def test_grade_a_save_with_lead_preference(self):
        signals = category_signals(conf=95.0)
        signals.append(sig("Plain High Confidence", conf=99.0))
        saves = self.run_save(signals)
        self.assertEqual(len(saves), 1)
        self.assertEqual(saves[0]["grade"], "A")
        self.assertEqual(saves[0]["direction"], "BUY")
        # The named strategy lead wins over the higher-confidence plain one.
        self.assertEqual(saves[0]["name"], "Support-Flip Reversal")
        self.assertGreaterEqual(saves[0]["confluence_score"], 6)

    def test_bearish_dominance_saves_sell(self):
        signals = [dict(s, direction="BEARISH")
                   for s in category_signals(conf=80.0)]
        saves = self.run_save(signals)
        self.assertEqual(len(saves), 1)
        self.assertEqual(saves[0]["direction"], "SELL")
        self.assertEqual(saves[0]["grade"], "B")

    def test_balanced_sentiment_and_weak_confluence_skip(self):
        bulls = category_signals(conf=50.0)
        bears = [dict(s, direction="BEARISH", name=s["name"] + " X")
                 for s in category_signals(conf=50.0)]
        self.assertEqual(self.run_save(bulls + bears), [])
        weak = [sig("RSI Only", conf=95.0), sig("MACD Only", conf=95.0),
                sig("Stoch Only", conf=95.0)]
        self.assertEqual(self.run_save(weak), [])

    def test_already_fired_and_save_error_are_contained(self):
        signals = category_signals(conf=95.0)
        self.assertEqual(self.run_save(signals, fired=True), [])
        self.assertEqual(
            self.run_save(signals, save_error=RuntimeError("db down")), [])


class RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = server.app.test_client()

    def test_position_size_valid_and_invalid(self):
        ok = self.client.get(
            "/api/position-size?balance=10000&risk_pct=1&entry=100000"
            "&sl=99000&tick_size=0.1&tick_value=0.1")
        self.assertEqual(ok.status_code, 200)
        bad = self.client.get("/api/position-size?balance=abc")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("error", bad.get_json())

    def test_db_export_success_and_failure(self):
        with patch.object(server, "export_to_json",
                          return_value={"rows": 3}):
            resp = self.client.post("/api/db/export")
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.get_json()["ok"])
        with patch.object(server, "export_to_json",
                          side_effect=RuntimeError("io")):
            resp = self.client.post("/api/db/export")
            self.assertEqual(resp.status_code, 500)

    def test_db_clear_rejection_arms_only(self):
        resp = self.client.post("/api/db/clear", data="not-json",
                                content_type="text/plain")
        self.assertEqual(resp.status_code, 400)
        resp = self.client.post("/api/db/clear", json={"confirm": "nope"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("confirmation", resp.get_json()["error"])


def frame(closes, ranges):
    closes = np.asarray(closes, dtype=float)
    ranges = np.asarray(ranges, dtype=float)
    index = pd.date_range("2026-01-01", periods=len(closes), freq="1h",
                          tz="UTC")
    return pd.DataFrame({
        "Open": closes, "High": closes + ranges / 2,
        "Low": closes - ranges / 2, "Close": closes,
        "Volume": np.full(len(closes), 1000.0)}, index=index)


class RegimeAndBiasTests(unittest.TestCase):
    def test_volatile_regime(self):
        closes = np.concatenate([np.full(280, 100000.0),
                                 100000 + np.tile([800.0, -800.0], 10)])
        ranges = np.concatenate([np.full(280, 20.0), np.full(20, 2000.0)])
        self.assertEqual(compute_regime(frame(closes, ranges))["name"],
                         "VOLATILE")

    def test_trending_and_ranging_regimes(self):
        n = 300
        up = frame(95000 + np.arange(n) * 30.0, np.full(n, 60.0))
        down = frame(104000 - np.arange(n) * 30.0, np.full(n, 60.0))
        chop = frame(100000 + np.tile([5.0, -5.0], 150), np.full(n, 30.0))
        self.assertEqual(compute_regime(up)["name"], "TRENDING_UP")
        self.assertEqual(compute_regime(down)["name"], "TRENDING_DOWN")
        self.assertEqual(compute_regime(chop)["name"], "RANGING")

    def test_htf_bias_directions_weights_and_short_history(self):
        n = 300
        up = frame(95000 + np.arange(n) * 30.0, np.full(n, 60.0))
        down = frame(104000 - np.arange(n) * 30.0, np.full(n, 60.0))
        self.assertEqual(compute_htf_bias(up)["bias"], "BULL")
        self.assertEqual(compute_htf_bias(down)["bias"], "BEAR")
        # H4 carries double weight: a bearish H4 outweighs a bullish H1.
        self.assertEqual(compute_htf_bias(up, down)["bias"], "BEAR")
        short = compute_htf_bias(up.iloc[:30])
        self.assertEqual(short["bias"], "NEUTRAL")
        self.assertEqual(short["strength"], 0)


if __name__ == "__main__":
    unittest.main()
