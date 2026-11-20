"""Round 74 (Foundations + One Look) regression tests.

Feature-named on purpose: the audit found 106 of 139 test files named
after a version/round. New coverage goes in feature files like this one.

Covers:
- single version source (_version.py) with no stale literals anywhere,
- pinned requirements (no open floors),
- shared design tokens inlined identically into every HTML view,
- dashboard parity: viewport, heading/landmarks, labelled canvases,
  no sub-11px canvas text left in the legacy dashboard.
"""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
APPLICATION = ENGINE.parent
ROOT = APPLICATION.parent
sys.path.insert(0, str(ENGINE))

import _version  # noqa: E402

VIEWS = [
    ENGINE / "workspace.html",
    ENGINE / "dashboard.html",
    ENGINE / "market_terminal.html",
    ENGINE / "radar.html",
    ENGINE / "backtest.html",
    APPLICATION / "trade_setup.html",
]


class VersionSourceTests(unittest.TestCase):
    def test_server_reports_the_single_source_version(self):
        import server

        self.assertEqual(server.APP_VERSION, _version.__version__)

    def test_audit_log_default_rule_version_matches_source(self):
        from audit_log import AuditLogger

        with tempfile.TemporaryDirectory() as td:
            logger = AuditLogger(Path(td) / "audit.jsonl")
            self.assertEqual(logger.rule_version, _version.RULE_VERSION)
            self.assertTrue(logger.rule_version.endswith(_version.__version__))

    def test_no_stale_version_literals_in_shipped_code(self):
        stale = []
        for path in list(ENGINE.rglob("*.py")) + list(ENGINE.rglob("*.html")) + list(APPLICATION.glob("*.py")):
            if "tests" in path.parts or path.name == "_version.py":
                continue  # _version.py documents the old drift in its docstring
            if "3.9.76" in path.read_text(encoding="utf-8", errors="ignore"):
                stale.append(path.name)
        self.assertEqual(stale, [], f"stale 3.9.76 literals remain in: {stale}")

    def test_html_version_labels_agree_with_source(self):
        backtest = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        dashboard = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn(f"v{_version.__version__}", backtest)
        self.assertIn(f"v{_version.__version__}", dashboard)

    def test_pyproject_version_agrees_with_source(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn(f'version = "{_version.__version__.removesuffix("-btc")}"', text)


class PinnedRequirementsTests(unittest.TestCase):
    def _requirement_lines(self, path):
        lines = []
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and not line.startswith("-r"):
                lines.append(line)
        return lines

    def test_engine_requirements_are_pinned(self):
        lines = self._requirement_lines(ENGINE / "requirements.txt")
        self.assertGreaterEqual(len(lines), 7)
        for line in lines:
            self.assertIn("==", line, f"unpinned requirement: {line}")
            self.assertNotIn(">=", line, f"open floor remains: {line}")

    def test_desktop_requirements_are_pinned(self):
        lines = self._requirement_lines(APPLICATION / "requirements-desktop.txt")
        self.assertTrue(any(line.startswith("pywebview==") for line in lines))


class SharedDesignTokenTests(unittest.TestCase):
    def test_shared_css_exists_and_defines_the_converged_palette(self):
        css = (ENGINE / "shared.css").read_text(encoding="utf-8")
        for token in ("--bg:#0e141c", "--panel:#17222e", "--text:#edf2f8",
                      "--muted:#b3c2d2", "--blue:#8ac0ff", "--green:#88ddba",
                      "--red:#ff939c", "--amber:#ffca79"):
            self.assertIn(token, css)

    def test_every_view_carries_the_exact_shared_tokens(self):
        css = (ENGINE / "shared.css").read_text(encoding="utf-8").strip()
        for view in VIEWS:
            text = view.read_text(encoding="utf-8")
            self.assertIn("SHARED-DESIGN-TOKENS:BEGIN", text, view.name)
            self.assertIn(css, text, f"{view.name} is out of sync with shared.css")

    def test_trade_setup_uses_shared_variables(self):
        text = (APPLICATION / "trade_setup.html").read_text(encoding="utf-8")
        self.assertIn("var(--text)", text)
        self.assertIn("var(--panel)", text)


class DashboardParityTests(unittest.TestCase):
    def setUp(self):
        self.dashboard = (ENGINE / "dashboard.html").read_text(encoding="utf-8")

    def test_viewport_present_in_dashboard_and_backtest(self):
        self.assertIn('name="viewport"', self.dashboard)
        backtest = (ENGINE / "backtest.html").read_text(encoding="utf-8")
        self.assertIn('name="viewport"', backtest)

    def test_dashboard_has_heading_and_landmark(self):
        self.assertIn("<h1", self.dashboard)
        self.assertIn('role="main"', self.dashboard)

    def test_dashboard_canvases_are_labelled(self):
        for canvas_id in ("cc", "bt-eq-canvas", "bt-mc-canvas"):
            match = re.search(rf'<canvas id="{canvas_id}"[^>]*>', self.dashboard)
            self.assertIsNotNone(match, canvas_id)
            self.assertIn('role="img"', match.group(0))
            self.assertIn("aria-label=", match.group(0))

    def test_no_sub_11px_canvas_text_remains_in_dashboard(self):
        self.assertNotIn("7px JetBrains Mono", self.dashboard)
        self.assertNotIn("8px JetBrains Mono", self.dashboard)
        self.assertNotIn("size: 8", self.dashboard)


if __name__ == "__main__":
    unittest.main()
