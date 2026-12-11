"""Round 92 Bundle B: journal notes/tags, tag filter, CSV export."""
import csv
import io
import sqlite3
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from unittest.mock import patch

from journal_insights import (filter_trades, format_journal_csv,
                              format_journal_text, normalize_tags,
                              summarize, validate_note)
from paper_book import PaperBook
from test_round91_journal import trade as _trade


def trade(tid, journal_note="", journal_tags="", **kwargs):
    row = _trade(tid, **kwargs)
    row["journal_note"] = journal_note
    row["journal_tags"] = journal_tags
    return row


class NormalizeTests(unittest.TestCase):
    def test_tags_normalized_deduped_lowercase(self):
        self.assertEqual(normalize_tags(" Breakout, London ,breakout"),
                         ["breakout", "london"])
        self.assertEqual(normalize_tags(["A-Grade", "a-grade"]), ["a-grade"])
        self.assertEqual(normalize_tags(""), [])
        self.assertEqual(normalize_tags(None), [])

    def test_bad_tags_rejected(self):
        for bad in ("x" * 25, "bad!tag", "-lead", ",".join(f"t{i}" for i in range(9)),
                    42, [1], ["ok", "no!"]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                normalize_tags(bad)

    def test_note_validation(self):
        self.assertEqual(validate_note("  hi\nthere "), "hi\nthere")
        self.assertEqual(validate_note(None), "")
        for bad in ("x" * 1001, "bell\x07", 42):
            with self.assertRaises(ValueError):
                validate_note(bad)


class FilterCsvTests(unittest.TestCase):
    def setUp(self):
        self.trades = [
            trade(2, journal_note="Waited for retest", journal_tags="breakout,london"),
            trade(1, pattern="Pullback", status="LOSS", pnl=-1.0,
                  journal_note="", journal_tags="london"),
        ]

    def test_tag_filter_exact_and_search_covers_note_tags(self):
        self.assertEqual([t["id"] for t in filter_trades(self.trades, tag="breakout")], [2])
        self.assertEqual([t["id"] for t in filter_trades(self.trades, tag="london")], [2, 1])
        self.assertEqual([t["id"] for t in filter_trades(self.trades, query="retest")], [2])
        # Insights stay correct over the tag-filtered set.
        summary = summarize(filter_trades(self.trades, tag="breakout"))
        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["win_rate"], 100.0)

    def test_csv_allowlist_quoting_and_formula_guard(self):
        rows = [trade(1, pattern="=2+5", journal_note='a,"b"\nc',
                      journal_tags="x,y")]
        text = format_journal_csv(rows)
        parsed = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(parsed[0]["pattern"], "'=2+5")
        self.assertEqual(parsed[0]["journal_note"], 'a,"b"\nc')
        self.assertNotIn("context_key", text)
        self.assertNotIn("event_id", text)

    def test_text_export_includes_tags_and_note(self):
        text = format_journal_text(self.trades, summarize(self.trades), {})
        self.assertIn("tags: breakout, london", text)
        self.assertIn("note: Waited for retest", text)


class BookJournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "paper.sqlite3"
        self.book = PaperBook(self.path)
        with self.book.db() as db:
            db.execute(
                "INSERT INTO paper_trades(id,symbol,event_id,side,timeframe,"
                "pattern,opened_utc,entry,sl,tp,status,last_quote_utc,"
                "current_price,closed_utc,exit_price,pnl_r,reason,context_key) "
                "VALUES (1,'BTCUSD','evt-1','BUY','M15','Breakout',"
                "'2026-12-01T10:00:00+00:00',100,99,102,'WIN',"
                "'2026-12-01T11:00:00+00:00',102.5,'2026-12-01T11:00:00+00:00',"
                "102,2.0,'sampled','ctx')")

    def tearDown(self):
        self.tmp.cleanup()

    def test_update_journal_round_trip_and_history(self):
        updated = self.book.update_journal(1, note="Clean retest",
                                           tags="Breakout, london")
        self.assertEqual(updated["journal_note"], "Clean retest")
        self.assertEqual(updated["journal_tags"], "breakout,london")
        data = self.book.history(tag="london")
        self.assertEqual(data["matched_total"], 1)
        self.assertEqual(data["tags"], ["breakout", "london"])
        self.assertIn("Clean retest", data["journal_csv"])
        self.assertEqual(self.book.history(tag="nope")["matched_total"], 0)

    def test_update_journal_errors(self):
        with self.assertRaises(LookupError):
            self.book.update_journal(99, note="x")
        for kwargs in ({"note": "x" * 1001}, {"tags": "bad!"}, {"note": 1}):
            with self.assertRaises(ValueError):
                self.book.update_journal(1, **kwargs)
        with self.assertRaises(ValueError):
            self.book.update_journal("1", note="x")
        with self.assertRaises(ValueError):
            self.book.history(tag="a,b")

    def test_migration_from_pre_round92_schema(self):
        legacy = Path(self.tmp.name) / "legacy.sqlite3"
        db = sqlite3.connect(legacy)
        db.executescript("""
            CREATE TABLE paper_trades (
              id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, event_id TEXT NOT NULL,
              side TEXT NOT NULL, timeframe TEXT NOT NULL, pattern TEXT NOT NULL,
              opened_utc TEXT NOT NULL, entry REAL NOT NULL, sl REAL NOT NULL,
              tp REAL NOT NULL, status TEXT NOT NULL, last_quote_utc TEXT NOT NULL,
              current_price REAL NOT NULL, closed_utc TEXT, exit_price REAL,
              pnl_r REAL, reason TEXT NOT NULL, context_key TEXT,
              UNIQUE(symbol,event_id));
            CREATE TABLE paper_quotes (symbol TEXT PRIMARY KEY,
              observed_utc TEXT NOT NULL, context_key TEXT);
            INSERT INTO paper_trades VALUES (1,'BTCUSD','e','BUY','M15','Breakout',
              '2026-12-01T10:00:00+00:00',100,99,102,'WIN',
              '2026-12-01T11:00:00+00:00',102.5,'2026-12-01T11:00:00+00:00',
              102,2.0,'sampled','ctx');
        """)
        db.commit(); db.close()
        book = PaperBook(legacy)  # migration adds journal columns
        data = book.history()
        self.assertEqual(data["trades"][0]["journal_note"], "")
        self.assertEqual(data["trades"][0]["journal_tags"], "")
        book.update_journal(1, note="after migration", tags="legacy")
        self.assertEqual(book.history(tag="legacy")["matched_total"], 1)

    def test_http_journal_edit_and_status_codes(self):
        import server
        client = server.app.test_client()
        with patch.object(server, "_get_paper_book", return_value=self.book):
            ok = client.post("/api/paper/journal",
                             json={"id": 1, "note": "n", "tags": "a,b"})
            missing = client.post("/api/paper/journal",
                                  json={"id": 99, "note": "n"})
            bad = client.post("/api/paper/journal",
                              json={"id": 1, "tags": "bad!"})
            extra = client.post("/api/paper/journal",
                                json={"id": 1, "note": "n", "evil": 1})
            filtered = client.get("/api/paper/history?tag=a")
            bad_tag = client.get("/api/paper/history?tag=bad!")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json["trade"]["journal_tags"], "a,b")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(extra.status_code, 400)
        self.assertEqual(filtered.json["matched_total"], 1)
        self.assertEqual(bad_tag.status_code, 400)


class ServerErrorArmTests(unittest.TestCase):
    """Round 92: paper-route error arms (also restores the Windows
    server.py coverage-floor margin the new route consumed)."""

    def setUp(self):
        import server
        self.server = server
        self.client = server.app.test_client()

    def test_journal_bad_bodies(self):
        self.assertEqual(self.client.post(
            "/api/paper/journal", data="not json",
            content_type="application/json").status_code, 400)
        for payload in ({"id": "1"}, {"id": True}, {"id": 0}, {}):
            self.assertEqual(self.client.post(
                "/api/paper/journal", json=payload).status_code, 400)

    def test_journal_corrupt_store_is_503(self):
        for exc in (ValueError("corrupt"), RuntimeError("io")):
            book = unittest.mock.MagicMock()
            book.update_journal.side_effect = exc
            with patch.object(self.server, "_get_paper_book",
                              return_value=book):
                response = self.client.post(
                    "/api/paper/journal", json={"id": 1, "note": "n"})
            self.assertEqual(response.status_code, 503)

    def test_equity_and_history_error_arms(self):
        self.assertEqual(self.client.get(
            "/api/paper/equity?range=week&range=all").status_code, 400)
        self.assertEqual(self.client.get(
            "/api/paper/equity?range=month").status_code, 400)
        self.assertEqual(self.client.get(
            "/api/paper/history?timeframe=M2").status_code, 400)
        book = unittest.mock.MagicMock()
        book.equity_series.side_effect = RuntimeError("io")
        book.history.side_effect = RuntimeError("io")
        with patch.object(self.server, "_get_paper_book", return_value=book):
            self.assertEqual(self.client.get(
                "/api/paper/equity").status_code, 503)
            self.assertEqual(self.client.get(
                "/api/paper/history").status_code, 503)


class WorkspaceJournalMarkupTests(unittest.TestCase):
    def test_round92_controls(self):
        text = (Path(__file__).parent.parent / "workspace.html").read_text(
            encoding="utf-8")
        for marker in ('id="journalTag"', 'id="exportJournalCsv"',
                       'id="journalEditor"', 'id="journalNote"',
                       'id="journalTags"', 'id="journalSave"',
                       "Opened from (UTC)", "Opened to (UTC)",
                       "exportJournalCsv", "saveJournalEditor",
                       "/api/paper/journal"):
            self.assertIn(marker, text)


if __name__ == "__main__":
    unittest.main()
