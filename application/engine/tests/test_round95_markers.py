"""Round 95 Bundle D: equity-curve journal-event markers."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from paper_book import PaperBook

UTC = timezone.utc
ENGINE = Path(__file__).resolve().parent.parent


class MarkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")
        self.book.SNAPSHOT_MIN_INTERVAL = 0

    def tearDown(self):
        self.tmp.cleanup()

    def add_trade(self, tid, opened, status="OPEN", closed=None):
        exit_price = 102.0 if status == "WIN" else (
            98.5 if status == "LOSS" else None)
        pnl = 2.0 if status == "WIN" else (
            -1.5 if status == "LOSS" else None)
        stamp = closed or opened
        with self.book.db() as db:
            db.execute(
                "INSERT INTO paper_trades(id,symbol,event_id,side,"
                "timeframe,pattern,opened_utc,entry,sl,tp,status,"
                "last_quote_utc,current_price,closed_utc,exit_price,"
                "pnl_r,reason,context_key) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, "BTCUSD", f"evt-{tid}", "BUY", "M15", "Breakout",
                 opened, 100.0, 99.0, 102.0, status, stamp,
                 exit_price if status == "LOSS" else (
                     102.5 if status == "WIN" else 100.5),
                 closed, exit_price, pnl, "sampled", "ctx"))

    def snapshot(self, stamp):
        with self.book.db() as db:
            db.execute("BEGIN IMMEDIATE")
            return self.book._snapshot_equity(db, stamp, "ctx")

    def test_open_close_markers_range_scoped(self):
        now = datetime(2026, 12, 11, 12, tzinfo=UTC)
        self.add_trade(1, "2026-12-08T10:00:00+00:00", "WIN",
                       "2026-12-08T11:00:00+00:00")   # outside 24h
        self.add_trade(2, "2026-12-11T10:00:00+00:00", "LOSS",
                       "2026-12-11T11:00:00+00:00")
        self.add_trade(3, "2026-12-11T11:30:00+00:00", "OPEN")
        self.snapshot("2026-12-11T11:45:00+00:00")
        session = self.book.equity_series("session", now=now)
        self.assertEqual(session["markers_total"], 3)
        self.assertFalse(session["markers_clustered"])
        kinds = [(m["trade_id"], m["kind"], m["status"])
                 for m in session["journal_markers"]]
        self.assertEqual(kinds, [(2, "open", "LOSS"),
                                 (2, "close", "LOSS"),
                                 (3, "open", "OPEN")])
        week = self.book.equity_series("week", now=now)
        self.assertEqual(week["markers_total"], 5)
        self.assertEqual(session["markers_future"], 0)
        self.assertEqual(week["markers_future"], 0)
        # Markers never alter the series maths.
        self.assertEqual(session["total_points"], 1)
        self.assertAlmostEqual(session["points"][0]["realized_r"], 0.5)

    def test_sparse_and_empty_honest(self):
        now = datetime(2026, 12, 11, 12, tzinfo=UTC)
        series = self.book.equity_series("all", now=now)
        self.assertEqual(series["journal_markers"], [])
        self.assertEqual(series["markers_total"], 0)
        self.assertEqual(series["markers_future"], 0)
        self.assertFalse(series["markers_clustered"])

    def test_future_close_counted_not_rejected(self):
        # Round 97 / audit live probe: opened 1h ago, closed
        # == last quote == 2h in the future (self-consistent, so
        # validate_record accepts it). The close stays in its
        # bucket and in markers_total; markers_future says so.
        now = datetime(2026, 12, 11, 12, tzinfo=UTC)
        self.add_trade(1, "2026-12-11T11:00:00+00:00", "WIN",
                       "2026-12-11T14:00:00+00:00")
        self.snapshot("2026-12-11T11:30:00+00:00")
        series = self.book.equity_series("all", now=now)
        self.assertEqual(series["markers_total"], 2)
        self.assertEqual(series["markers_future"], 1)
        self.assertFalse(series["markers_clustered"])
        self.assertEqual(
            [(m["kind"], m["time_utc"]) for m in series["journal_markers"]],
            [("open", "2026-12-11T11:00:00+00:00"),
             ("close", "2026-12-11T14:00:00+00:00")])

    def test_future_event_inside_cluster_bucket(self):
        # Round 97: a future close landing in a cluster bucket
        # still counts once, and the clustered sums stay exact.
        self.book.JOURNAL_MARKER_CAP = 10
        base = datetime(2026, 12, 11, 0, tzinfo=UTC)
        for i in range(30):
            opened = (base + timedelta(minutes=i * 10)).isoformat()
            closed = (base + timedelta(minutes=i * 10 + 5)).isoformat()
            self.add_trade(i + 1, opened,
                           "WIN" if i % 2 else "LOSS", closed)
        self.add_trade(31, (base + timedelta(hours=4, minutes=30)).isoformat(),
                       "WIN", (base + timedelta(hours=6)).isoformat())
        self.snapshot((base + timedelta(hours=4, minutes=45)).isoformat())
        series = self.book.equity_series(
            "all", now=base + timedelta(hours=5))
        self.assertEqual(series["markers_total"], 62)
        self.assertEqual(series["markers_future"], 1)
        self.assertTrue(series["markers_clustered"])
        markers = series["journal_markers"]
        self.assertLessEqual(len(markers), 10)
        self.assertTrue(all(m["kind"] == "cluster" for m in markers))
        self.assertEqual(sum(m["count"] for m in markers), 62)
        self.assertEqual(sum(m["opens"] for m in markers), 31)
        self.assertEqual(sum(m["closes"] for m in markers), 31)
        self.assertEqual(sum(m["wins"] for m in markers), 16)
        self.assertEqual(sum(m["losses"] for m in markers), 15)

    def test_dense_events_cluster_with_counts(self):
        self.book.JOURNAL_MARKER_CAP = 10
        base = datetime(2026, 12, 11, 0, tzinfo=UTC)
        for i in range(30):
            opened = (base + timedelta(minutes=i * 10)).isoformat()
            closed = (base + timedelta(minutes=i * 10 + 5)).isoformat()
            self.add_trade(i + 1, opened,
                           "WIN" if i % 2 else "LOSS", closed)
        self.snapshot((base + timedelta(hours=6)).isoformat())
        series = self.book.equity_series(
            "all", now=base + timedelta(hours=7))
        self.assertEqual(series["markers_total"], 60)
        self.assertTrue(series["markers_clustered"])
        markers = series["journal_markers"]
        self.assertLessEqual(len(markers), 10)
        self.assertTrue(all(m["kind"] == "cluster" for m in markers))
        self.assertEqual(sum(m["count"] for m in markers), 60)
        self.assertEqual(sum(m["opens"] for m in markers), 30)
        self.assertEqual(sum(m["closes"] for m in markers), 30)
        self.assertEqual(sum(m["wins"] for m in markers), 15)
        self.assertEqual(sum(m["losses"] for m in markers), 15)
        # No journal text/account fields ride along.
        for marker in markers:
            self.assertNotIn("journal_note", marker)
            self.assertNotIn("context_key", marker)

    def test_corrupt_trade_fails_closed(self):
        self.add_trade(1, "2026-12-11T10:00:00+00:00", "WIN",
                       "2026-12-11T11:00:00+00:00")
        with self.book.db() as db:
            db.execute("UPDATE paper_trades SET pnl_r=-2.0 WHERE id=1")
        with self.assertRaises(ValueError):
            self.book.equity_series(
                "all", now=datetime(2026, 12, 11, 12, tzinfo=UTC))

    def test_route_carries_markers_and_csv_unchanged(self):
        import server
        self.add_trade(1, "2026-12-11T10:00:00+00:00", "OPEN")
        self.snapshot("2026-12-11T11:00:00+00:00")
        client = server.app.test_client()
        with patch.object(server, "_get_paper_book",
                          return_value=self.book):
            ok = client.get("/api/paper/equity?range=all")
            csv_resp = client.get("/api/paper/equity?range=all&format=csv")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json["markers_total"], 1)
        self.assertEqual(ok.json["markers_future"], 0)
        self.assertEqual(ok.json["journal_markers"][0]["kind"], "open")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("observed_utc,realized_r",
                      csv_resp.get_data(as_text=True))

    def test_dashboard_marker_rendering_token_driven(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        for needle in ("paperEqMarkerPlugin(d)", "journal_markers",
                       "markers_clustered", "paperEqMarkerNote(d)",
                       "markers_future", "future-dated",
                       "sampled_points", "total_points",
                       "chart sampled:",
                       "d.sampled_points < d.total_points",
                       "PALETTE.purple", "PALETTE.blue",
                       "journal-event markers"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
