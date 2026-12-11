"""Round 94 Bundle D: backtest history robustness + export/prune."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backtest_history import (HISTORY_CAP, HISTORY_MAX_BYTES, clear_history,
                              format_history_csv, format_history_json,
                              load_history, record_run, summarize_run)
from test_round93_backtest_history import results

ENGINE = Path(__file__).resolve().parent.parent
STAMP = "2026-12-11T11:00:00+00:00"


class RobustLoadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "backtest_run_history.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_oversized_file_degrades_with_accurate_note(self):
        self.path.write_text("[" + "0," * (HISTORY_MAX_BYTES // 2) + "0]",
                             encoding="utf-8")
        runs, note = load_history(self.path)
        self.assertEqual(runs, [])
        self.assertIn("oversized", note)
        self.assertIn(str(self.path.stat().st_size), note)

    def test_overflow_validates_only_newest_with_accurate_note(self):
        payload = [summarize_run(results(total_r=float(i)),
                                 recorded_utc=STAMP)
                   for i in range(HISTORY_CAP + 5)]
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        runs, note = load_history(self.path)
        self.assertEqual(len(runs), HISTORY_CAP)
        self.assertIn("5 older stored run(s)", note)
        self.assertEqual(runs[0]["metrics"]["total_r"],
                         float(HISTORY_CAP + 4))

    def test_boolean_metrics_rejected_except_adequate_sample(self):
        junk = results()
        junk["total_trades"] = True
        junk["win_rate"] = False
        summary = summarize_run(junk, recorded_utc=STAMP)
        self.assertIsNone(summary["metrics"]["total_trades"])
        self.assertIsNone(summary["metrics"]["win_rate"])
        self.assertIs(summary["metrics"]["adequate_sample"], True)
        # Stored boolean metric is cleaned on load too.
        stored = summarize_run(results(), recorded_utc=STAMP)
        stored["metrics"]["total_trades"] = True
        self.path.write_text(json.dumps([stored]), encoding="utf-8")
        runs, _note = load_history(self.path)
        self.assertIsNone(runs[0]["metrics"]["total_trades"])

    def test_identical_same_second_runs_get_unique_ids(self):
        first = record_run(self.path, results(), recorded_utc=STAMP)
        second = record_run(self.path, results(), recorded_utc=STAMP)
        third = record_run(self.path, results(), recorded_utc=STAMP)
        ids = [first["run_id"], second["run_id"], third["run_id"]]
        self.assertEqual(len(set(ids)), 3)
        self.assertTrue(second["run_id"].endswith("-2"))
        self.assertTrue(third["run_id"].endswith("-3"))
        runs, _note = load_history(self.path)
        self.assertEqual({r["run_id"] for r in runs}, set(ids))

    def test_clear_history_counts_and_empties(self):
        record_run(self.path, results(), recorded_utc=STAMP)
        record_run(self.path, results(total_r=1.0), recorded_utc=STAMP)
        self.assertEqual(clear_history(self.path), 2)
        runs, note = load_history(self.path)
        self.assertEqual((runs, note), ([], ""))

    def test_exports_counted_and_formula_safe(self):
        run = summarize_run(results(), recorded_utc=STAMP)
        run["engine"] = "=cmd"
        csv_text = format_history_csv([run])
        self.assertIn("1 runs", csv_text)
        self.assertIn("'=cmd", csv_text)
        payload = json.loads(format_history_json([run], "a note"))
        self.assertEqual(payload["exported_runs"], 1)
        self.assertEqual(payload["note"], "a note")


class HistoryRouteTests(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        self.client = server.app.test_client()
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        record_run(self.base / "backtest_run_history.json", results(),
                   recorded_utc=STAMP)

    def tearDown(self):
        self.tmp.cleanup()

    def test_export_routes_and_bad_export_400(self):
        with patch.object(self.server, "BASE_DIR", self.base):
            csv_resp = self.client.get("/api/backtest/history?export=csv")
            json_resp = self.client.get("/api/backtest/history?export=json")
            bad = self.client.get("/api/backtest/history?export=xml")
            dup = self.client.get(
                "/api/backtest/history?export=csv&export=json")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("1 runs", csv_resp.get_data(as_text=True))
        self.assertEqual(json_resp.status_code, 200)
        self.assertEqual(json.loads(json_resp.get_data(as_text=True))
                         ["exported_runs"], 1)
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(dup.status_code, 400)

    def test_clear_route_requires_confirmation(self):
        with patch.object(self.server, "BASE_DIR", self.base):
            no_confirm = self.client.post(
                "/api/backtest/history/clear", json={})
            wrong = self.client.post(
                "/api/backtest/history/clear", json={"confirm": "yes"})
            ok = self.client.post(
                "/api/backtest/history/clear", json={"confirm": True})
            after = self.client.get("/api/backtest/history")
        self.assertEqual(no_confirm.status_code, 400)
        self.assertEqual(wrong.status_code, 400)
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json["cleared"], 1)
        self.assertEqual(after.json["total_stored"], 0)

    def test_backtest_ui_export_clear_buttons(self):
        text = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        for marker in ('id="run-export-csv"', 'id="run-export-json"',
                       'id="run-clear-history"',
                       "/api/backtest/history/clear",
                       "window.confirm"):
            self.assertIn(marker, text)


if __name__ == "__main__":
    unittest.main()
