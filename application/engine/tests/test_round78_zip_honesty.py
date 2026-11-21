"""Round 78 Bundle 1 regression tests.

Pins the Round 78 audit's P1: the release pipeline (not just
build_zip in isolation) must be reproducible — the builder runs ruff
immediately before zipping, and the Round 77 ZIP shipped the
resulting .ruff_cache, so three consecutive builds produced three
different hashes. Also pins the browser-fixture gate shape and the
CSP report junk filter.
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


def _builder():
    spec = importlib.util.spec_from_file_location(
        "build_release_r78", ROOT / "scripts" / "build_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ArtifactExclusionTests(unittest.TestCase):
    def test_audit_zip_rejects_tool_artifacts(self):
        builder = _builder()
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.zip"
            with zipfile.ZipFile(bad, "w") as zf:
                zf.writestr(".ruff_cache/0.17.6/probe", "x")
            with self.assertRaises(SystemExit):
                builder.audit_zip(bad)
            good = Path(td) / "good.zip"
            with zipfile.ZipFile(good, "w") as zf:
                zf.writestr("application/engine/server.py", "x")
            builder.audit_zip(good)  # must not raise

    def test_pipeline_build_is_reproducible_despite_ruff_cache(self):
        builder = _builder()
        cache_dir = ROOT / ".ruff_cache"
        created_dir = not cache_dir.exists()
        cache_dir.mkdir(exist_ok=True)
        probe = cache_dir / "round78_probe"
        try:
            probe.write_bytes(b"cache-content-A")
            with tempfile.TemporaryDirectory() as a, \
                    tempfile.TemporaryDirectory() as b:
                zip_a = builder.build_zip("3.9.102-btc", Path(a), "Probe")
                probe.write_bytes(b"cache-content-B-different-bytes")
                zip_b = builder.build_zip("3.9.102-btc", Path(b), "Probe")
                self.assertEqual(
                    hashlib.sha256(zip_a.read_bytes()).hexdigest(),
                    hashlib.sha256(zip_b.read_bytes()).hexdigest())
                with zipfile.ZipFile(zip_a) as zf:
                    self.assertFalse(any(
                        n.startswith(".ruff_cache") for n in zf.namelist()))
        finally:
            probe.unlink(missing_ok=True)
            if created_dir:
                cache_dir.rmdir()


class FixtureShapeTests(unittest.TestCase):
    def test_browser_fixture_models_current_gate(self):
        text = (ENGINE / "tests" / "browser_v3_9_92.cjs").read_text(
            encoding="utf-8")
        self.assertIn("quote_age_seconds:0", text)


class CspJunkFilterTests(unittest.TestCase):
    def test_junk_reports_are_not_counted(self):
        import server

        client = server.app.test_client()
        try:
            client.set_cookie("btcusd_desktop", "x", domain="127.0.0.1")
        except TypeError:
            pass
        before = client.get("/api/system/status").get_json()["csp_reports"]["count"]
        resp = client.post("/csp-report", json=[{"unrelated": "junk"},
                                                 {"also": "junk"}])
        self.assertEqual(resp.status_code, 204)
        after = client.get("/api/system/status").get_json()["csp_reports"]["count"]
        self.assertEqual(after, before)
        resp = client.post("/csp-report", json=[{
            "csp-report": {"violated-directive": "script-src 'self'",
                           "blocked-uri": "inline"}}])
        self.assertEqual(resp.status_code, 204)
        final = client.get("/api/system/status").get_json()["csp_reports"]["count"]
        self.assertEqual(final, before + 1)


if __name__ == "__main__":
    unittest.main()
