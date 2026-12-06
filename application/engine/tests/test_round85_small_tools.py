"""Round 85 Bundle 3: small-tool sweep.

The remaining percentage debt sat in tiny files: the coverage-floors
checker's own main() (59.4%), logutil's handler edge arms, and the
two one-shot diagnostic scripts (public_data_check 21.4%,
diagnose_mt5_history 25.9%) whose mains were never driven. Each is
driven here with its external dependency faked at the module seam —
a canned public-data snapshot, a fake MT5 feed module — and the
floors checker runs against temp coverage JSON. No network, no MT5.
"""
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FloorsCheckerMainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checker = load_module(
            "check_coverage_floors_r85",
            ROOT / "scripts" / "check_coverage_floors.py")

    def run_main(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = self.checker.main(argv)
        return code, buf.getvalue()

    def write_cov(self, td, pct):
        data = {"files": {
            f"engine/{name}": {"summary": {"percent_covered": pct}}
            for name in self.checker.FLOORS}}
        path = Path(td) / "cov.json"
        path.write_text(json.dumps(data))
        return str(path)

    def test_usage_error(self):
        code, out = self.run_main(["prog"])
        self.assertEqual(code, 2)
        self.assertIn("usage:", out)

    def test_passing_floors_return_zero(self):
        with tempfile.TemporaryDirectory() as td:
            code, out = self.run_main(["prog", self.write_cov(td, 100.0)])
        self.assertEqual(code, 0)
        self.assertIn("Coverage floors OK", out)

    def test_violations_return_one(self):
        with tempfile.TemporaryDirectory() as td:
            code, out = self.run_main(["prog", self.write_cov(td, 10.0)])
        self.assertEqual(code, 1)
        self.assertIn("Coverage floor violations:", out)


class LogutilHandlerTests(unittest.TestCase):
    def test_emit_with_missing_stdout_is_a_noop(self):
        import logutil
        handler = logutil._StdoutHandler()
        record = logutil.logging.LogRecord(
            "x", logutil.logging.INFO, __file__, 1, "hello", (), None)
        with patch.object(sys, "stdout", None):
            handler.emit(record)  # must not raise

    def test_emit_swallows_stream_errors(self):
        import logutil
        handler = logutil._StdoutHandler()

        class ExplodingStream:
            def write(self, _):
                raise OSError("gone")

            def flush(self):
                pass

        record = logutil.logging.LogRecord(
            "x", logutil.logging.INFO, __file__, 1, "hello", (), None)
        with patch.object(sys, "stdout", ExplodingStream()):
            handler.emit(record)  # must not raise


class PublicDataCheckTests(unittest.TestCase):
    def test_main_prints_canned_snapshot(self):
        import public_data_check

        class FakeHub:
            def __init__(self, **kwargs):
                pass

            def refresh_once(self):
                return {"feeds": {
                    "feed_a": {"status": "online",
                               "data": {"price": 97000.5}},
                    "feed_b": {"status": "offline", "data": None,
                               "error": "timeout"}},
                    "online": 1, "total": 2,
                    "reference_price": 97000.5}

            def stop(self):
                pass

        buf = io.StringIO()
        with patch.object(public_data_check, "PublicDataHub", FakeHub), \
                redirect_stdout(buf):
            public_data_check.main()
        out = buf.getvalue()
        self.assertIn("feed_a", out)
        self.assertIn("Online: 1/2", out)


class DiagnoseHistoryTests(unittest.TestCase):
    def test_missing_mt5_exits_with_code_2(self):
        import diagnose_mt5_history
        # Hermetic: another suite file installs a stub MetaTrader5 in
        # sys.modules, which would let mt5_feed import. Forcing the
        # mt5_feed entry to None makes the import fail deterministically.
        with patch.dict(sys.modules, {"mt5_feed": None}), \
                patch.object(sys, "argv", ["diagnose"]):
            with self.assertRaises(SystemExit) as ctx:
                diagnose_mt5_history.main()
        self.assertEqual(ctx.exception.code, 2)

    def test_happy_path_writes_payload(self):
        import diagnose_mt5_history

        class FakeFeed:
            def __init__(self, symbol):
                self.symbol = symbol

            def connect(self):
                return True

            def disconnect(self):
                pass

        fake_mt5 = ModuleType("mt5_feed")
        fake_mt5.MT5Feed = FakeFeed
        written = {}
        with patch.dict(sys.modules, {"mt5_feed": fake_mt5}), \
                patch.object(sys, "argv",
                             ["diagnose", "--symbol", "BTCUSD",
                              "--output", "out.json"]), \
                patch.object(diagnose_mt5_history,
                             "collect_live_histories",
                             return_value=({"H1": object()},
                                           {"H1": {"ok": True}})), \
                patch.object(diagnose_mt5_history,
                             "history_signal_gate",
                             return_value={"pass": True}), \
                patch.object(diagnose_mt5_history, "atomic_json_write",
                             lambda path, payload: written.update(
                                 path=path, payload=payload)), \
                redirect_stdout(io.StringIO()):
            code = diagnose_mt5_history.main()
        self.assertEqual(code, 0)
        self.assertEqual(written["path"], "out.json")
        self.assertEqual(written["payload"]["symbol"], "BTCUSD")
        self.assertEqual(written["payload"]["timeframes_ready"], ["H1"])


if __name__ == "__main__":
    unittest.main()
