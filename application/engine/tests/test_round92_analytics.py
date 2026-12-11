"""Round 92 Bundle C: drawdown analytics + R distribution + labels."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from journal_insights import summarize
from paper_book import PaperBook
from test_round91_journal import trade

UTC = timezone.utc


class DrawdownTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def add_points(self, equities):
        with self.book.db() as db:
            for i, equity in enumerate(equities):
                db.execute(
                    "INSERT INTO paper_equity_snapshots(observed_utc,"
                    "realized_r,open_r,equity_r,open_trades,context_key) "
                    "VALUES (?,?,?,?,0,'ctx')",
                    (f"2026-12-10T{10 + i:02d}:00:00+00:00",
                     equity, 0.0, equity))

    def test_peak_drawdown_max_and_current(self):
        self.add_points([0.0, 2.0, 5.0, 3.0, 4.0, 1.0])
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 11, tzinfo=UTC))
        self.assertEqual([p["peak_r"] for p in series["points"]],
                         [0.0, 2.0, 5.0, 5.0, 5.0, 5.0])
        self.assertEqual([p["drawdown_r"] for p in series["points"]],
                         [0.0, 0.0, 0.0, -2.0, -1.0, -4.0])
        self.assertEqual(series["max_drawdown_r"], -4.0)
        self.assertEqual(series["current_drawdown_r"], -4.0)
        self.assertEqual(series["range_label"], "All snapshots")

    def test_monotonic_and_empty_series(self):
        series = self.book.equity_series("session")
        self.assertIsNone(series["max_drawdown_r"])
        self.assertIsNone(series["current_drawdown_r"])
        self.assertEqual(series["range_label"], "Last 24 hours")
        self.add_points([1.0, 2.0, 3.0])
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 11, tzinfo=UTC))
        self.assertEqual(series["max_drawdown_r"], 0.0)
        self.assertEqual(series["current_drawdown_r"], 0.0)


class DistributionTests(unittest.TestCase):
    def test_buckets_edges_and_decided_only(self):
        trades = [
            trade(1, status="WIN", pnl=2.0),      # >=2 bucket (edge)
            trade(2, status="WIN", pnl=0.5),
            trade(3, status="LOSS", pnl=-1.0),    # -1..0 bucket (edge)
            trade(4, status="LOSS", pnl=-2.5),
            trade(5, status="OPEN", pnl=None),
            trade(6, status="INCONCLUSIVE", pnl=None),
        ]
        dist = summarize(trades)["r_distribution"]
        self.assertEqual([b["count"] for b in dist], [1, 0, 1, 1, 0, 1])
        self.assertEqual(sum(b["count"] for b in dist), 4)

    def test_empty_distribution_is_zero_counts(self):
        dist = summarize([])["r_distribution"]
        self.assertEqual(len(dist), 6)
        self.assertTrue(all(b["count"] == 0 for b in dist))


class MarkupTests(unittest.TestCase):
    def test_dashboard_24h_label_and_drawdown_summary(self):
        text = (Path(__file__).parent.parent / "dashboard.html").read_text(
            encoding="utf-8")
        self.assertIn("Rolling last 24 hours", text)
        self.assertIn(">24h</button>", text)
        self.assertIn("max drawdown", text)
        self.assertIn("peak_r", text)

    def test_workspace_histogram(self):
        text = (Path(__file__).parent.parent / "workspace.html").read_text(
            encoding="utf-8")
        self.assertIn("r_distribution", text)
        self.assertIn("rbucket", text)


if __name__ == "__main__":
    unittest.main()
