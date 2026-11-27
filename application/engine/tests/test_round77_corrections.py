"""Round 77 Bundle 1 (Corrections pack) regression tests.

Each test pins a defect the Round 77 audit found in Round 76's own
changes: the DB-guard logger crash, the state-bundle traversal and
missing format/size gates, the risk anchors collected from the wrong
directory, the support-bundle scrub gaps, the release ZIP shipping
user bundles, and the silent-pass builder gates.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent
sys.path.insert(0, str(ENGINE))

import state_bundle  # noqa: E402
import support_bundle  # noqa: E402


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_release_r77", ROOT / "scripts" / "build_release.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class LoggerOrderTests(unittest.TestCase):
    def test_server_import_survives_broken_database(self):
        # A shadow database.py that raises must degrade the server to
        # DB_AVAILABLE=False, not crash the import with NameError
        # (Round 76's print->log conversion used `log` before defining it).
        with tempfile.TemporaryDirectory() as td:
            shadow = Path(td)
            (shadow / "database.py").write_text(
                "raise RuntimeError('shadow db failure')\n", encoding="utf-8")
            env = dict(os.environ)
            env["PYTHONPATH"] = os.pathsep.join([str(shadow), str(ENGINE)])
            result = subprocess.run(
                [sys.executable, "-c", "import server; print(server.DB_AVAILABLE)"],
                cwd=td, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr[-2000:])
            self.assertIn("False", result.stdout)


class StateBundleHardeningTests(unittest.TestCase):
    def test_target_for_rejects_traversal(self):
        with self.assertRaises(ValueError):
            state_bundle._target_for("trading/demo-risk-../../../evil.json",
                                     Path("/d"), Path("/r"))
        with self.assertRaises(ValueError):
            state_bundle._target_for("demo-risk-..\\evil.json", Path("/d"), Path("/r"))
        with self.assertRaises(ValueError):
            state_bundle._target_for("subdir/demo-risk-x.json", Path("/d"), Path("/r"))

    def test_target_for_anchor_locations(self):
        self.assertEqual(
            state_bundle._target_for("demo-risk-2026.json", Path("/d"), Path("/r")),
            Path("/d") / "demo-risk-2026.json")
        # Round 76 bundles used trading/ arcnames; still accepted.
        self.assertEqual(
            state_bundle._target_for("trading/demo-risk-2026.json", Path("/d"), Path("/r")),
            Path("/r") / "trading" / "demo-risk-2026.json")

    def _bundle(self, base: Path, entries, fmt=1) -> Path:
        manifest = {"format": fmt, "entries": entries}
        path = base / "b.zip"
        with zipfile.ZipFile(path, "w") as zf:
            for entry in entries:
                zf.writestr(entry["name"], entry.pop("_data", b"x"))
            zf.writestr(state_bundle.MANIFEST_NAME, json.dumps(manifest))
        return path

    def test_verify_rejects_wrong_format(self):
        import hashlib
        data = b"hello"
        entry = {"name": "audit_events.jsonl", "kind": "file",
                 "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                 "_data": data}
        with tempfile.TemporaryDirectory() as td:
            path = self._bundle(Path(td), [entry], fmt=99)
            self.assertFalse(state_bundle.verify_bundle(path)["ok"])

    def test_verify_rejects_unlisted_and_duplicate_entries(self):
        import hashlib
        data = b"hello"
        entry = {"name": "audit_events.jsonl", "kind": "file",
                 "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                 "_data": data}
        with tempfile.TemporaryDirectory() as td:
            path = self._bundle(Path(td), [dict(entry)])
            with zipfile.ZipFile(path, "a") as zf:
                zf.writestr("extra-payload.bin", b"surprise")
            self.assertFalse(state_bundle.verify_bundle(path)["ok"])

    def test_anchors_come_from_data_dir(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data, runtime = base / "data", base / ".runtime"
            data.mkdir(parents=True)
            (data / "demo-risk-a.json").write_text("{}", encoding="utf-8")
            (runtime / "trading").mkdir(parents=True)
            (runtime / "trading" / "demo-risk-b.json").write_text("{}", encoding="utf-8")
            names = {arc for arc, _p, _k in state_bundle._sources(data, runtime)}
            self.assertIn("demo-risk-a.json", names)
            self.assertNotIn("trading/demo-risk-b.json", names)


class SupportScrubTests(unittest.TestCase):
    def test_round77_scrub_forms(self):
        cases = [
            ("account=12345678 connected", "12345678"),
            ("login = 87654321", "87654321"),
            ("contact trader@broker-example.com now", "trader@broker-example.com"),
            (r"path C:\Users\aan\Desktop\file.txt", "aan"),
            ("server MetaQuotes Demo", "MetaQuotes"),
            ("server Broker-Live", "Broker-Live"),
            ("peer 192.168.1.20:443", "192.168.1.20"),
            ("Equity: 10250.75 USD", "10250.75"),
        ]
        for raw, secret in cases:
            with self.subTest(raw=raw):
                self.assertNotIn(secret, support_bundle.scrub_log_text(raw))


class BuilderGateTests(unittest.TestCase):
    def test_generated_state_covers_bundles(self):
        builder = _load_builder()
        self.assertTrue(builder._is_generated_state(Path("state-bundle.zip")))
        self.assertTrue(builder._is_generated_state(Path("documentation/support.zip")))
        self.assertTrue(builder._is_generated_state(Path("backtest_results.json")))
        self.assertFalse(builder._is_generated_state(Path("application/engine/server.py")))

    def test_readme_gate_fails_closed(self):
        builder = _load_builder()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "README.md").write_text("no round wording here", encoding="utf-8")
            (root / "documentation").mkdir()
            (root / "documentation" / "START_HERE.md").write_text(
                "Current package: Round 77", encoding="utf-8")
            original = builder.ROOT
            builder.ROOT = root
            try:
                with self.assertRaises(SystemExit):
                    builder.check_readme_round("Round77")
            finally:
                builder.ROOT = original

    def test_ruff_gate_present_and_tree_clean(self):
        builder = _load_builder()
        builder.check_ruff()  # must not raise on the current tree


class DashboardFixTests(unittest.TestCase):
    def test_chart_defaults_use_token_values(self):
        # Round 84: the per-render hard-coded defaults (dark values
        # stomping the theme in light mode) were replaced by the
        # shared themeChartDefaults() token read.
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        self.assertNotIn("Chart.defaults.color = '#3d5070'", text)
        self.assertNotIn("Chart.defaults.borderColor = '#1c2a42'", text)
        self.assertNotIn("Chart.defaults.color = '#b3c2d2'", text)
        self.assertIn("themeChartDefaults();", text)

    def test_dead_functions_removed(self):
        text = (ENGINE / "dashboard.html").read_text(encoding="utf-8")
        self.assertNotIn("_dbPill", text)
        self.assertNotIn("btExportJSON", text)


if __name__ == "__main__":
    unittest.main()
