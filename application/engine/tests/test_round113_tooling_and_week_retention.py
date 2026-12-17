"""Round 113 Bundle A: tooling currency + display-honesty completions V.

A1 — ruff 0.17.7 -> 0.17.8: the pin is bumped in
requirements-dev.txt, both CI jobs, and the local venv, and
test_tool_pins_bumped_everywhere (test_round92_presentation.py)
now asserts "ruff==0.17.8" present and "ruff==0.17.7" absent.
No new test file for A1; the pin test is the verification.
A2 — Retention note on the "Week" range (carried W1 from Round
109): the retention note was gated to "All" only, while the API
fields already exist for every range and a week of snapshots
can exceed the 10,000 cap. The gating is extended one line
each in dashboard.html (summary + canvas aria-label) and
paper_book.py (CSV header). No cap change, no repair of
discarded snapshots, no session-range note (unreachable: max
1,440 snapshots in 24h).
"""
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from node_harness import extract_function, run_node
from paper_book import PaperBook

ENGINE = Path(__file__).resolve().parent.parent
UTC = timezone.utc
BASE = datetime(2026, 12, 10, 0, tzinfo=UTC)


def _extract_async_function(text, name):
    """Brace-balanced extraction for `async function name(...)`."""
    m = re.search(r"^async function " + re.escape(name) + r"\(", text, re.M)
    if not m:
        raise AssertionError(f"async function {name} not found")
    i = text.index("{", m.start())
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[m.start():j + 1]
    raise AssertionError(f"unbalanced braces in {name}")


class WeekCsvRetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def seed(self, count, first_id=1, start=BASE):
        """Insert `count` snapshots with consecutive ids starting at
        `first_id`, bypassing the cadence cap. first_id > 1 means
        older rows were discarded at the retention cap. `start` is
        the first stamp; the week tests pass a start inside the
        7-day window so all rows fall in the week range."""
        stamps = [start + timedelta(seconds=60 * i) for i in range(count)]
        rows = [(first_id + i, stamps[i].isoformat(), i * 0.001, 0.0,
                 i * 0.001, 0, "ctx") for i in range(count)]
        with self.book.db() as db:
            db.executemany(
                "INSERT INTO paper_equity_snapshots(id,observed_utc,"
                "realized_r,open_r,equity_r,open_trades,context_key) "
                "VALUES (?,?,?,?,?,?,?)", rows)
        return stamps

    def test_truncated_week_csv_header_states_retention(self):
        # 10,000 rows retained, ids 3..10002, all inside the last
        # 7 days relative to the read instant.
        stamps = self.seed(10000, first_id=3,
                          start=datetime(2026, 12, 13, 1, 21, tzinfo=UTC))
        csv_text = self.book.equity_csv(
            "week", now=datetime(2026, 12, 20, tzinfo=UTC))
        header = csv_text.splitlines()[0]
        self.assertIn("10000 snapshots", header)
        self.assertIn(
            "Retention: only the latest 10000 snapshots are retained "
            f"(oldest available {stamps[0].isoformat()})", header)

    def test_week_csv_header_has_no_retention_when_not_truncated(self):
        self.seed(10000, first_id=1,
                  start=datetime(2026, 12, 13, 1, 21, tzinfo=UTC))
        csv_text = self.book.equity_csv(
            "week", now=datetime(2026, 12, 20, tzinfo=UTC))
        self.assertNotIn("Retention:", csv_text.splitlines()[0])

    def test_truncated_week_series_exposes_retention_fields(self):
        stamps = self.seed(10000, first_id=3,
                          start=datetime(2026, 12, 13, 1, 21, tzinfo=UTC))
        series = self.book.equity_series(
            "week", now=datetime(2026, 12, 20, tzinfo=UTC))
        self.assertTrue(series["retention_truncated"])
        self.assertEqual(series["retention_oldest_utc"],
                         stamps[0].isoformat())
        self.assertEqual(series["retention_cap"], 10000)


class WeekRetentionNoteNodeTests(unittest.TestCase):
    def _run_paper_eq_load(self, range_name, payload):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        script = (
            "let paperEqRange='session';\n"
            "let paperEqChart=null;\n"
            "let liveCharts=0;\n"
            "class Chart{constructor(){liveCharts++;}destroy(){liveCharts--;}}\n"
            "globalThis.window={Chart};\n"
            "const PALETTE={grid:'#888',red:'#f00',green:'#0f0',"
            "chartUp:'#0f0',chartDown:'#f00',muted:'#888',purple:'#80f',"
            "blue:'#00f',amber:'#fa0'};\n"
            "function paletteRgba(c,a){return c;}\n"
            "function themeChartDefaults(){}\n"
            "function paperEqMarkerPlugin(d){return {id:'stub'};}\n"
            "let summaryText='',canvasAria='';\n"
            "function makeEl(){return {classList:{toggle(){}},"
            "set textContent(v){summaryText=v;},"
            "get textContent(){return summaryText;},"
            "setAttribute(k,v){if(k==='aria-label')canvasAria=v;},"
            "getContext(){return {};}};}\n"
            "const els={};\n"
            "globalThis.document={getElementById(id){"
            "if(!els[id])els[id]=makeEl();return els[id];}};\n"
            "const payload=" + payload + ";\n"
            "globalThis.fetch=async()=>({ok:true,json:async()=>payload});\n"
            + extract_function(text, "paperEqValidate") + "\n"
            + extract_function(text, "paperEqMarkerNote") + "\n"
            + _extract_async_function(text, "paperEqLoad") + "\n"
            "(async()=>{\n"
            "  await paperEqLoad('" + range_name + "');\n"
            "  console.log(summaryText);\n"
            "  console.log(canvasAria);\n"
            "})();\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip().splitlines()

    def _payload(self, truncated):
        point = ("{observed_utc:'2026-12-10T12:00:00+00:00',"
                 "equity_r:1.0,realized_r:1.0,open_r:0.0,open_trades:0,"
                 "peak_r:1.0,drawdown_r:0.0}")
        return ("{points:[" + point + "],"
                "latest:{observed_utc:'2026-12-10T12:00:00+00:00',"
                "equity_r:1.0,realized_r:1.0,open_r:0.0,open_trades:0},"
                "change_r:0.0,max_drawdown_r:0.0,current_drawdown_r:0.0,"
                "sampled_points:1,total_points:1,markers_total:0,"
                "journal_markers:[],markers_future:0,"
                "retention_truncated:" + ("true" if truncated else "false") + ","
                "retention_oldest_utc:" +
                ("'2026-12-10T00:00:00+00:00'" if truncated else "null") + ","
                "retention_cap:10000}")

    def test_week_range_truncated_shows_retention_note(self):
        lines = self._run_paper_eq_load("week", self._payload(True))
        self.assertIn(
            "retention: only the latest 10000 snapshots are retained; "
            "oldest available 2026-12-10T00:00:00+00:00", lines[0])
        self.assertIn("retention: only the latest 10000 snapshots",
                      lines[1])

    def test_week_range_not_truncated_shows_no_retention_note(self):
        lines = self._run_paper_eq_load("week", self._payload(False))
        self.assertNotIn("retention:", lines[0])
        self.assertNotIn("retention:", lines[1])

    def test_all_range_truncated_still_shows_retention_note(self):
        lines = self._run_paper_eq_load("all", self._payload(True))
        self.assertIn(
            "retention: only the latest 10000 snapshots are retained; "
            "oldest available 2026-12-10T00:00:00+00:00", lines[0])
        self.assertIn("retention: only the latest 10000 snapshots",
                      lines[1])


if __name__ == "__main__":
    unittest.main()
