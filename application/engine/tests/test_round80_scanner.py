"""Round 80 Bundle 3: scanner.py coverage tranche.

scanner.py was the last core module under 75% (64%, 202 missed
statements): the standalone scanner's own loop and helpers are
barely driven by the suite (the server-loop tests exercise a
different loop). This tranche drives the AST-isolated
BTCUSDScanner (the v3_9_22 harness pattern) through its loop
entry branches, one full successful cycle, the failure/retry
paths, the startup guards, and the CLI surface (parse_args +
the __main__ block). Collaborators are stubbed at the class's
module-global seam; no production code changes.
"""
import argparse
import ast
import io
import sys
import time as time_module
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd

from data_manager import TIMEFRAME_MINUTES
from live_history import frame_fingerprint
from runtime_utils import finite_number
from live_safety import validate_live_quote
from signal_lifecycle import partition_live_signals
from strategy_voter import vote

ENGINE = Path(__file__).resolve().parent.parent
NOW = datetime.now(timezone.utc)


class StopLoop(BaseException):
    """Escapes the scanner loop's except-Exception handlers."""


def frame(rows=60):
    index = pd.date_range(end=pd.Timestamp(NOW), periods=rows, freq="min")
    return pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
         "volume": 10.0, "spread": 1},
        index=index)


def fresh_tick():
    return {"bid": 100.0, "ask": 100.5, "mid": 100.25, "spread": 0.5,
            "time": datetime.now(timezone.utc)}


def make_env(extra=None):
    env = {
        "datetime": datetime, "timezone": timezone, "timedelta": timedelta,
        "validate_live_quote": validate_live_quote,
        "partition_live_signals": partition_live_signals,
        "vote": vote,
        "history_signal_gate": MagicMock(
            return_value={"blocked": False, "reason": ""}),
        "frame_fingerprint": frame_fingerprint,
        "collect_live_histories": MagicMock(return_value=({}, {})),
        "save_export_snapshot": MagicMock(),
        "TIMEFRAME_MINUTES": TIMEFRAME_MINUTES,
        "finite_number": finite_number,
        "evaluate_candle_logics": MagicMock(return_value=[]),
        "time": SimpleNamespace(
            perf_counter=time_module.perf_counter,
            sleep=MagicMock(side_effect=StopLoop)),
        # Loop collaborators (Bundle 3 stubs at the module seam).
        "merge_context": MagicMock(return_value=None),
        "scan_all": MagicMock(return_value=[]),
        "detect_playbooks": MagicMock(return_value=[]),
        "detect_bitcoin_native": MagicMock(return_value=[]),
        "detect_asian_studies": MagicMock(return_value=[]),
        "build_market_context": MagicMock(return_value={}),
        "partition_entry_candidates": MagicMock(
            side_effect=lambda raw: (raw, [])),
        "build_intelligence": MagicMock(return_value=SimpleNamespace(
            bias="NEUTRAL", confidence=0.0, psychology="calm",
            risk_state="OK", composite_score=0.0,
            recommended_posture="wait", to_dict=lambda: {})),
        "save_intelligence": MagicMock(),
        "build_candle_matrix": MagicMock(
            return_value=SimpleNamespace(to_dict=lambda: {})),
        "save_candle_matrix": MagicMock(),
        "filter_signal_map": MagicMock(
            side_effect=lambda matrix, filtered: (filtered, [])),
        "build_fib_fvg_analysis": MagicMock(
            return_value=SimpleNamespace(to_dict=lambda: {})),
        "save_fib_fvg": MagicMock(),
        "build_smc_price_action": MagicMock(return_value=SimpleNamespace()),
        "save_smc_price_action": MagicMock(),
        "build_ma_rsi_analysis": MagicMock(return_value=SimpleNamespace()),
        "save_ma_rsi": MagicMock(),
        "update_zone_tracker": MagicMock(
            return_value={"latest_events": {"events": []}}),
        "build_fib_fvg_research": MagicMock(return_value={}),
        "save_fib_fvg_research": MagicMock(),
        "scan_trade_radar": MagicMock(return_value=SimpleNamespace(
            candidates=[], to_dict=lambda: {})),
        "save_radar": MagicMock(),
        "build_export_snapshot": MagicMock(return_value={}),
        "compute_mtf_confluence": MagicMock(
            return_value={"bias": "NEUTRAL", "buy": 0, "sell": 0}),
        "format_signal_report": MagicMock(return_value=""),
        "format_trade_plan": MagicMock(return_value=""),
        "qualify_live_pattern": MagicMock(return_value=(None, {})),
        "fire_alert": MagicMock(),
    }
    env.update(extra or {})
    return env


