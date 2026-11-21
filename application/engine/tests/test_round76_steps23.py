"""Round 76 Step 2 + Step 3 regression tests.

Step 2: logutil's stdout-at-emit-time behaviour, print->logging conversion
of server/mt5_feed, swallowed-exception counters, effective-config
snapshot. Step 3: the shared scan_cycle core (orchestration, error
policies, extras, min_bars) and the scanner's connect-retry parity.
"""
import io
import re
import sys
import unittest
from unittest.mock import Mock
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace as NS

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))

import logutil  # noqa: E402
import scan_cycle  # noqa: E402


class TestLogutil(unittest.TestCase):
    def test_logger_follows_redirected_stdout(self):
        logger = logutil.get_logger("r76-test")
        buf = io.StringIO()
        with redirect_stdout(buf):
            logger.info("hello r76")
        self.assertEqual(buf.getvalue(), "hello r76\n")

    def test_server_and_feed_use_logging_not_print(self):
        bare = re.compile(r"(?<![\w.])print\(")
        for name in ("server.py", "mt5_feed.py"):
            source = (ENGINE / name).read_text(encoding="utf-8")
            self.assertIsNone(bare.search(source), name)
            self.assertIn("get_logger(__name__)", source)


class TestServerObservability(unittest.TestCase):
    def test_swallowed_counter_and_config(self):
        import server
        before = server._SWALLOWED_EXCEPTIONS.get("transport_probe", 0)
        server._note_swallowed("transport_probe")
        self.assertEqual(server._SWALLOWED_EXCEPTIONS["transport_probe"], before + 1)
        config = server._effective_config()
        self.assertEqual(config["symbol"], "BTCUSD")
        self.assertIsInstance(config["api_token_configured"], bool)
        self.assertNotIn("token", {k for k in config if "value" in k})

    def test_status_payload_carries_config_and_counters(self):
        import server
        with server.app.test_client() as client:
            payload = client.get("/api/system/status").get_json()
        self.assertIn("config", payload)
        self.assertIn("swallowed_exceptions", payload)
        self.assertEqual(payload["config"]["build"], payload["build"])


class TestScanCycle(unittest.TestCase):
    def setUp(self):
        self._orig = (scan_cycle.scan_all, scan_cycle.detect_playbooks)
        scan_cycle.scan_all = lambda df, tf: [f"base-{tf}"]
        scan_cycle.detect_playbooks = lambda df, tf: [f"pb-{tf}"]

    def tearDown(self):
        scan_cycle.scan_all, scan_cycle.detect_playbooks = self._orig

    def test_orchestration_order_and_extras(self):
        frames = {"M5": [1] * 60, "H1": [1] * 10, "D1": None}
        out = scan_cycle.scan_timeframes(
            frames, min_bars=50,
            extra_detectors=(lambda df, tf: [f"x-{tf}"],))
        self.assertEqual(out["M5"], ["base-M5", "pb-M5", "x-M5"])
        self.assertEqual(out["H1"], [])
        self.assertEqual(out["D1"], [])

    def test_strict_error_names_timeframe(self):
        def boom(df, tf):
            raise RuntimeError("detector exploded")
        scan_cycle.scan_all = boom
        with self.assertRaises(ValueError) as cm:
            scan_cycle.scan_timeframes({"M5": [1]}, strict=True,
                                       error_text=lambda e: str(e))
        self.assertIn("M5", str(cm.exception))
        self.assertIn("detector exploded", str(cm.exception))

    def test_non_strict_propagates(self):
        def boom(df, tf):
            raise RuntimeError("nope")
        scan_cycle.scan_all = boom
        with self.assertRaises(RuntimeError):
            scan_cycle.scan_timeframes({"M5": [1]})


class TestScannerRetryParity(unittest.TestCase):
    def _scanner(self, feed):
        # scanner imports mt5_feed, which needs MetaTrader5's timeframe
        # constants at module level. Install a faithful stub only if no
        # other harness has installed its fake first.
        sys.modules.setdefault("MetaTrader5", NS(
            TIMEFRAME_M1=1, TIMEFRAME_M5=5, TIMEFRAME_M15=15, TIMEFRAME_M30=30,
            TIMEFRAME_H1=16385, TIMEFRAME_H4=16388, TIMEFRAME_D1=16408,
            TIMEFRAME_W1=32769, TIMEFRAME_MN1=49153))
        import scanner as scanner_module
        obj = object.__new__(scanner_module.BTCUSDScanner)
        obj._running = True
        obj.feed = feed
        return obj, scanner_module

    def test_transient_metadata_error_retries_then_succeeds(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("MT5 initialized but terminal metadata is unavailable")
            return True

        obj, module = self._scanner(NS(connect=flaky))
        original_sleep = module.time.sleep
        module.time.sleep = lambda *_a, **_k: None
        try:
            with redirect_stdout(io.StringIO()):
                self.assertTrue(obj._connect_with_retry())
        finally:
            module.time.sleep = original_sleep
        self.assertEqual(calls["n"], 3)

    def test_other_exceptions_propagate_unchanged(self):
        error = ValueError("connect invalid")
        obj, _module = self._scanner(NS(connect=Mock(side_effect=error)))
        with self.assertRaises(ValueError) as caught:
            obj._connect_with_retry()
        self.assertIs(caught.exception, error)

    def test_false_return_is_not_retried(self):
        calls = {"n": 0}

        def unavailable():
            calls["n"] += 1
            return False

        obj, _module = self._scanner(NS(connect=unavailable))
        self.assertFalse(obj._connect_with_retry())
        self.assertEqual(calls["n"], 1)


if __name__ == "__main__":
    unittest.main()
