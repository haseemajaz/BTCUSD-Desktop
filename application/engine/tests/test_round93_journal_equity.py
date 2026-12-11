"""Round 93 Bundles B+C: journal honesty/by-tag, equity fidelity/export."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from journal_insights import format_journal_csv, summarize
from paper_book import PaperBook

UTC = timezone.utc


def trade(tid=1, status="WIN", pnl=2.0, tags="", note=""):
    return {"id": tid, "symbol": "BTCUSD", "side": "BUY",
            "timeframe": "M15", "pattern": "Breakout", "status": status,
            "pnl_r": pnl, "opened_utc": "2026-12-10T10:00:00+00:00",
            "closed_utc": "2026-12-10T11:00:00+00:00", "entry": 100.0,
            "sl": 99.0, "tp": 102.0, "exit_price": 102.0,
            "reason": "sampled", "journal_tags": tags,
            "journal_note": note}


class JournalHonestyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")
        with self.book.db() as db:
            db.execute(
                "INSERT INTO paper_trades(id,symbol,event_id,side,timeframe,"
                "pattern,opened_utc,entry,sl,tp,status,last_quote_utc,"
                "current_price,closed_utc,exit_price,pnl_r,reason,"
                "context_key,journal_note,journal_tags) "
                "VALUES (1,'BTCUSD','e1','BUY','M15','Breakout',"
                "'2026-12-10T10:00:00+00:00',100,99,102,'WIN',"
                "'2026-12-10T11:00:00+00:00',102.5,"
                "'2026-12-10T11:00:00+00:00',102,2.0,'sampled','ctx',"
                "'first note','london,a-grade')")

    def tearDown(self):
        self.tmp.cleanup()

    def test_csv_truncation_is_explicit(self):
        trades = [trade(i) for i in range(1, 502)]
        csv_text = format_journal_csv(trades)
        lines = csv_text.strip().splitlines()
        self.assertEqual(len(lines), 502)  # header + 500 + marker
        self.assertIn("TRUNCATED: exported 500 of 501", lines[-1])
        small = format_journal_csv(trades[:3])
        self.assertNotIn("TRUNCATED", small)

    def test_partial_update_preserves_other_field(self):
        updated = self.book.update_journal(1, note="second note")
        self.assertEqual(updated["journal_note"], "second note")
        self.assertEqual(updated["journal_tags"], "london,a-grade")
        updated = self.book.update_journal(1, tags=["ny"])
        self.assertEqual(updated["journal_note"], "second note")
        self.assertEqual(updated["journal_tags"], "ny")
        # Explicit empty clears; None still means unchanged.
        updated = self.book.update_journal(1, note="")
        self.assertEqual(updated["journal_note"], "")
        self.assertEqual(updated["journal_tags"], "ny")
        updated = self.book.update_journal(1, tags=[])
        self.assertEqual(updated["journal_tags"], "")

    def test_corrupt_journal_field_self_heals_via_editor(self):
        with self.book.db() as db:
            db.execute("UPDATE paper_trades SET journal_tags='bad!tag',"
                       "journal_note=? WHERE id=1", ("x" * 2000,))
        # History still fails closed on read (no automatic repair)…
        with self.assertRaises(ValueError):
            self.book.history()
        # …but the editor can repair the fields it owns.
        healed = self.book.update_journal(1, note="repaired", tags="ok")
        self.assertEqual(healed["journal_note"], "repaired")
        self.assertEqual(healed["journal_tags"], "ok")
        self.assertEqual(self.book.history()["matched_total"], 1)

    def test_partial_update_heals_unchanged_corrupt_field(self):
        with self.book.db() as db:
            db.execute("UPDATE paper_trades SET journal_tags='bad!tag' "
                       "WHERE id=1")
        healed = self.book.update_journal(1, note="only note edited")
        self.assertEqual(healed["journal_tags"], "")
        self.assertEqual(healed["journal_note"], "only note edited")

    def test_other_corruption_still_fails_closed(self):
        with self.book.db() as db:
            db.execute("UPDATE paper_trades SET pnl_r=-5 WHERE id=1")
        with self.assertRaises(ValueError):
            self.book.update_journal(1, note="n", tags="ok")

    def test_by_tag_multi_tag_counted_per_tag(self):
        trades = [trade(1, "WIN", 2.0, tags="london,a-grade"),
                  trade(2, "LOSS", -1.0, tags="london"),
                  trade(3, "WIN", 1.5, tags="")]
        summary = summarize(trades)
        by_tag = {row["name"]: row for row in summary["by_tag"]}
        self.assertEqual(by_tag["london"]["count"], 2)
        self.assertEqual(by_tag["london"]["win_rate"], 50.0)
        self.assertAlmostEqual(by_tag["london"]["total_r"], 1.0)
        self.assertEqual(by_tag["a-grade"]["count"], 1)
        self.assertEqual(summary["count"], 3)

    def test_histogram_first_bucket_label_matches_semantics(self):
        trades = [trade(1, "LOSS", -2.0), trade(2, "LOSS", -2.5)]
        buckets = {b["label"]: b["count"]
                   for b in summarize(trades)["r_distribution"]}
        self.assertEqual(buckets["<-2R"], 1)      # only -2.5
        self.assertEqual(buckets["-2..-1R"], 1)   # exactly -2.0

    def test_http_partial_journal_update(self):
        import server
        client = server.app.test_client()
        with patch.object(server, "_get_paper_book", return_value=self.book):
            note_only = client.post("/api/paper/journal",
                                    json={"id": 1, "note": "via http"})
            null_tags = client.post(
                "/api/paper/journal",
                json={"id": 1, "note": "again", "tags": None})
            clear = client.post("/api/paper/journal",
                                json={"id": 1, "tags": ""})
        self.assertEqual(note_only.json["trade"]["journal_tags"],
                         "london,a-grade")
        self.assertEqual(null_tags.json["trade"]["journal_tags"],
                         "london,a-grade")
        self.assertEqual(clear.json["trade"]["journal_tags"], "")
        self.assertEqual(clear.json["trade"]["journal_note"], "again")


class EquityFidelityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def seed(self, values):
        start = datetime(2026, 12, 1, tzinfo=UTC)
        with self.book.db() as db:
            for i, value in enumerate(values):
                stamp = (start + timedelta(minutes=i)).isoformat()
                db.execute(
                    "INSERT INTO paper_equity_snapshots(observed_utc,"
                    "realized_r,open_r,equity_r,open_trades,context_key) "
                    "VALUES (?,?,0,?,0,'ctx')", (stamp, value, value))

    def test_sampling_preserves_peak_trough_and_drawdown(self):
        # Peak +10 at index 500, trough -5 (drawdown -15) at 501:
        # plain stride sampling used to drop both.
        values = [0.0] * 2000
        values[500] = 10.0
        values[501] = -5.0
        values[-1] = 1.0
        self.seed(values)
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 3, tzinfo=UTC))
        equities = [p["equity_r"] for p in series["points"]]
        self.assertEqual(series["total_points"], 2000)
        self.assertLessEqual(len(equities), 1005)
        self.assertIn(10.0, equities)
        self.assertIn(-5.0, equities)
        self.assertAlmostEqual(series["max_drawdown_r"], -15.0)
        deepest = min(p["drawdown_r"] for p in series["points"])
        self.assertAlmostEqual(deepest, -15.0)
        self.assertEqual(series["drawdown_scope"],
                         "within the selected range")

    def test_equity_csv_full_series_with_count(self):
        self.seed([float(i) for i in range(1500)])
        csv_text = self.book.equity_csv(
            "all", now=datetime(2026, 12, 3, tzinfo=UTC))
        lines = csv_text.strip().splitlines()
        self.assertIn("1500 snapshots", lines[0])
        self.assertIn("within the selected range", lines[0])
        self.assertEqual(len(lines), 1502)  # comment + header + rows
        self.assertTrue(lines[1].startswith("observed_utc,realized_r"))

    def test_equity_csv_route_and_error_arms(self):
        import server
        client = server.app.test_client()
        self.seed([0.0, 1.0])
        with patch.object(server, "_get_paper_book", return_value=self.book):
            ok = client.get("/api/paper/equity?range=all&format=csv")
            bad_fmt = client.get("/api/paper/equity?format=xml")
            dup = client.get("/api/paper/equity?format=csv&format=json")
        self.assertEqual(ok.status_code, 200)
        self.assertIn("text/csv", ok.content_type)
        self.assertIn("2 snapshots", ok.get_data(as_text=True))
        self.assertEqual(bad_fmt.status_code, 400)
        self.assertEqual(dup.status_code, 400)
        book = MagicMock()
        book.equity_csv.side_effect = RuntimeError("io")
        with patch.object(server, "_get_paper_book", return_value=book):
            self.assertEqual(client.get(
                "/api/paper/equity?format=csv").status_code, 503)

    def test_dashboard_caption_and_export_markers(self):
        text = (Path(__file__).parent.parent / "dashboard.html").read_text(
            encoding="utf-8")
        self.assertIn("drawdown within the selected range", text)
        self.assertIn('id="peq-export"', text)
        self.assertIn("paperEqExport", text)

    def test_workspace_by_tag_markers(self):
        text = (Path(__file__).parent.parent / "workspace.html").read_text(
            encoding="utf-8")
        self.assertIn("by_tag", text)
        self.assertIn("multi-tag trades count under each tag", text)


if __name__ == "__main__":
    unittest.main()
