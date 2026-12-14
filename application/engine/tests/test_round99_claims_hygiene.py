"""Round 99 Bundle A: claims-match-reality hygiene.

A1 — CI actions moved to the current Node 24 majors (checkout v7.0.1,
setup-python v7.1.0). The v4.2.2/v5.5.0 pins both ran on node20,
which GitHub removed from hosted runners, so they were force-run
on an untested Node 24 runtime. The SHA-pin convention is unchanged.
A2 — the 2-minute replay-stats poll is gated on the research widget:
it was the one ungated poll, firing with every panel hidden, contrary
to the Round 95 "hidden panels stop their polls" claim.
"""
import unittest
from pathlib import Path

from node_harness import run_node

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent

CHECKOUT_SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"  # v7.0.1
SETUP_PYTHON_SHA = "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"  # v7.1.0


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


class CiNode24Tests(unittest.TestCase):
    def test_actions_are_current_node24_shas(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(
            encoding="utf-8")
        self.assertEqual(
            ci.count(f"actions/checkout@{CHECKOUT_SHA}"), 2,
            "checkout v7.0.1 must appear in both jobs")
        self.assertEqual(
            ci.count(f"actions/setup-python@{SETUP_PYTHON_SHA}"), 2,
            "setup-python v7.1.0 must appear in both jobs")
        self.assertIn("# v7.0.1", ci)
        self.assertIn("# v7.1.0", ci)
        self.assertNotIn("node20", ci.lower())
        self.assertNotIn("11bd71901bbe5b1630ceea73d27597364c9af683", ci)
        self.assertNotIn("8d9ed9ac5c53483de85588cdf95a591a75ab9f55", ci)


class ReplayStatsGateTests(unittest.TestCase):
    def test_load_replay_stats_references_research_gate(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        fn = _extract_async_function(text, "loadReplayStats")
        self.assertIn("dashboardWidgetVisible('research')", fn)

    def test_poll_skipped_when_research_hidden(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        script = (
            "const SETUP_STATE={};\n"
            "let visible=false;\n"
            "function dashboardWidgetVisible(k){return visible;}\n"
            "let fetchCalls=0;\n"
            "globalThis.fetch=async()=>{fetchCalls++;"
            "return {ok:true,json:async()=>"
            "({ready:true,by_strategy:{STRAT:7}})};};\n"
            + _extract_async_function(text, "loadReplayStats") + "\n"
            "(async()=>{\n"
            "  await loadReplayStats();\n"
            "  console.log('hidden:'+fetchCalls+':'+"
            "JSON.stringify(SETUP_STATE.replayCache));\n"
            "  visible=true;\n"
            "  await loadReplayStats();\n"
            "  console.log('visible:'+fetchCalls+':'+"
            "JSON.stringify(SETUP_STATE.replayCache));\n"
            "})();\n"
        )
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        # Hidden: no fetch, cache never touched.
        self.assertEqual(lines[0], "hidden:0:undefined")
        # Visible: one fetch, cache filled.
        self.assertEqual(lines[1], 'visible:1:{"STRAT":7}')


if __name__ == "__main__":
    unittest.main()
