"""Round 104 Bundle A: display-honesty completions III.

A1 — Equity panel clears the stale curve on failure (Round 103 R1,
carried): paperEqLoad's catch said "unavailable" while the previous
curve stayed drawn and its aria-label still described the old data —
the one panel whose error arm neither cleared stale visuals nor
labelled retained data as retained. The catch now destroys
paperEqChart and resets the canvas aria-label, the same shape as
btLoadResults.
A2 — Equity series time-ordered (Round 104 R2): _equity_rows read
snapshots ORDER BY id, so out-of-order stamps (hand-edit or clock
skew at record time) drew a time-travelling curve, flipped the sign
of change_r, and invented a phantom drawdown. The series is now
ORDER BY observed_utc ASC, id ASC; chart, summary figures, latest,
change_r, drawdown and CSV all flow from that ordering.
"""
import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from node_harness import extract_function, run_node
from paper_book import PaperBook

ENGINE = Path(__file__).resolve().parent.parent
UTC = timezone.utc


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


class EquityFailureClearsChartTests(unittest.TestCase):
    def test_catch_destroys_chart_and_resets_aria_label(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        fn = _extract_async_function(text, "paperEqLoad")
        catch = fn.split("}catch(e){", 1)[1]
        self.assertIn("paperEqChart.destroy()", catch)
        self.assertIn("paperEqChart = null", catch)
        self.assertIn("paper-eq-canvas", catch)
        self.assertIn("aria-label", catch)
        self.assertIn("unavailable", catch.lower())

    def test_ok_load_then_503_leaves_no_chart(self):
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
            "const payload={points:["
            "{observed_utc:'2026-12-10T12:00:00+00:00',equity_r:1.0,"
            "realized_r:1.0,open_r:0.0,open_trades:0,peak_r:1.0,"
            "drawdown_r:0.0},"
            "{observed_utc:'2026-12-10T13:00:00+00:00',equity_r:1.5,"
            "realized_r:1.5,open_r:0.0,open_trades:0,peak_r:1.5,"
            "drawdown_r:0.0}],"
            "latest:{observed_utc:'2026-12-10T13:00:00+00:00',"
            "equity_r:1.5,realized_r:1.5,open_r:0.0,open_trades:0},"
            "change_r:0.5,max_drawdown_r:0.0,current_drawdown_r:0.0,"
            "sampled_points:2,total_points:2,markers_total:0,"
            "journal_markers:[],markers_future:0};\n"
            "let mode='ok';\n"
            "globalThis.fetch=async()=>mode==='ok'"
            "?{ok:true,json:async()=>payload}"
            ":{ok:false,status:503,json:async()=>({})};\n"
            + extract_function(text, "paperEqValidate") + "\n"
            + extract_function(text, "paperEqMarkerNote") + "\n"
            + _extract_async_function(text, "paperEqLoad") + "\n"
            "(async()=>{\n"
            "  await paperEqLoad('session');\n"
            "  console.log('ok:'+liveCharts+':'+summaryText.slice(0,7));\n"
            "  mode='fail';\n"
            "  await paperEqLoad('session');\n"
            "  console.log('fail:'+liveCharts+':'+summaryText+':'+canvasAria);\n"
            "})();\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        # OK load draws one chart and states the equity figure.
        self.assertEqual(lines[0], "ok:1:Equity ")
        # 503 poll: chart destroyed, summary unavailable, canvas
        # label no longer describes the old data.
        self.assertEqual(
            lines[1],
            "fail:0:Paper equity unavailable: HTTP 503:"
            "Paper-account equity curve unavailable.")


class EquityTimeOrderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def seed(self, rows):
        """Insert snapshots in the given (id) order, bypassing the
        cadence cap — the out-of-order class under test."""
        with self.book.db() as db:
            for stamp, equity in rows:
                db.execute(
                    "INSERT INTO paper_equity_snapshots(observed_utc,"
                    "realized_r,open_r,equity_r,open_trades,context_key) "
                    "VALUES (?,?,0,?,0,'ctx')", (stamp, equity, equity))

    def test_out_of_order_insert_reads_time_ordered(self):
        # Id order: 12:00 0.25, 10:00 0.0, 12:00 0.5, 13:00 0.5.
        # Time order is monotonic, so there is no real drawdown;
        # by id the 0.25 -> 0.0 step was a phantom -0.25R drawdown
        # and change_r was +0.25 instead of +0.50.
        self.seed([
            ("2026-12-10T12:00:00+00:00", 0.25),
            ("2026-12-10T10:00:00+00:00", 0.0),
            ("2026-12-10T12:00:00+00:00", 0.5),
            ("2026-12-10T13:00:00+00:00", 0.5),
        ])
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 10, 14, tzinfo=UTC))
        stamps = [p["observed_utc"] for p in series["points"]]
        self.assertEqual(stamps, [
            "2026-12-10T10:00:00+00:00",
            "2026-12-10T12:00:00+00:00",
            "2026-12-10T12:00:00+00:00",
            "2026-12-10T13:00:00+00:00",
        ])
        self.assertAlmostEqual(series["change_r"], 0.50)
        self.assertAlmostEqual(series["max_drawdown_r"], 0.0)
        self.assertEqual(series["latest"]["observed_utc"],
                         "2026-12-10T13:00:00+00:00")
        self.assertAlmostEqual(series["latest"]["equity_r"], 0.5)

    def test_audit_probe_values_change_sign_is_fixed(self):
        # The Round 104 audit's exact probe: by id, change_r was
        # -0.50R; time-ordered it is +0.50R.
        self.seed([
            ("2026-12-10T12:00:00+00:00", 1.0),
            ("2026-12-10T10:00:00+00:00", 0.0),
            ("2026-12-10T12:00:00+00:00", 1.5),
            ("2026-12-10T13:00:00+00:00", 0.5),
        ])
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 10, 14, tzinfo=UTC))
        self.assertAlmostEqual(series["change_r"], 0.50)
        self.assertEqual(series["latest"]["observed_utc"],
                         "2026-12-10T13:00:00+00:00")
        # The 1.5 -> 0.5 step is a real drawdown in time order.
        self.assertAlmostEqual(series["max_drawdown_r"], -1.0)

    def test_duplicate_stamps_adjacent_and_both_kept(self):
        self.seed([
            ("2026-12-10T12:00:00+00:00", 0.25),
            ("2026-12-10T10:00:00+00:00", 0.0),
            ("2026-12-10T12:00:00+00:00", 0.5),
            ("2026-12-10T13:00:00+00:00", 0.5),
        ])
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 10, 14, tzinfo=UTC))
        self.assertEqual(series["total_points"], 4)
        dupes = [p for p in series["points"]
                 if p["observed_utc"] == "2026-12-10T12:00:00+00:00"]
        self.assertEqual([p["equity_r"] for p in dupes], [0.25, 0.5])

    def test_equity_csv_rows_time_ordered(self):
        self.seed([
            ("2026-12-10T12:00:00+00:00", 0.25),
            ("2026-12-10T10:00:00+00:00", 0.0),
            ("2026-12-10T12:00:00+00:00", 0.5),
            ("2026-12-10T13:00:00+00:00", 0.5),
        ])
        csv_text = self.book.equity_csv(
            "all", now=datetime(2026, 12, 10, 14, tzinfo=UTC))
        lines = csv_text.strip().splitlines()
        self.assertIn("4 snapshots", lines[0])
        rows = lines[2:]
        self.assertEqual([r.split(",")[0] for r in rows], [
            "2026-12-10T10:00:00+00:00",
            "2026-12-10T12:00:00+00:00",
            "2026-12-10T12:00:00+00:00",
            "2026-12-10T13:00:00+00:00",
        ])


if __name__ == "__main__":
    unittest.main()
