"""Round 101 Bundle A: display-honesty completions II.

A1 — Refresh the replay cache when the research widget is re-shown
(Round 100 R1, carried): resumeDashboardWidget now calls
loadReplayStats() when key is 'research'. The Round 99 gate inside
loadReplayStats still holds while hidden (0 fetches); re-show
refreshes the cache instead of serving stats up to 2 minutes stale.
A2 — The backtest view surfaces the sample-adequacy verdict:
adequate_sample / minimum_sample_size were computed by the API and
stored in history but never rendered, so a 3-trade 100% win-rate run
displayed its win rate with no inadequacy marker. The summary line
now appends the verdict when both fields are present, and nothing
when they are absent (legacy reports lack them).
"""
import unittest
from pathlib import Path

from node_harness import extract_function, run_node

ENGINE = Path(__file__).resolve().parent.parent


def _extract_async_function(text, name):
    """Brace-balanced extraction for `async function name(...)`.

    The shared node_harness.extract_function only matches functions
    declared as `function name(` at line start, not `async function`.
    """
    import re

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


class ReplayCacheReshowTests(unittest.TestCase):
    def test_resume_calls_load_replay_stats_for_research(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        fn = extract_function(text, "resumeDashboardWidget")
        self.assertIn("loadReplayStats()", fn)
        self.assertIn("key==='research'", fn)

    def test_hidden_no_fetch_reshow_refreshes_cache(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        script = (
            "const SETUP_STATE={};\n"
            "let visible=false;\n"
            "function dashboardWidgetVisible(k){return visible;}\n"
            "let fetchCalls=0,btCalls=0;\n"
            "globalThis.fetch=async()=>{fetchCalls++;"
            "return {ok:true,json:async()=>"
            "({ready:true,by_strategy:{STRAT:7}})};};\n"
            "function dashboardMainPollNeeded(){return true;}\n"
            "function fetchRender(){}\n"
            "function btLoadResults(){btCalls++;}\n"
            "function paperEqLoad(){}\n"
            "let G={activeTab:'dashboard'};\n"
            "const sleep=(ms)=>new Promise(r=>setTimeout(r,ms));\n"
            + extract_function(text, "resumeDashboardWidget") + "\n"
            + _extract_async_function(text, "loadReplayStats") + "\n"
            "(async()=>{\n"
            "  resumeDashboardWidget('research');\n"
            "  await sleep(10);\n"
            "  console.log('hidden:'+fetchCalls+':'+"
            "JSON.stringify(SETUP_STATE.replayCache));\n"
            "  visible=true;\n"
            "  resumeDashboardWidget('research');\n"
            "  await sleep(10);\n"
            "  console.log('reshow:'+fetchCalls+':'+"
            "JSON.stringify(SETUP_STATE.replayCache));\n"
            "  G.activeTab='backtest';\n"
            "  resumeDashboardWidget('research');\n"
            "  await sleep(10);\n"
            "  console.log('backtest:'+fetchCalls+':'+"
            "JSON.stringify(SETUP_STATE.replayCache)+':bt'+btCalls);\n"
            "})();\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        # Hidden: gate holds, no fetch, cache never touched.
        self.assertEqual(lines[0], "hidden:0:undefined")
        # Re-show: one fetch, cache filled.
        self.assertEqual(lines[1], 'reshow:1:{"STRAT":7}')
        # Re-show on the backtest tab: same refresh, plus btLoadResults.
        self.assertEqual(lines[2], 'backtest:2:{"STRAT":7}:bt1')


class SampleAdequacyTests(unittest.TestCase):
    def test_summary_line_uses_status_helper(self):
        text = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        fn = _extract_async_function(text, "loadResults")
        self.assertIn("btStatusLine(d)", fn)

    def test_adequacy_fragment_references_both_fields(self):
        text = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        fn = extract_function(text, "btAdequacyFragment")
        self.assertIn("adequate_sample", fn)
        self.assertIn("minimum_sample_size", fn)

    def test_status_line_verdicts(self):
        text = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        script = (
            extract_function(text, "btAdequacyFragment") + "\n"
            + extract_function(text, "btStatusLine") + "\n"
            "const cases=[\n"
            "  ['small',{result_source:'live',generated:'2026-12-15',"
            "total_trades:3,win_rate:100,adequate_sample:false,"
            "minimum_sample_size:30}],\n"
            "  ['adequate',{result_source:'live',generated:'2026-12-15',"
            "total_trades:45,win_rate:60,adequate_sample:true,"
            "minimum_sample_size:30}],\n"
            "  ['zero',{result_source:'live',generated:'2026-12-15',"
            "total_trades:0,win_rate:0,adequate_sample:false,"
            "minimum_sample_size:30}],\n"
            "  ['legacy',{result_source:'persisted_previous_run',"
            "generated:'2026-12-14',total_trades:12,win_rate:50}],\n"
            "];\n"
            "for(const [label,d] of cases)"
            "console.log(label+':'+btStatusLine(d));\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(
            lines[0],
            "small:Last run: 2026-12-15 · 3 completed trades"
            " · Win rate: 100% · Sample: inadequate"
            " (3 of minimum 30 trades)")
        self.assertEqual(
            lines[1],
            "adequate:Last run: 2026-12-15 · 45 completed trades"
            " · Win rate: 60% · Sample: adequate (45 ≥ 30 trades)")
        # Zero trades still shows "no performance evidence".
        self.assertIn("no performance evidence", lines[2])
        self.assertIn("Sample: inadequate (0 of minimum 30 trades)",
                      lines[2])
        # Legacy report without the fields shows no adequacy fragment.
        self.assertEqual(
            lines[3],
            "legacy:Saved previous run: 2026-12-14 · 12 completed trades"
            " · Win rate: 50%")
        self.assertNotIn("Sample:", lines[3])


if __name__ == "__main__":
    unittest.main()