def native(extra=None):
    node = next(
        n for n in ast.parse((ENGINE / "scanner.py").read_text()).body
        if isinstance(n, ast.ClassDef) and n.name == "BTCUSDScanner")
    env = make_env(extra)
    exec(compile(ast.Module(body=[node], type_ignores=[]),
                 "scanner.py", "exec"), env)
    obj = env["BTCUSDScanner"].__new__(env["BTCUSDScanner"])
    obj.cfg = {"symbol": "BTCUSD", "timeframes": ["M1"],
               "htf_timeframes": ["H1"], "bars": 500, "scan_interval": 10,
               "min_vote_groups": 2, "min_confidence": 72,
               "min_grade": "B", "public_data_status_every": 999,
               "intelligence_status_every": 999,
               "enable_asian_studies": False,
               "alert_sound": False, "alert_desktop": False}
    obj.audit = MagicMock()
    obj.health = SimpleNamespace(
        last_candles={}, max_tick_age=30, data_issue=None,
        tick=MagicMock(), cycle=MagicMock(), error=MagicMock(),
        candle=MagicMock(), snapshot=MagicMock(
            return_value={"healthy": True, "issues": []}))
    obj.feed = SimpleNamespace(
        symbol="BTCUSD", get_tick=MagicMock(return_value=fresh_tick()),
        get_account=MagicMock(return_value={
            "equity": 10000.0, "login": 123, "server": "Demo",
            "currency": "USD"}),
        get_symbol_spec=MagicMock(return_value={}),
        connect=MagicMock(return_value=True), disconnect=MagicMock())
    obj.checker = SimpleNamespace(check_tick=MagicMock(return_value=[]))
    obj.sf = SimpleNamespace(process=MagicMock(return_value=(
        {"M1": []}, {"bias": "NEUTRAL", "strength": 0},
        {"name": "range"}, False, "")))
    obj.router = SimpleNamespace(filter_results=MagicMock(
        side_effect=lambda filtered, regime: (filtered, [])))
    obj.news = SimpleNamespace(evaluate=MagicMock(return_value=SimpleNamespace(
        blocked=False, reason="", minutes_to_event=None)))
    obj.public_data = SimpleNamespace(
        start=MagicMock(), bitcoin_context=MagicMock(return_value={}),
        snapshot=MagicMock(return_value={
            "online": 1, "total": 1, "reference_price": None,
            "broker_deviation_bps": None, "mode": "live"}))
    obj.crypto_context = SimpleNamespace(
        latest=MagicMock(return_value=None))
    obj.options_context = SimpleNamespace(
        latest=MagicMock(return_value=None))
    obj.ledger = MagicMock()
    obj.dedup = MagicMock()
    obj.drift = MagicMock()
    obj.portfolio_risk = MagicMock()
    obj.risk = MagicMock()
    obj.dash = None
    obj._running = True
    obj._scan_errors = 0
    obj._account = {}
    obj._history_gate = {"blocked": False, "reason": ""}
    obj._history_quality = {}
    obj._public_status_counter = 0
    obj._intelligence_status_counter = 0
    obj._health_counter = 0
    obj._fib_research_counter = 0
    obj._fib_research_report = {}
    return env, obj


def ok_collect(frames):
    reports = {tf: {"status": "OK", "gap_locations": [],
                    "usable_rows": len(df)}
               for tf, df in frames.items()}
    return MagicMock(return_value=(frames, reports))


class RecordLatestCandleTests(unittest.TestCase):
    def test_records_last_closed_candle_with_close_time(self):
        env, obj = native()
        df = frame(10)
        obj._record_latest_candle("M5", df)
        args = obj.ledger.record_candle.call_args.args
        self.assertEqual(args[0], "BTCUSD")
        self.assertEqual(args[1], "M5")
        self.assertEqual(args[2], df.index[-1])
        self.assertEqual(args[3], df.index[-1] + timedelta(minutes=5))
        obj.health.candle.assert_called_once_with("M5", df.index[-1])

    def test_guards_skip_unknown_tf_none_and_empty(self):
        env, obj = native()
        obj._record_latest_candle("X9", frame(3))
        obj._record_latest_candle("M5", None)
        obj._record_latest_candle("M5", frame(0).iloc[0:0])
        obj.ledger.record_candle.assert_not_called()


class FetchHtfTests(unittest.TestCase):
    def test_fetch_records_and_returns_configured_frames(self):
        df = frame(20)
        env, obj = native({"collect_live_histories": ok_collect({"H1": df})})
        result = obj._fetch_htf_data()
        self.assertIs(result["H1"], df)
        obj.ledger.record_candle.assert_called_once()


