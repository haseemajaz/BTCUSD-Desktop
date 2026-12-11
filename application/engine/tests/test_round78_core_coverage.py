"""Round 78 Bundle 2 (continued): coverage-floor machinery + the two
formerly-0% diagnostic scripts.

The floors script is tested against synthetic coverage data (below
floor fails, at/above passes, missing file fails), the CI wiring is
pinned, and diagnose_mt5_history / public_data_check are import-
smoke-tested: both are standalone diagnostics whose only automated
risk is import-time breakage, and they sat at 0% because nothing
imported them.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent
sys.path.insert(0, str(ENGINE))


def _floors_module():
    spec = importlib.util.spec_from_file_location(
        "check_coverage_floors", ROOT / "scripts" / "check_coverage_floors.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _data(**pcts):
    return {"files": {f"application/engine/{name}": {
        "summary": {"percent_covered": pct}} for name, pct in pcts.items()}}


class FloorsScriptTests(unittest.TestCase):
    def test_below_floor_fails(self):
        mod = _floors_module()
        data = _data(**{"patterns.py": 42.0, "scanner.py": 90.0,
                        "mtf_engine.py": 90.0, "playbook_strategies.py": 90.0,
                        "server.py": 90.0,
                        # Round 81: backtest.py joined FLOORS; a missing
                        # entry is itself a violation, so the fixture
                        # supplies it at a passing value.
                        "backtest.py": 96.0,
                        # Round 82: alerts.py and asian_studies.py
                        # joined FLOORS the same way.
                        "alerts.py": 90.0, "asian_studies.py": 90.0,
                        "trade_radar.py": 90.0,
                        # Round 91: webhook_alerts.py and
                        # journal_insights.py joined FLOORS.
                        "webhook_alerts.py": 90.0,
                        "journal_insights.py": 90.0,
                        # Round 93: alert_visibility.py and
                        # backtest_history.py joined FLOORS.
                        "alert_visibility.py": 90.0,
                        "backtest_history.py": 90.0})
        bad = mod.violations(data)
        self.assertEqual(len(bad), 1)
        self.assertIn("patterns.py", bad[0])

    def test_at_floor_passes_and_missing_fails(self):
        mod = _floors_module()
        data = _data(**{name: floor for name, floor in mod.FLOORS.items()})
        self.assertEqual(mod.violations(data), [])
        self.assertTrue(mod.violations(_data(**{"patterns.py": 99.0})))

    def test_ci_runs_the_floors(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("check_coverage_floors.py", ci)
        self.assertIn("coverage json", ci)


class DiagnosticScriptSmokeTests(unittest.TestCase):
    def test_diagnose_mt5_history_imports(self):
        import diagnose_mt5_history

        self.assertTrue(callable(diagnose_mt5_history.main))

    def test_public_data_check_imports(self):
        import public_data_check

        self.assertTrue(callable(public_data_check.main))


if __name__ == "__main__":
    unittest.main()
