"""Round 91 Bundle C: paper-equity snapshots + series + dashboard."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from paper_book import PaperBook

UTC = timezone.utc


class EquitySnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def add_trade(self, tid, status, pnl=None, current=100.5):
        closed = "2026-12-10T11:00:00+00:00" if status != "OPEN" else None
        exit_price = 102.0 if status == "WIN" else 98.5 if status == "LOSS" else None
        with self.book.db() as db:
            db.execute(
                "INSERT INTO paper_trades(id,symbol,event_id,side,timeframe,"
                "pattern,opened_utc,entry,sl,tp,status,last_quote_utc,"
                "current_price,closed_utc,exit_price,pnl_r,reason,context_key) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, "BTCUSD", f"evt-{tid}", "BUY", "M15", "Breakout",
                 "2026-12-10T10:00:00+00:00", 100.0, 99.0, 102.0, status,
                 closed or "2026-12-10T10:00:00+00:00",
                 exit_price if status == "LOSS" else current,
                 closed, exit_price, pnl, "sampled", "ctx"))

    def snapshot(self, stamp, context="ctx"):
        with self.book.db() as db:
            db.execute("BEGIN IMMEDIATE")
            return self.book._snapshot_equity(db, stamp, context)

    def test_snapshot_math_realised_plus_open_mark(self):
        self.add_trade(1, "WIN", pnl=2.0, current=102.5)
        self.add_trade(2, "OPEN", current=100.5)  # +0.5R open mark
        self.assertTrue(self.snapshot("2026-12-10T12:00:00+00:00"))
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 10, 13, tzinfo=UTC))
        point = series["points"][0]
        self.assertAlmostEqual(point["realized_r"], 2.0)
        self.assertAlmostEqual(point["open_r"], 0.5)
        self.assertAlmostEqual(point["equity_r"], 2.5)
        self.assertEqual(point["open_trades"], 1)

    def test_cadence_cap_and_change_override(self):
        self.add_trade(1, "WIN", pnl=2.0, current=102.5)
        self.assertTrue(self.snapshot("2026-12-10T12:00:00+00:00"))
        # 30s later, nothing changed: capped.
        self.assertFalse(self.snapshot("2026-12-10T12:00:30+00:00"))
        # 61s later: recorded again.
        self.assertTrue(self.snapshot("2026-12-10T12:01:01+00:00"))
        # Realised change inside the minute overrides the cap.
        self.add_trade(2, "LOSS", pnl=-1.5)
        self.assertTrue(self.snapshot("2026-12-10T12:01:20+00:00"))

    def test_retention_cap_prunes_oldest(self):
        self.book.SNAPSHOT_RETENTION = 3
        self.book.SNAPSHOT_MIN_INTERVAL = 0
        base = datetime(2026, 12, 10, 12, tzinfo=UTC)
        for i in range(5):
            self.snapshot((base + timedelta(minutes=i)).isoformat())
        series = self.book.equity_series(
            "all", now=base + timedelta(hours=1))
        self.assertEqual(series["total_points"], 3)
        self.assertEqual(series["points"][0]["observed_utc"],
                         (base + timedelta(minutes=2)).isoformat())

    def test_range_filtering_and_change(self):
        self.book.SNAPSHOT_MIN_INTERVAL = 0
        now = datetime(2026, 12, 11, 12, tzinfo=UTC)
        self.add_trade(1, "WIN", pnl=2.0, current=102.5)
        self.snapshot((now - timedelta(days=3)).isoformat())
        self.add_trade(2, "LOSS", pnl=-1.5)
        self.snapshot((now - timedelta(hours=1)).isoformat())
        session = self.book.equity_series("session", now=now)
        week = self.book.equity_series("week", now=now)
        self.assertEqual(session["total_points"], 1)
        self.assertEqual(week["total_points"], 2)
        self.assertAlmostEqual(week["change_r"], -1.5)
        with self.assertRaises(ValueError):
            self.book.equity_series("month", now=now)

    def test_migration_creates_table_on_legacy_db(self):
        # A fresh PaperBook on an existing file (pre-Round-91 shape:
        # no equity table) gains the table without losing trades.
        self.add_trade(1, "WIN", pnl=2.0, current=102.5)
        with self.book.db() as db:
            db.execute("DROP TABLE paper_equity_snapshots")
        reopened = PaperBook(self.book.path)
        self.assertEqual(reopened.history()["total"], 1)
        self.assertEqual(reopened.equity_series("all")["total_points"], 0)

    def test_http_equity_route(self):
        import server
        client = server.app.test_client()
        with patch.object(server, "_get_paper_book", return_value=self.book):
            ok = client.get("/api/paper/equity?range=week")
            bad = client.get("/api/paper/equity?range=month")
            dup = client.get("/api/paper/equity?range=week&range=all")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json["range"], "week")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(dup.status_code, 400)


class DashboardEquityMarkupTests(unittest.TestCase):
    def test_panel_and_palette_driven_chart(self):
        text = (Path(__file__).parent.parent / "dashboard.html").read_text(
            encoding="utf-8")
        for marker in ('id="paper-eq-canvas"', 'id="paper-eq-summary"',
                       "paperEqLoad('session')", "/api/paper/equity?range=",
                       "PALETTE.chartUp", "PALETTE.chartDown"):
            self.assertIn(marker, text)


if __name__ == "__main__":
    unittest.main()
