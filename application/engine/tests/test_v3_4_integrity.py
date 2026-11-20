import ast
from datetime import datetime,timezone
import json
import os
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import database
import public_data
from candle_matrix import CandleMatrix, save_candle_matrix
from runtime_utils import PROJECT_DIR, resolve_project_path


class _Response:
    status = 200

    def __init__(self, payload, declared_length=None):
        self.payload = payload
        self.headers = {}
        if declared_length is not None:
            self.headers["Content-Length"] = str(declared_length)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit=-1):
        return self.payload if limit < 0 else self.payload[:limit]


class V34IntegrityTests(unittest.TestCase):
    def test_project_relative_paths_ignore_process_working_directory(self):
        original = os.getcwd()
        try:
            with tempfile.TemporaryDirectory() as folder:
                os.chdir(folder)
                self.assertEqual(
                    resolve_project_path("data/example.json"),
                    PROJECT_DIR / "data" / "example.json",
                )
        finally:
            os.chdir(original)

    def test_packet_save_uses_project_relative_path(self):
        relative = "test-output/v34-candle-matrix.json"
        destination = PROJECT_DIR / relative
        try:
            packet = CandleMatrix(
                generated_utc="now", required_timeframes=[], available_timeframes=[],
                coverage_pct=0, consensus_bias="WAIT", consensus_score=0,
                alignment_pct=0, conflict=False, frames={}, summary=[],
            )
            save_candle_matrix(packet, relative)
            self.assertTrue(destination.exists())
            json.loads(destination.read_text(encoding="utf-8"))
        finally:
            destination.unlink(missing_ok=True)
            if destination.parent.exists():
                destination.parent.rmdir()

    def test_public_json_rejects_declared_oversize_response(self):
        response = _Response(b"{}", public_data.MAX_RESPONSE_BYTES + 1)
        with patch("urllib.request.urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "size limit"):
                public_data._get_json("https://example.com")

    def test_public_json_rejects_streamed_oversize_response(self):
        response = _Response(b"x" * (public_data.MAX_RESPONSE_BYTES + 1))
        with patch("urllib.request.urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "size limit"):
                public_data._get_json("https://example.com")

    def test_timezone_aware_mt5_bars_resolve_pending_setup(self):
        fired_dt = pd.Timestamp.now(tz="UTC").floor("min") - pd.Timedelta(minutes=6)

        class Feed:
            def get_ohlcv(self, timeframe, bars=100):
                index = pd.date_range(
                    fired_dt,
                    periods=6, freq="1min",
                )
                return pd.DataFrame(
                    {"Open": [100] * 6, "High": [111] + [105] * 5,
                     "Low": [99] * 6, "Close": [110] + [103] * 5,
                     "Volume": [1] * 6},
                    index=index,
                )

        with tempfile.TemporaryDirectory() as folder, \
             patch.object(database, "DB_PATH", Path(folder) / "scanner.db"):
            database.init_db()
            fired = fired_dt.timestamp()
            with closing(database.get_conn()) as conn:
                conn.execute(
                    "INSERT INTO setups "
                    "(fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,"
                    "take_profit,confidence) VALUES (?,?,?,?,?,?,?,?,?)",
                    ("now", fired, "timezone-test", "BUY", "M1",
                     100, 90, 110, 70),
                )
                conn.commit()
            database.resolve_pending_via_ticks(Feed())
            with closing(database.get_conn()) as conn:
                row = conn.execute(
                    "SELECT outcome,resolution_method FROM setups"
                ).fetchone()
            self.assertEqual(row["outcome"], "win")
            self.assertEqual(row["resolution_method"], "mt5_bars")

    def test_resolution_rejects_pre_fire_execution_bar_extremes(self):
        fired_dt = pd.Timestamp.now(tz="UTC").floor("min") - pd.Timedelta(minutes=6) + pd.Timedelta(seconds=5)

        class Feed:
            def get_tick(self):
                return {"spread": 0.2}

            def get_ohlcv(self, timeframe, bars=100):
                index = pd.date_range(
                    fired_dt-pd.Timedelta(seconds=5),
                    periods=6, freq="1min",
                )
                return pd.DataFrame(
                    {"Open": [100]*6, "High": [111]+[105]*5,
                     "Low": [99]*6, "Close": [110]+[103]*5,
                     "Volume": [1]*6},
                    index=index,
                )

        with tempfile.TemporaryDirectory() as folder, \
             patch.object(database, "DB_PATH", Path(folder) / "scanner.db"):
            database.init_db()
            with closing(database.get_conn()) as conn:
                conn.execute(
                    "INSERT INTO setups "
                    "(fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,"
                    "take_profit,confidence) VALUES (?,?,?,?,?,?,?,?,?)",
                    ("now", fired_dt.timestamp(), "first-bar", "BUY", "M1",
                     100, 90, 110, 70),
                )
                conn.commit()
            database.resolve_pending_via_ticks(Feed())
            with closing(database.get_conn()) as conn:
                row = conn.execute(
                    "SELECT outcome,resolution_method FROM setups"
                ).fetchone()
            self.assertEqual(row["outcome"], "pending")
            self.assertEqual(row["resolution_method"], "")

    def test_tick_resolution_uses_exit_side_not_midpoint(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(database, "DB_PATH", Path(folder) / "scanner.db"):
            database.init_db()
            fired = time.time()-10
            with closing(database.get_conn()) as conn:
                conn.execute(
                    "INSERT INTO setups "
                    "(fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,"
                    "take_profit,confidence) VALUES (?,?,?,?,?,?,?,?,?)",
                    ("now", fired, "side-price", "SELL", "M1",
                     100, 101, 98, 70),
                )
                # Midpoint crossed the target, but the executable ask did not.
                conn.execute(
                    "INSERT INTO price_ticks (ts,price,bid,ask) VALUES (?,?,?,?)",
                    (fired+1, 97.9, 97.7, 98.1),
                )
                conn.commit()
            database.resolve_pending_via_ticks()
            with closing(database.get_conn()) as conn:
                row = conn.execute("SELECT outcome FROM setups").fetchone()
            self.assertEqual(row["outcome"], "pending")

    def test_sell_bar_resolution_applies_spread_proxy(self):
        fired_dt = pd.Timestamp.now(tz="UTC").floor("min") - pd.Timedelta(minutes=6)

        class Feed:
            def get_tick(self):
                return {"bid":100.,"ask":100.4,"spread":0.4,"time":datetime.now(timezone.utc)}

            def get_ohlcv(self, timeframe, bars=100):
                index = pd.date_range(
                    fired_dt,
                    periods=6, freq="1min",
                )
                return pd.DataFrame(
                    {"Open": [100]*6, "High": [100.4]*6,
                     "Low": [97.8]+[98.5]*5, "Close": [98.5]*6,
                     "Volume": [1]*6},
                    index=index,
                )

        with tempfile.TemporaryDirectory() as folder, \
             patch.object(database, "DB_PATH", Path(folder) / "scanner.db"):
            database.init_db()
            with closing(database.get_conn()) as conn:
                conn.execute(
                    "INSERT INTO setups "
                    "(fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,"
                    "take_profit,confidence) VALUES (?,?,?,?,?,?,?,?,?)",
                    ("now", fired_dt.timestamp(), "sell-spread", "SELL", "M1",
                     100, 101, 98, 70),
                )
                conn.commit()
            database.resolve_pending_via_ticks(Feed())
            with closing(database.get_conn()) as conn:
                row = conn.execute("SELECT outcome FROM setups").fetchone()
            self.assertEqual(row["outcome"], "pending")

    def test_incomplete_bar_history_falls_back_to_earlier_ticks(self):
        fired_dt = pd.Timestamp.now(tz="UTC")-pd.Timedelta(hours=3)

        class Feed:
            def get_tick(self):
                return {"spread": 0.2}

            def get_ohlcv(self, timeframe, bars=100):
                # History begins two hours after entry and shows a target,
                # but cannot establish what happened before it starts.
                index = pd.date_range(
                    fired_dt+pd.Timedelta(hours=2),
                    periods=6, freq="1min",
                )
                return pd.DataFrame(
                    {"Open": [100]*6, "High": [111]*6,
                     "Low": [99]*6, "Close": [110]*6,
                     "Volume": [1]*6},
                    index=index,
                )

        with tempfile.TemporaryDirectory() as folder, \
             patch.object(database, "DB_PATH", Path(folder) / "scanner.db"):
            database.init_db()
            with closing(database.get_conn()) as conn:
                conn.execute(
                    "INSERT INTO setups "
                    "(fired_at,fired_ts,name,direction,timeframe,entry,stop_loss,"
                    "take_profit,confidence) VALUES (?,?,?,?,?,?,?,?,?)",
                    ("now", fired_dt.timestamp(), "coverage", "BUY", "M1",
                     100, 90, 110, 70),
                )
                conn.execute(
                    "INSERT INTO price_ticks (ts,price,bid,ask) VALUES (?,?,?,?)",
                    (fired_dt.timestamp()+60, 89.1, 89.0, 89.2),
                )
                conn.commit()
            database.resolve_pending_via_ticks(Feed())
            with closing(database.get_conn()) as conn:
                row = conn.execute(
                    "SELECT outcome,resolution_method FROM setups"
                ).fetchone()
            self.assertEqual(row["outcome"], "loss")
            self.assertEqual(row["resolution_method"], "live")

    def test_sqlite_uses_wal_and_busy_timeout(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(database, "DB_PATH", Path(folder) / "scanner.db"):
            database.init_db()
            with closing(database.get_conn()) as conn:
                self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
                self.assertGreaterEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 10000)

    def test_server_uses_daily_close_change_and_finally_disconnects(self):
        source = Path("server.py").read_text(encoding="utf-8")
        self.assertIn('d1 = chart_data.get("D1")', source)
        self.assertIn('"change_period": "previous closed D1 candle"', source)
        handler = next(node for node in ast.parse(source).body
                       if isinstance(node, ast.FunctionDef) and node.name == "api_bt_run")
        self.assertTrue(any(
            isinstance(node, ast.Try) and any(
                isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and call.func.attr == "disconnect" and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "feed"
                for final in node.finalbody for call in ast.walk(final))
            for node in ast.walk(handler)), "Backtest must attempt owned feed disconnection in finally")
        self.assertNotIn("prev_price  = 0.0", source)

    def test_dashboard_sanitizes_signal_strings_before_html_rendering(self):
        dashboard = Path("dashboard.html").read_text(encoding="utf-8")
        terminal = Path("market_terminal.html").read_text(encoding="utf-8")
        self.assertIn("function sanitizeSignal(s)", dashboard)
        self.assertIn("(data.signals||[]).map(sanitizeSignal)", dashboard)
        self.assertIn("vs D1 close", dashboard)
        self.assertIn("vs D1 close", terminal)


if __name__ == "__main__":
    unittest.main()