class RefreshHistoryNoticeTests(unittest.TestCase):
    def test_changed_notice_is_audited(self):
        df = frame(20)
        env, obj = native({"collect_live_histories": ok_collect({"M1": df})})
        obj._history_quality = {"M1": {"status": "STALE", "usable_rows": 1}}
        obj._refresh_live_history()
        self.assertIn("live_history_quality",
                      [c.args[0] for c in obj.audit.write.call_args_list])


class HandleScanFailureTests(unittest.TestCase):
    def test_snapshot_persist_failure_is_reported_not_raised(self):
        env, obj = native({"save_export_snapshot": MagicMock(
            side_effect=OSError("disk full"))})
        with redirect_stdout(io.StringIO()):
            self.assertFalse(obj._handle_scan_failure("feed down"))
        self.assertEqual(obj._scan_errors, 1)
        self.assertGreaterEqual(obj.health.error.call_count, 2)

    def test_dash_update_failure_is_caught(self):
        env, obj = native()
        obj.dash = SimpleNamespace(update=MagicMock(
            side_effect=RuntimeError("gui gone")))
        with redirect_stdout(io.StringIO()):
            self.assertFalse(obj._handle_scan_failure("feed down"))

    def test_tenth_failure_reconnects(self):
        env, obj = native({"time": SimpleNamespace(
            perf_counter=time_module.perf_counter, sleep=MagicMock())})
        obj._scan_errors = 9
        with redirect_stdout(io.StringIO()):
            self.assertTrue(obj._handle_scan_failure("feed down"))
        obj.feed.disconnect.assert_called_once()
        obj.feed.connect.assert_called_once()
        self.assertEqual(obj._scan_errors, 0)


class StartRuntimeTests(unittest.TestCase):
    def _quiet(self, obj):
        obj._connect_with_retry = MagicMock(return_value=True)
        obj._refresh_account = MagicMock()
        obj._loop = MagicMock()

    def test_stop_during_banner_returns_before_public_data(self):
        env, obj = native()
        obj.public_data = MagicMock()
        self._quiet(obj)

        def flipping_print(*args, **kwargs):
            obj._running = False
        with patch("builtins.print", flipping_print):
            obj._start_runtime()
        obj.public_data.start.assert_not_called()

    def test_stop_after_public_data_start_returns_before_connect(self):
        env, obj = native()
        obj.public_data = SimpleNamespace(start=MagicMock(
            side_effect=lambda: setattr(obj, "_running", False)))
        self._quiet(obj)
        with redirect_stdout(io.StringIO()):
            obj._start_runtime()
        obj._connect_with_retry.assert_not_called()

    def test_unavailable_connection_keeps_retrying_in_loop(self):
        env, obj = native()
        obj.public_data = SimpleNamespace(start=MagicMock())
        self._quiet(obj)
        obj._connect_with_retry = MagicMock(return_value=False)
        out = io.StringIO()
        with redirect_stdout(out):
            obj._start_runtime()
        self.assertIn("will keep retrying", out.getvalue())
        obj._loop.assert_called_once()

    def test_dashboard_branch_starts_gui(self):
        env, obj = native()
        obj.public_data = SimpleNamespace(start=MagicMock())
        obj.dash = MagicMock()
        self._quiet(obj)
        with redirect_stdout(io.StringIO()):
            obj._start_runtime()
        obj.dash.start.assert_called_once()
        obj._refresh_account.assert_called_once()


class ConnectRetryTests(unittest.TestCase):
    def test_stop_during_metadata_wait_returns_false(self):
        sleeps = []

        def flipping_sleep(seconds):
            sleeps.append(seconds)
            obj._running = False
        env, obj = native({"time": SimpleNamespace(
            perf_counter=time_module.perf_counter, sleep=flipping_sleep)})
        obj.feed = SimpleNamespace(connect=MagicMock(side_effect=RuntimeError(
            "terminal metadata is unavailable")))
        with redirect_stdout(io.StringIO()):
            self.assertFalse(obj._connect_with_retry())
        self.assertEqual(sleeps, [0.25])

    def test_transient_metadata_error_retries_then_connects(self):
        env, obj = native({"time": SimpleNamespace(
            perf_counter=time_module.perf_counter, sleep=MagicMock())})
        obj.feed = SimpleNamespace(connect=MagicMock(side_effect=[
            RuntimeError("terminal metadata is unavailable"), True]))
        with redirect_stdout(io.StringIO()):
            self.assertTrue(obj._connect_with_retry())


class RefreshAccountTests(unittest.TestCase):
    def test_invalid_snapshot_returns_empty_account(self):
        env, obj = native()
        obj.feed = SimpleNamespace(
            get_account=MagicMock(return_value={"equity": "n/a"}))
        self.assertEqual(obj._refresh_account(), {})
        self.assertEqual(obj._account, {})


