"""Round 93 Bundle D: backtest run history + two-run comparison."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backtest_history import (HISTORY_CAP, load_history, record_run,
                              summarize_run)


def results(total_r=12.5, fingerprint="abc123", trades=40):
    return {
        "generated": "2026-12-11T10:00:00+00:00",
        "total_trades": trades, "wins": 22, "losses": 18,
        "win_rate": 55.0, "total_r": total_r, "avg_win_r": 1.8,
        "avg_loss_r": -1.0, "profit_factor": 1.6,
        "expectancy_r": 0.31, "max_drawdown_r": 4.2,
        "average_holding_bars": 9.5, "adequate_sample": True,
        "trade_records": [{"secret": "row"}],
        "engine": {
            "name": "chronological_event_backtester",
            "data_fingerprint": fingerprint,
            "next_bar_entry": True, "same_bar_policy": "stop_first",
            "bar_price_basis": "bid (MT5 chart bars)",
            "spread_price_units": 12.0, "slippage_price_units": 0.0,
            "commission_per_lot_per_side": 0.0,
            "history_coverage": {
                "requested_timeframes": ["M5", "M15", "H1"],
                "requested_bars_per_timeframe": 400,
                "warmup_bars": 150,
            },
        },
    }


class SummarizeRunTests(unittest.TestCase):
    def test_allowlisted_fields_only(self):
        summary = summarize_run(results(),
                                recorded_utc="2026-12-11T11:00:00+00:00")
        blob = json.dumps(summary)
        self.assertNotIn("secret", blob)
        self.assertNotIn("trade_records", blob)
        self.assertEqual(summary["engine"],
                         "chronological_event_backtester")
        self.assertEqual(summary["metrics"]["total_r"], 12.5)
        self.assertEqual(summary["params"]["requested_timeframes"],
                         ["M5", "M15", "H1"])
        self.assertEqual(summary["params"]["warmup_bars"], 150)
        self.assertEqual(len(summary["run_id"]), 16)

    def test_non_dict_and_junk_values(self):
        with self.assertRaises(ValueError):
            summarize_run([1, 2])
        junk = results()
        junk["total_r"] = "lots"
        junk["win_rate"] = float("inf")
        summary = summarize_run(junk)
        self.assertIsNone(summary["metrics"]["total_r"])
        self.assertIsNone(summary["metrics"]["win_rate"])


class HistoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "backtest_run_history.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_load_newest_first_bounded(self):
        for i in range(HISTORY_CAP + 5):
            record_run(self.path, results(total_r=float(i)),
                       recorded_utc=f"2026-12-11T10:{i:02d}:00+00:00"
                       if i < 60 else "2026-12-11T11:00:00+00:00")
        runs, note = load_history(self.path)
        self.assertEqual(len(runs), HISTORY_CAP)
        self.assertEqual(note, "")
        self.assertEqual(runs[0]["metrics"]["total_r"],
                         float(HISTORY_CAP + 4))

    def test_missing_and_corrupt_degrade_with_note(self):
        runs, note = load_history(self.path)
        self.assertEqual((runs, note), ([], ""))
        self.path.write_text("{not json", encoding="utf-8")
        runs, note = load_history(self.path)
        self.assertEqual(runs, [])
        self.assertIn("corrupt", note)
        self.path.write_text('{"not": "a list"}', encoding="utf-8")
        runs, note = load_history(self.path)
        self.assertEqual(runs, [])
        self.assertIn("corrupt", note)

    def test_invalid_stored_entries_skipped_with_note(self):
        record_run(self.path, results())
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        payload.append("junk")
        payload.append({"metrics": {"total_r": "x"}})
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        runs, note = load_history(self.path)
        self.assertEqual(len(runs), 2)  # junk dropped, partial kept
        self.assertIn("skipped", note)

    def test_record_after_corruption_recovers(self):
        self.path.write_text("{broken", encoding="utf-8")
        record_run(self.path, results())
        runs, note = load_history(self.path)
        self.assertEqual(len(runs), 1)
        self.assertEqual(note, "")


class HistoryRouteTests(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        self.client = server.app.test_client()
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_history_route_and_error_arms(self):
        record_run(self.base / "backtest_run_history.json", results())
        record_run(self.base / "backtest_run_history.json",
                   results(total_r=9.0, fingerprint="def456"))
        with patch.object(self.server, "BASE_DIR", self.base):
            ok = self.client.get("/api/backtest/history")
            limited = self.client.get("/api/backtest/history?limit=1")
            bad = self.client.get("/api/backtest/history?limit=51")
            dup = self.client.get("/api/backtest/history?limit=1&limit=2")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json["total_stored"], 2)
        self.assertEqual(ok.json["runs"][0]["data_fingerprint"], "def456")
        self.assertEqual(len(limited.json["runs"]), 1)
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(dup.status_code, 400)

    def test_corrupt_history_route_still_200_with_note(self):
        (self.base / "backtest_run_history.json").write_text(
            "{broken", encoding="utf-8")
        with patch.object(self.server, "BASE_DIR", self.base):
            response = self.client.get("/api/backtest/history")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["runs"], [])
        self.assertIn("corrupt", response.json["note"])

    def test_backtest_view_markers(self):
        text = (Path(__file__).parent.parent / "backtest.html").read_text(
            encoding="utf-8")
        for marker in ('id="report-history"', 'id="run-a"', 'id="run-b"',
                       "btCompareRuns", "loadRunHistory",
                       "/api/backtest/history"):
            self.assertIn(marker, text)


if __name__ == "__main__":
    unittest.main()
