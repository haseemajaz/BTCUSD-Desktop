"""Round 91 Bundle A: journal review filters, insights, text export."""
import tempfile
import unittest
from pathlib import Path

from journal_insights import (filter_trades, format_journal_text,
                              parse_filter_date, summarize)
from paper_book import PaperBook


def trade(tid, pattern="Breakout", timeframe="M15", status="WIN",
          pnl=2.0, opened="2026-12-01T10:00:00+00:00", side="BUY"):
    return {"id": tid, "symbol": "BTCUSD", "side": side,
            "timeframe": timeframe, "pattern": pattern,
            "opened_utc": opened, "entry": 100.0, "sl": 99.0, "tp": 102.0,
            "status": status, "pnl_r": pnl, "reason": "sampled"}


TRADES = [
    trade(4, pattern="Breakout", status="WIN", pnl=2.0),
    trade(3, pattern="Breakout", status="LOSS", pnl=-1.0,
          opened="2026-12-02T10:00:00+00:00"),
    trade(2, pattern="Pullback", timeframe="H1", status="WIN", pnl=3.0,
          opened="2026-12-03T10:00:00+00:00", side="SELL"),
    trade(1, pattern="Pullback", timeframe="H1", status="INCONCLUSIVE",
          pnl=None, opened="2026-11-30T10:00:00+00:00"),
]


class FilterTests(unittest.TestCase):
    def test_query_matches_setup_side_and_reason_case_insensitively(self):
        self.assertEqual([t["id"] for t in filter_trades(TRADES, query="breakout")], [4, 3])
        self.assertEqual([t["id"] for t in filter_trades(TRADES, query="sell")], [2])

    def test_setup_timeframe_and_date_filters_compose(self):
        rows = filter_trades(TRADES, setup="Pullback", timeframe="H1",
                             date_from="2026-12-01", date_to="2026-12-31")
        self.assertEqual([t["id"] for t in rows], [2])

    def test_date_bounds_are_inclusive(self):
        rows = filter_trades(TRADES, date_from="2026-12-02", date_to="2026-12-02")
        self.assertEqual([t["id"] for t in rows], [3])

    def test_parse_filter_date_strict(self):
        self.assertIsNone(parse_filter_date("", "from"))
        self.assertEqual(parse_filter_date("2026-12-01", "from"), "2026-12-01")
        for bad in ("2026-2-1", "2026-13-01", "01/12/2026", 20261201):
            with self.assertRaises(ValueError):
                parse_filter_date(bad, "from")


class SummarizeTests(unittest.TestCase):
    def test_aggregates_use_decided_only_for_rates(self):
        summary = summarize(TRADES)
        self.assertEqual(summary["count"], 4)
        self.assertEqual(summary["decided"], 3)
        self.assertAlmostEqual(summary["win_rate"], 200.0 / 3)
        self.assertAlmostEqual(summary["total_r"], 4.0)
        self.assertAlmostEqual(summary["avg_r"], 4.0 / 3)
        self.assertAlmostEqual(summary["avg_win_r"], 2.5)
        self.assertAlmostEqual(summary["avg_loss_r"], -1.0)
        self.assertEqual(summary["counts"]["INCONCLUSIVE"], 1)

    def test_by_setup_and_outcome_groups(self):
        summary = summarize(TRADES)
        breakout = next(r for r in summary["by_setup"] if r["name"] == "Breakout")
        self.assertEqual((breakout["count"], breakout["decided"]), (2, 2))
        self.assertAlmostEqual(breakout["win_rate"], 50.0)
        self.assertAlmostEqual(breakout["total_r"], 1.0)
        outcomes = {r["name"] for r in summary["by_outcome"]}
        self.assertEqual(outcomes, {"WIN", "LOSS", "INCONCLUSIVE"})

    def test_empty_set_has_no_rates(self):
        summary = summarize([])
        self.assertEqual(summary["count"], 0)
        self.assertIsNone(summary["win_rate"])
        self.assertIsNone(summary["avg_r"])
        self.assertEqual(summary["by_setup"], [])

    def test_text_export_allowlist_and_cap(self):
        summary = summarize(TRADES)
        text = format_journal_text(TRADES, summary, {"outcome": "ALL"}, cap=2)
        self.assertIn("Exported trades: 2 of 4", text)
        self.assertIn("truncated at 2", text)
        self.assertIn("By setup:", text)
        self.assertNotIn("context_key", text)


class BookHistoryJournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")
        rows = [
            # id, pattern, tf, status, opened, closed, exit, pnl, current
            (1, "Breakout", "M15", "WIN", "2026-12-01T10:00:00+00:00",
             "2026-12-01T11:00:00+00:00", 102.0, 2.0, 102.5),
            (2, "Pullback", "H1", "LOSS", "2026-12-02T10:00:00+00:00",
             "2026-12-02T11:00:00+00:00", 98.5, -1.5, 98.5),
            (3, "Breakout", "M15", "OPEN", "2026-12-03T10:00:00+00:00",
             None, None, None, 100.5),
        ]
        with self.book.db() as db:
            for tid, pattern, tf, status, opened, closed, exit_price, pnl, current in rows:
                db.execute(
                    "INSERT INTO paper_trades(id,symbol,event_id,side,timeframe,"
                    "pattern,opened_utc,entry,sl,tp,status,last_quote_utc,"
                    "current_price,closed_utc,exit_price,pnl_r,reason,context_key) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (tid, "BTCUSD", f"evt-{tid}", "BUY", tf, pattern, opened,
                     100.0, 99.0, 102.0, status, closed or opened, current,
                     closed, exit_price, pnl, "sampled", "ctx"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_history_insights_cover_filtered_set_not_page(self):
        data = self.book.history(limit=1, setup="Breakout")
        self.assertEqual(data["matched_total"], 2)
        self.assertEqual(len(data["trades"]), 1)
        self.assertEqual(data["insights"]["count"], 2)
        self.assertEqual(data["insights"]["decided"], 1)
        self.assertEqual(data["setups"], ["Breakout", "Pullback"])
        self.assertIn("paper journal review", data["journal_text"])

    def test_history_search_and_dates(self):
        data = self.book.history(query="pullback", date_from="2026-12-02",
                                 date_to="2026-12-02")
        self.assertEqual([t["id"] for t in data["trades"]], [2])
        self.assertAlmostEqual(data["insights"]["total_r"], -1.5)

    def test_history_rejects_bad_filters(self):
        for kwargs in ({"timeframe": "M2"}, {"date_from": "2026-13-01"},
                       {"date_from": "2026-12-03", "date_to": "2026-12-01"},
                       {"query": "x" * 121}):
            with self.assertRaises(ValueError):
                self.book.history(**kwargs)

    def test_http_journal_params_and_bad_date(self):
        import server
        from unittest.mock import patch
        client = server.app.test_client()
        with patch.object(server, "_get_paper_book", return_value=self.book):
            ok = client.get("/api/paper/history?setup=Breakout&q=break")
            bad = client.get("/api/paper/history?from=2026-13-01")
            dup = client.get("/api/paper/history?q=a&q=b")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json["insights"]["count"], 2)
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(dup.status_code, 400)


class WorkspaceJournalMarkupTests(unittest.TestCase):
    def test_controls_and_token_only_styles(self):
        text = (Path(__file__).parent.parent / "workspace.html").read_text(
            encoding="utf-8")
        for marker in ('id="journalQuery"', 'id="journalSetup"',
                       'id="journalTimeframe"', 'id="journalFrom"',
                       'id="journalTo"', 'id="journalInsights"',
                       'id="exportJournalText"', "renderJournalInsights",
                       "journalParams()"):
            self.assertIn(marker, text)
        block = text.split('id="journal-review-round91"', 1)[1].split("</style>", 1)[0]
        self.assertNotRegex(block, r"#[0-9a-fA-F]{3,8}\b")


if __name__ == "__main__":
    unittest.main()
