"""Round 77 Bundle 6 (Platform & verification) regression tests.

Pins: the modernised dependency set, the CI parity/coverage/SHA-pin
contract, byte-reproducible release ZIPs, and the shared Node harness
mechanics the page suites now build on.
"""
from __future__ import annotations

import hashlib
import importlib.util
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE / "tests"))


def _builder():
    spec = importlib.util.spec_from_file_location(
        "build_release_r77", ROOT / "scripts" / "build_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PinTests(unittest.TestCase):
    def test_modernised_pins(self):
        req = (ENGINE / "requirements.txt").read_text(encoding="utf-8")
        for pin in ("pandas==3.1.2", "numpy==2.5.5", "scipy==1.18.1",
                    "Flask==3.1.3", "flask-cors==6.0.5"):
            self.assertIn(pin, req)
        self.assertNotIn("pandas==2.2.3", req)

    def test_coverage_is_a_dev_dependency(self):
        dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
        self.assertIn("coverage==7.18.0", dev)


class CiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    def test_read_only_permissions_and_sha_pins(self):
        self.assertIn("permissions:\n  contents: read", self.ci)
        self.assertIn("actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683", self.ci)
        self.assertIn("actions/setup-python@8d9ed9ac5c53483de85588cdf95a591a75ab9f55", self.ci)
        self.assertNotIn("actions/checkout@v4", self.ci)
        self.assertNotIn("actions/setup-python@v5", self.ci)

    def test_gate_parity_and_coverage_floor(self):
        self.assertEqual(self.ci.count("ruff check --select E9,F"), 2)
        self.assertEqual(self.ci.count("sync_design_tokens.py --check"), 2)
        self.assertEqual(self.ci.count("check_js_syntax.py"), 2)
        self.assertEqual(self.ci.count("pip-audit -r"), 2)
        self.assertIn("coverage report --fail-under=75", self.ci)
        self.assertIn("requirements-desktop.txt --desc", self.ci)


class ReproducibleZipTests(unittest.TestCase):
    def test_two_builds_are_byte_identical(self):
        builder = _builder()
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            zip_a = builder.build_zip("3.9.102-btc", Path(a), "TestBuild")
            zip_b = builder.build_zip("3.9.102-btc", Path(b), "TestBuild")
            self.assertEqual(zip_a.read_bytes(), zip_b.read_bytes())
            with zipfile.ZipFile(zip_a) as zf:
                dates = {info.date_time for info in zf.infolist()}
            self.assertEqual(dates, {(1980, 1, 1, 0, 0, 0)})
            sidecar = Path(a) / (zip_a.name + ".sha256")
            self.assertTrue(sidecar.exists())
            digest = hashlib.sha256(zip_a.read_bytes()).hexdigest()
            self.assertIn(digest, sidecar.read_text(encoding="utf-8"))


class NodeHarnessTests(unittest.TestCase):
    def test_extract_function_shapes(self):
        from node_harness import extract_function

        text = ("function one(v){ return v >= 1 ? 'a' : 'b'; }\n"
                "function two(){\n  if (x) { y(); }\n  return 1;\n}\n")
        self.assertEqual(extract_function(text, "one"),
                         "function one(v){ return v >= 1 ? 'a' : 'b'; }")
        self.assertIn("if (x) { y(); }", extract_function(text, "two"))


if __name__ == "__main__":
    unittest.main()