class FinalEntryCheckTests(unittest.TestCase):
    def test_missing_quote_time_is_rejected(self):
        env, obj = native()
        result = obj._final_entry_check(SimpleNamespace(), {})
        self.assertFalse(result["accepted"])
        self.assertIn("timestamp is invalid", result["reason"])


class LoopEntryTests(unittest.TestCase):
    def test_missing_tick_counts_failure_and_blocks(self):
        env, obj = native()
        obj.feed.get_tick = MagicMock(return_value=None)
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(StopLoop):
                obj._loop()
        self.assertEqual(obj._scan_errors, 1)
        self.assertIn("Broker tick unavailable", obj.health.data_issue)

    def test_stale_tick_counts_failure(self):
        env, obj = native()
        stale = fresh_tick()
        stale["time"] = datetime.now(timezone.utc) - timedelta(hours=2)
        obj.feed.get_tick = MagicMock(return_value=stale)
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(StopLoop):
                obj._loop()
        self.assertEqual(obj._scan_errors, 1)

    def test_empty_history_waits_with_blocked_snapshot(self):
        env, obj = native()
        obj.checker = SimpleNamespace(check_tick=MagicMock(
            return_value=[("7", "MONITOR"), ("9", "CLOSE")]))
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(StopLoop):
                obj._loop()
        obj.health.tick.assert_called_once()
        snapshot = env["save_export_snapshot"].call_args.args[0]
        self.assertFalse(snapshot["ready"])


class FullCycleTests(unittest.TestCase):
    def test_one_successful_cycle_publishes_and_sleeps(self):
        df = frame(60)
        env, obj = native({"collect_live_histories": ok_collect(
            {"M1": df, "H1": df})})
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(StopLoop):
                obj._loop()
        obj.health.cycle.assert_called_once()
        published = [c for c in env["save_export_snapshot"].call_args_list
                     if c.args and isinstance(c.args[0], dict)
                     and "history_signal_gate" in c.args[0]]
        self.assertTrue(published)
        self.assertEqual(obj._scan_errors, 0)


def extract_parse_args():
    """scanner.py cannot be imported here (it pulls MetaTrader5 via
    mt5_feed), so parse_args is exec'd from its AST with argparse."""
    node = next(
        n for n in ast.parse((ENGINE / "scanner.py").read_text()).body
        if isinstance(n, ast.FunctionDef) and n.name == "parse_args")
    env = {"argparse": argparse}
    exec(compile(ast.Module(body=[node], type_ignores=[]),
                 "scanner.py", "exec"), env)
    return env["parse_args"]


class ParseArgsTests(unittest.TestCase):
    def test_defaults(self):
        with patch.object(sys, "argv", ["scanner.py"]):
            args = extract_parse_args()()
        self.assertEqual(args.symbol, "BTCUSD")
        self.assertEqual(args.interval, 10)
        self.assertFalse(args.no_dashboard)
        self.assertEqual(args.tfs.split(",")[0], "M1")

    def test_overrides(self):
        with patch.object(sys, "argv", [
                "scanner.py", "--symbol", "BTCUSD", "--interval", "30",
                "--no-dashboard", "--no-public-data", "--bars", "250"]):
            args = extract_parse_args()()
        self.assertEqual(args.interval, 30)
        self.assertTrue(args.no_dashboard)
        self.assertTrue(args.no_public_data)
        self.assertEqual(args.bars, 250)


class MainBlockTests(unittest.TestCase):
    def test_main_block_builds_config_and_starts(self):
        tree = ast.parse((ENGINE / "scanner.py").read_text())
        main_if = next(
            n for n in tree.body if isinstance(n, ast.If)
            and isinstance(n.test, ast.Compare)
            and isinstance(n.test.left, ast.Name)
            and n.test.left.id == "__name__")
        created = {}

        class StubScanner:
            def __init__(self, config=None):
                created["config"] = config

            def start(self):
                created["started"] = True
        env = {"__name__": "__main__",
               "parse_args": extract_parse_args(),
               "BTCUSDScanner": StubScanner}
        with patch.object(sys, "argv", [
                "scanner.py", "--interval", "15", "--no-sound"]):
            exec(compile(ast.Module(body=main_if.body, type_ignores=[]),
                         "scanner.py", "exec"), env)
        self.assertTrue(created["started"])
        self.assertEqual(created["config"]["scan_interval"], 15)
        self.assertEqual(created["config"]["timeframes"][0], "M1")
        self.assertFalse(created["config"]["alert_sound"])
        self.assertTrue(created["config"]["dashboard"])


if __name__ == "__main__":
    unittest.main()
