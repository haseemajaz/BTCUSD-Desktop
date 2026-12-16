"""Round 108 Bundle A: display-honesty completions IV.

A1 — Equity "All" range states its retention truncation (Round 105
R1, carried): after 10,002 snapshots the "All" range reported 10,000
points under the label "All snapshots" with no retention note in the
panel summary or the CSV header. The API now exposes
retention_truncated / retention_oldest_utc / retention_cap, the
dashboard appends a retention note to the summary when the "All"
range is truncated (same shape as the Round 97 sampling note), and
the CSV header states the retention for the "All" range. No cap
change, no repair of discarded snapshots.
A2 — Zero-trade reports do not draw an equity curve (Round 108 R2):
a legacy zero-trade report with a non-empty curve drew the curve in
the backtest view beside "no performance evidence" and on the
dashboard widget with no caveat at all. renderEquity and
btRenderEquity now return early when total_trades === 0: the
backtest view shows its existing "No recorded curve points in this
report." fallback, the dashboard widget returns early as it already
does for an empty curve.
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


class RetentionTruncationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = PaperBook(Path(self.tmp.name) / "paper.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def seed(self, count, first_id=1):
        """Insert `count` snapshots with consecutive ids starting at
        `first_id`, bypassing the cadence cap. Explicit ids simulate
        the post-cap store state: first_id > 1 means older rows
        were discarded at the retention cap."""
        stamps = [BASE + timedelta(seconds=60 * i) for i in range(count)]
        rows = [(first_id + i, stamps[i].isoformat(), i * 0.001, 0.0,
                 i * 0.001, 0, "ctx") for i in range(count)]
        with self.book.db() as db:
            db.executemany(
                "INSERT INTO paper_equity_snapshots(id,observed_utc,"
                "realized_r,open_r,equity_r,open_trades,context_key) "
                "VALUES (?,?,?,?,?,?,?)", rows)
        return stamps

    def test_truncated_all_range_states_retention(self):
        # 10,000 rows retained, ids 3..10002: two older snapshots
        # were discarded at the cap (the Round 105 probe shape).
        stamps = self.seed(10000, first_id=3)
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 20, tzinfo=UTC))
        self.assertEqual(series["total_points"], 10000)
        self.assertTrue(series["retention_truncated"])
        self.assertEqual(series["retention_oldest_utc"],
                         stamps[0].isoformat())
        self.assertEqual(series["retention_cap"], 10000)
        self.assertEqual(series["points"][0]["observed_utc"],
                         stamps[0].isoformat())
        # change_r is correct for the retained window only.
        self.assertAlmostEqual(series["change_r"], 9.999)

    def test_truncated_csv_header_states_retention(self):
        stamps = self.seed(10000, first_id=3)
        csv_text = self.book.equity_csv(
            "all", now=datetime(2026, 12, 20, tzinfo=UTC))
        header = csv_text.splitlines()[0]
        self.assertIn("10000 snapshots", header)
        self.assertIn(
            "Retention: only the latest 10000 snapshots are retained "
            f"(oldest available {stamps[0].isoformat()})", header)

    def test_at_cap_from_fresh_store_is_not_truncated(self):
        # Exactly 10,000 rows recorded from a fresh store: ids
        # 1..10000, nothing discarded, so no retention note.
        self.seed(10000, first_id=1)
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 20, tzinfo=UTC))
        self.assertEqual(series["total_points"], 10000)
        self.assertFalse(series["retention_truncated"])
        self.assertIsNone(series["retention_oldest_utc"])
        csv_text = self.book.equity_csv(
            "all", now=datetime(2026, 12, 20, tzinfo=UTC))
        self.assertNotIn("Retention:", csv_text.splitlines()[0])

    def test_small_store_is_not_truncated(self):
        self.seed(4, first_id=1)
        series = self.book.equity_series(
            "all", now=datetime(2026, 12, 10, 14, tzinfo=UTC))
        self.assertEqual(series["total_points"], 4)
        self.assertFalse(series["retention_truncated"])
        self.assertIsNone(series["retention_oldest_utc"])
        self.assertEqual(series["retention_cap"], 10000)
        csv_text = self.book.equity_csv(
            "all", now=datetime(2026, 12, 10, 14, tzinfo=UTC))
        self.assertNotIn("Retention:", csv_text.splitlines()[0])


class RetentionNoteNodeTests(unittest.TestCase):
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

    def test_all_range_truncated_shows_retention_note(self):
        lines = self._run_paper_eq_load("all", self._payload(True))
        self.assertIn(
            "retention: only the latest 10000 snapshots are retained; "
            "oldest available 2026-12-10T00:00:00+00:00", lines[0])
        self.assertIn("retention: only the latest 10000 snapshots",
                      lines[1])

    def test_session_range_truncated_shows_no_retention_note(self):
        lines = self._run_paper_eq_load("session", self._payload(True))
        self.assertNotIn("retention:", lines[0])
        self.assertNotIn("retention:", lines[1])

    def test_all_range_not_truncated_shows_no_retention_note(self):
        lines = self._run_paper_eq_load("all", self._payload(False))
        self.assertNotIn("retention:", lines[0])
        self.assertNotIn("retention:", lines[1])


class ZeroTradeEquityCurveTests(unittest.TestCase):
    def _run_backtest_render(self, payload):
        text = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        shared = (ENGINE / "backtest_shared.js").read_text(
            encoding="utf-8")
        script = (
            "let liveCharts=0;\n"
            "let eqChart=null;\n"
            "class Chart{constructor(){liveCharts++;}destroy(){liveCharts--;}}\n"
            "globalThis.window={Chart};\n"
            "const PALETTE={grid:'#888',red:'#f00',green:'#0f0',"
            "muted:'#888'};\n"
            "function paletteRgba(c,a){return c;}\n"
            "const fallback={style:{display:''},textContent:''};\n"
            "const canvas={style:{visibility:''},"
            "nextElementSibling:fallback,"
            "getContext(){return {};}};\n"
            "globalThis.document={getElementById(id){return canvas;}};\n"
            + extract_function(shared, "btEquityValues") + "\n"
            + extract_function(text, "renderEquity") + "\n"
            "const d=" + payload + ";\n"
            "renderEquity(d);\n"
            "console.log(liveCharts+':'+canvas.style.visibility+':'+"
            "fallback.style.display+':'+fallback.textContent);\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def _run_dashboard_render(self, payload):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        shared = (ENGINE / "backtest_shared.js").read_text(
            encoding="utf-8")
        script = (
            "let drawn=0;\n"
            "let btEqChart=null;\n"
            "class Chart{constructor(c,config){drawn++;"
            "globalThis.curve=config.data.datasets[0].data;}"
            "destroy(){drawn--;}}\n"
            "globalThis.window={Chart};\n"
            "const PALETTE={chartUp:'#23d6a2',grid:'#1c2a42',"
            "green:'#88ddba',muted:'#7893ad'};\n"
            "function paletteRgba(c,a){return c;}\n"
            "function themeChartDefaults(){}\n"
            "globalThis.document={getElementById(id){return {"
            "getContext(){return {};}};}};\n"
            + extract_function(shared, "btEquityValues") + "\n"
            + extract_function(text, "btRenderEquity") + "\n"
            "const d=" + payload + ";\n"
            "btRenderEquity(d);\n"
            "console.log(drawn+':'+(globalThis.curve===undefined"
            "?'none':JSON.stringify(globalThis.curve)));\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_backtest_zero_trade_curve_not_drawn(self):
        # Legacy zero-trade payload with a 3-point rising curve.
        out = self._run_backtest_render(
            "{total_trades:0,equity_curve:[{cum_r:0.5},{cum_r:1.0},"
            "{cum_r:1.5}]}")
        self.assertEqual(
            out, "0:hidden:flex:No recorded curve points in this report.")

    def test_backtest_normal_report_still_draws(self):
        out = self._run_backtest_render(
            "{total_trades:3,equity_curve:[{cum_r:0.5},{cum_r:1.0},"
            "{cum_r:1.5}]}")
        self.assertTrue(out.startswith("1:visible:none:"), out)

    def test_backtest_genuine_zero_trade_empty_curve_unchanged(self):
        out = self._run_backtest_render(
            "{total_trades:0,equity_curve:[]}")
        self.assertEqual(
            out, "0:hidden:flex:No recorded curve points in this report.")

    def test_backtest_zero_trade_destroys_previous_chart(self):
        text = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        shared = (ENGINE / "backtest_shared.js").read_text(
            encoding="utf-8")
        script = (
            "let liveCharts=0;\n"
            "let eqChart=null;\n"
            "class Chart{constructor(){liveCharts++;}destroy(){liveCharts--;}}\n"
            "globalThis.window={Chart};\n"
            "const PALETTE={grid:'#888',red:'#f00',green:'#0f0',"
            "muted:'#888'};\n"
            "function paletteRgba(c,a){return c;}\n"
            "const fallback={style:{display:''},textContent:''};\n"
            "const canvas={style:{visibility:''},"
            "nextElementSibling:fallback,"
            "getContext(){return {};}};\n"
            "globalThis.document={getElementById(id){return canvas;}};\n"
            + extract_function(shared, "btEquityValues") + "\n"
            + extract_function(text, "renderEquity") + "\n"
            "renderEquity({total_trades:3,equity_curve:[{cum_r:0.5},"
            "{cum_r:1.0},{cum_r:1.5}]});\n"
            "renderEquity({total_trades:0,equity_curve:[{cum_r:0.5},"
            "{cum_r:1.0},{cum_r:1.5}]});\n"
            "console.log(liveCharts);\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "0")

    def test_dashboard_zero_trade_curve_not_drawn(self):
        out = self._run_dashboard_render(
            "{total_trades:0,equity_curve:[{cum_r:0.5},{cum_r:1.0},"
            "{cum_r:1.5}]}")
        self.assertEqual(out, "0:none")

    def test_dashboard_normal_report_still_draws(self):
        out = self._run_dashboard_render(
            "{total_trades:3,equity_curve:[{cum_r:0.5},{cum_r:1.0},"
            "{cum_r:1.5}]}")
        self.assertEqual(out, "1:[0.5,1,1.5]")

    def test_dashboard_genuine_zero_trade_empty_curve_unchanged(self):
        out = self._run_dashboard_render(
            "{total_trades:0,equity_curve:[]}")
        self.assertEqual(out, "0:none")

    def test_dashboard_payload_without_total_trades_still_draws(self):
        # Existing harness payloads (Round 80) carry no
        # total_trades; the gate is strictly === 0, so they
        # keep drawing.
        out = self._run_dashboard_render(
            "{equity_curve:[{cum_r:0},{cum_r:-1}]}")
        self.assertEqual(out, "1:[0,-1]")


if __name__ == "__main__":
    unittest.main()
