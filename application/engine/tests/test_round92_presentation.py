"""Round 92 Bundle D: session clock, preview graphic, tool pins."""
import json
import re
import unittest
from pathlib import Path

from node_harness import extract_function, run_node

ROOT = Path(__file__).resolve().parents[3]
ENGINE = Path(__file__).resolve().parent.parent


class SessionClockTests(unittest.TestCase):
    def states(self, hours):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        windows = re.search(r"const SESSION_WINDOWS = \[.*?\];", text, re.S)
        self.assertIsNotNone(windows)
        script = (windows.group(0) + "\n"
                  + extract_function(text, "sessionClockState") + "\n"
                  + "console.log(JSON.stringify(["
                  + ",".join(f"sessionClockState({h * 3600})" for h in hours)
                  + "]));")
        result = run_node(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_active_windows_match_signal_filter_killzones(self):
        # signal_filter.KILLZONES: Asian 00-02, London 07-09, NY 12-14 UTC.
        states = self.states([0.5, 8, 13])
        self.assertEqual([s["short"] for s in states], ["ASIA", "LON", "NY"])
        self.assertTrue(all(s["active"] for s in states))
        self.assertEqual(states[1]["secondsLeft"], 3600)

    def test_next_window_and_wraparound(self):
        states = self.states([3, 10, 15, 23])
        self.assertEqual([(s["short"], s["secondsUntil"] // 3600)
                          for s in states],
                         [("LON", 4), ("NY", 2), ("ASIA", 9), ("ASIA", 1)])
        self.assertTrue(all(not s["active"] for s in states))

    def test_boundaries(self):
        states = self.states([2, 7, 9, 12, 14])
        self.assertEqual([s["active"] for s in states],
                         [False, True, False, True, False])


class PresentationTests(unittest.TestCase):
    def test_readme_preview_is_labelled_illustration(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("documentation/dashboard-preview.png", readme)
        self.assertIn("not a screenshot", readme)
        preview = ROOT / "documentation" / "dashboard-preview.png"
        self.assertTrue(preview.is_file())
        self.assertEqual(preview.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_tool_pins_bumped_everywhere(self):
        for name in ("requirements-dev.txt", ".github/workflows/ci.yml"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("ruff==0.17.7", text, name)
            self.assertIn("coverage==7.18.0", text, name)
            self.assertNotIn("ruff==0.17.6", text, name)
            self.assertNotIn("coverage==7.17.4", text, name)
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertEqual(ci.count("ruff check --select E9,F"), 2)


if __name__ == "__main__":
    unittest.main()
