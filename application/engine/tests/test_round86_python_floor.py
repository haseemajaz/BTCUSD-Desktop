"""Round 86 Bundle 1 guard: Python 3.12 is the floor, everywhere.

The Round 86 audit found the pinned numpy 2.5.5 / scipy 1.18.1 have
no CPython 3.11 wheels (PyPI caps 3.11 at numpy 2.4.6 / scipy
1.17.1), while the launcher, bootstrap, CI, pyproject and docs all
still accepted or promised 3.11 — a 3.11-only machine failed setup
with a pip resolution error. These tests pin the 3.12-only surface
together so a future edit cannot re-open one side of it, and drive
bootstrap's existing-venv interpreter probe both ways.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parents[1]
APP = ROOT / "application"
sys.path.insert(0, str(APP))
import bootstrap


class FloorSurfaceTests(unittest.TestCase):
    def test_launcher_is_312_only(self):
        bat = (ROOT / "RUN_BTCUSD.bat").read_text()
        self.assertIn("py -3.12", bat)
        self.assertNotIn("3.11", bat)
        self.assertIn("Python 3.12", bat)

    def test_bootstrap_gate_is_exactly_312(self):
        src = (APP / "bootstrap.py").read_text()
        self.assertIn("sys.version_info[:2] != (3, 12)", src)
        self.assertIn("'Use 64-bit Windows Python 3.12'", src)
        self.assertNotIn("(3,11)", src)
        self.assertNotIn("3.11 or 3.12", src)

    def test_ci_and_pyproject_floors(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        self.assertIn('python-version: ["3.12"]', ci)
        self.assertNotIn('"3.11"', ci)
        pyproject = (ROOT / "pyproject.toml").read_text()
        self.assertIn('requires-python = ">=3.12,<3.13"', pyproject)
        self.assertIn('target-version = "py312"', pyproject)

    def test_docs_promise_312_only(self):
        for doc in (ROOT / "README.md",
                    ROOT / "documentation" / "START_HERE.md"):
            text = doc.read_text()
            self.assertNotIn("3.11 or 3.12", text, doc.name)
            self.assertNotIn("3.12 or 3.11", text, doc.name)

    def test_acceptance_checklist_current_section_is_312_only(self):
        # Round 87: the live acceptance checklist escaped the Round 86
        # sweep. Its current Installation section must be 3.12-only;
        # the cumulative "continue prior rounds" addenda deeper in
        # the file describe earlier rounds' scope and are history.
        text = (ROOT / "documentation"
                / "LOCAL_DEMO_ACCEPTANCE.md").read_text()
        start = text.index("## Installation and app shell")
        end = text.index("\n## ", start)
        section = text[start:end]
        self.assertIn("Python 3.12 64-bit", section)
        self.assertNotIn("3.11 64-bit", section)
        self.assertNotIn("3.12/3.11", section)

    def test_requirements_header_names_the_reason(self):
        text = (ENGINE / "requirements.txt").read_text()
        self.assertIn("CPython 3.12", text)
        # The pins that force the floor stay pinned.
        self.assertIn("numpy==2.5.5", text)
        self.assertIn("scipy==1.18.1", text)


class VenvProbeTests(unittest.TestCase):
    def run_probe(self, returncode):
        fake = NS(returncode=returncode)
        with patch.object(bootstrap.subprocess, "run",
                          return_value=fake) as mocked:
            result = bootstrap.venv_interpreter_supported("python.exe")
        args = mocked.call_args.args[0]
        self.assertIn(bootstrap._VENV_VERSION_CHECK, args)
        return result

    def test_venv_on_312_is_supported(self):
        self.assertTrue(self.run_probe(0))

    def test_venv_on_other_version_is_rejected(self):
        self.assertFalse(self.run_probe(3))

    def test_probe_program_checks_exactly_312(self):
        self.assertIn("sys.version_info[:2] == (3, 12)",
                      bootstrap._VENV_VERSION_CHECK)


if __name__ == "__main__":
    unittest.main()
