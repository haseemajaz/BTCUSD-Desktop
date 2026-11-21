"""Round 77 Bundle 3 (Cycle efficiency) regression tests.

Pins: the paper loop's light publication capture (no per-second
full-state deepcopy of the heavy payloads), atomic_json_write's
change detection, the MT5 symbol negative cache + last_error tally,
and server/scanner export + quote-expiry parity.
"""
from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))

import server  # noqa: E402
from runtime_utils import atomic_json_write  # noqa: E402


class LightCaptureTests(unittest.TestCase):
    def test_heavy_payloads_blanked_scalars_kept(self):
        with server.state_lock:
            saved = dict(server.state)
            server.state.update({
                "candles": {"M5": [{"c": 1}] * 500},
                "candle_matrix": {"big": True},
                "radar": {"big": True},
                "symbol": "BTCUSD", "bid": 100.0, "ask": 100.5,
                "account": {"login": 1, "server": "S", "currency": "USD"},
                "signals": [{"event_id": "e1"}],
            })
        try:
            snapshot, gate = server._capture_publication_light()
        finally:
            with server.state_lock:
                server.state.clear()
                server.state.update(saved)
        self.assertEqual(snapshot["candles"], {})
        self.assertEqual(snapshot["candle_matrix"], {})
        self.assertEqual(snapshot["symbol"], "BTCUSD")
        self.assertEqual(snapshot["account"]["login"], 1)
        self.assertEqual(snapshot["signals"], [{"event_id": "e1"}])
        self.assertIn("ready", gate)
        # The copy is real: mutating it must not touch live state.
        snapshot["signals"].append({"event_id": "e2"})
        self.assertNotIn({"event_id": "e2"}, server.state.get("signals", []))


class AtomicWriteSkipTests(unittest.TestCase):
    def test_unchanged_payload_skips_write(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "packet.json"
            self.assertTrue(atomic_json_write(path, {"a": 1}))
            stamp = path.stat().st_mtime_ns
            self.assertFalse(atomic_json_write(path, {"a": 1}))
            self.assertEqual(path.stat().st_mtime_ns, stamp)
            self.assertTrue(atomic_json_write(path, {"a": 2}))


class _FakeMT5:
    TIMEFRAME_M1, TIMEFRAME_M5, TIMEFRAME_M15, TIMEFRAME_M30 = 1, 5, 15, 30
    TIMEFRAME_H1, TIMEFRAME_H4, TIMEFRAME_D1 = 16385, 16388, 16408
    TIMEFRAME_W1, TIMEFRAME_MN1 = 32769, 49153

    def last_error(self):
        return (1, "no symbol")


def _load_feed():
    import importlib.util
    name = "mt5_feed_r77_under_test"
    spec = importlib.util.spec_from_file_location(name, ENGINE / "mt5_feed.py")
    module = importlib.util.module_from_spec(spec)
    missing = object()
    previous = sys.modules.get("MetaTrader5", missing)
    sys.modules["MetaTrader5"] = _FakeMT5()
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        if previous is missing:
            sys.modules.pop("MetaTrader5", None)
        else:
            sys.modules["MetaTrader5"] = previous
    module.time.sleep = lambda seconds: None
    return module


class Mt5NegativeCacheTests(unittest.TestCase):
    def _feed(self):
        mt5_feed = _load_feed()
        feed = mt5_feed.MT5Feed.__new__(mt5_feed.MT5Feed)
        feed._symbol_ok = False
        feed._symbol_generation = None
        feed._symbol_failed_at = 0.0
        feed._symbol_failed_generation = None
        feed.last_error_count = 0
        feed.symbol = "BTCUSD"
        feed.requested_symbol = "BTCUSD"
        return mt5_feed, feed

    def test_failed_resolution_is_cached_per_generation(self):
        mt5_feed, feed = self._feed()
        calls = []
        feed._resolve_symbol = lambda: calls.append(1) or None
        self.assertFalse(feed.ensure_symbol())
        self.assertFalse(feed.ensure_symbol())
        self.assertEqual(len(calls), 1)  # second call served by the cache
        # A new connection generation rescans immediately.
        mt5_feed.MT5Feed._connection_generation += 1
        try:
            self.assertFalse(feed.ensure_symbol())
            self.assertEqual(len(calls), 2)
        finally:
            mt5_feed.MT5Feed._connection_generation -= 1
        # And an aged-out failure rescans too.
        feed._symbol_failed_at = time.monotonic() - (feed.NEGATIVE_CACHE_SECONDS + 1)
        self.assertFalse(feed.ensure_symbol())
        self.assertEqual(len(calls), 3)

    def test_last_error_is_counted(self):
        _mt5_feed, feed = self._feed()
        feed._note_last_error("test context")
        self.assertEqual(feed.last_error_count, 1)


class ParityTests(unittest.TestCase):
    def test_quote_expiry_threshold_has_one_source(self):
        from health_monitor import DEFAULT_MAX_TICK_AGE_SECONDS, HealthMonitor
        self.assertEqual(DEFAULT_MAX_TICK_AGE_SECONDS, 30)
        self.assertEqual(HealthMonitor().max_tick_age, 30.0)
        text = (ENGINE / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("decision_tick_age > 30", text)
        self.assertIn("DEFAULT_MAX_TICK_AGE_SECONDS", text)

    def test_server_export_uses_real_objects(self):
        text = (ENGINE / "server.py").read_text(encoding="utf-8")
        self.assertIn("filtered=final_filtered", text)
        self.assertIn("build_intelligence(", text)
        self.assertNotIn("filtered={},intelligence={}", text)


if __name__ == "__main__":
    unittest.main()
