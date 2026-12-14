"""Round 97 Bundle A: display-honesty completions.

A1 — alert-history timeframe filter in the workspace (server
already allowlisted it; the panel never exposed it).
A2 — future-dated journal markers labelled (server count + note).
A3 — equity sampling stated in the caption (JS only).
"""
import re
import unittest
from pathlib import Path

from node_harness import extract_function, run_node

ENGINE = Path(__file__).resolve().parent.parent


def read(name):
    return (ENGINE / name).read_text(encoding="utf-8")


def extract_indented(text, name):
    """Brace-balanced extraction for page functions indented
    inside the workspace script block — node_harness only
    matches functions at column 0."""
    m = re.search(r"^[ \t]*function " + re.escape(name) + r"\(",
                  text, re.M)
    if not m:
        raise AssertionError(f"function {name} not found")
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


class TimeframeFilterTests(unittest.TestCase):
    def test_select_options_match_server_allowlist(self):
        from alert_visibility import ALERT_TIMEFRAMES
        text = read("workspace.html")
        select = text.split('id="alertTimeframeFilter"', 1)[1]
        select = select.split("</select>", 1)[0]
        options = re.findall(r'<option value="([^"]*)">', select)
        self.assertEqual(options, [""] + list(ALERT_TIMEFRAMES))

    def test_query_builder_composes_timeframe(self):
        text = read("workspace.html")
        script = (
            "let vals={alertEventFilter:'news_block',"
            "alertSideFilter:'BUY',alertTimeframeFilter:'M15'};\n"
            "const $=(id)=>({value:vals[id]||''});\n"
            + extract_indented(text, "alertHistoryQuery") + "\n"
            "console.log(alertHistoryQuery(10));\n"
            "vals={alertEventFilter:'',alertSideFilter:'',"
            "alertTimeframeFilter:''};\n"
            "console.log(alertHistoryQuery(10));\n"
            "vals={alertEventFilter:'vote_block',alertSideFilter:'',"
            "alertTimeframeFilter:'H1'};\n"
            "console.log(alertHistoryQuery(200));\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(
            lines[0],
            "limit=10&event_type=news_block&side=BUY&timeframe=M15")
        self.assertEqual(lines[1], "limit=10")
        self.assertEqual(
            lines[2], "limit=200&event_type=vote_block&timeframe=H1")

    def test_filter_wiring(self):
        text = read("workspace.html")
        for needle in ('id="alertTimeframeFilter"',
                       "timeframe: $(\"alertTimeframeFilter\").value",
                       '"alertTimeframeFilter"',
                       "alertHistoryQuery(10)",
                       "alertHistoryQuery(200)"):
            self.assertIn(needle, text)
        # Persist + restore + change listener + query all name
        # the select (plus the select itself: five mentions).
        self.assertEqual(text.count("alertTimeframeFilter"), 5)


class MarkerNoteTests(unittest.TestCase):
    def test_future_dated_appended_only_when_positive(self):
        text = read("dashboard.html")
        script = (
            extract_function(text, "paperEqMarkerNote") + "\n"
            "console.log(paperEqMarkerNote({markers_total:2,"
            "markers_future:1,journal_markers:[{opens:1,closes:0},"
            "{opens:0,closes:1}]}));\n"
            "console.log(paperEqMarkerNote({markers_total:2,"
            "markers_future:0,journal_markers:[{opens:1,closes:0},"
            "{opens:0,closes:1}]}));\n"
            "console.log(paperEqMarkerNote({markers_total:0,"
            "markers_future:0,journal_markers:[]}));\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(
            lines[0], "2 journal markers (1 opens, 1 closes, 1 future-dated)")
        self.assertEqual(lines[1], "2 journal markers (1 opens, 1 closes)")
        self.assertEqual(lines[2], "no journal events in this range")


class SamplingCaptionTests(unittest.TestCase):
    def test_sample_note_wired_to_summary_and_aria_label(self):
        text = read("dashboard.html")
        for needle in ("d.sampled_points < d.total_points",
                       "chart sampled: ' + d.sampled_points + ' of ' +",
                       "full series in the CSV export"):
            self.assertIn(needle, text)
        # Defined once, used in both the summary text and the
        # chart aria-label (same note path as the marker note).
        self.assertGreaterEqual(text.count("sampleNote"), 3)


if __name__ == "__main__":
    unittest.main()
