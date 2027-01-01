"""Round 75, Steps 0-1 regression tests.

Step 0 (land & patch): security pin bump, bootstrap version check, ruff
cleanup gate, CI made real. Step 1 (cheap server wins): page-byte caching,
CSP report-only, standalone GET auth, public_data executor reuse, dead
dashboard.py removal, HTML version stamping in the release builder.
"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent
APP = ENGINE.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Step0PinsAndBootstrapTests(unittest.TestCase):
    def test_vulnerable_pins_are_gone(self):
        text = (ENGINE / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("Flask==3.1.3", text)
        self.assertIn("flask-cors==6.1.0", text)  # Round 127 bump
        self.assertNotIn("Flask==3.0.3", text)
        self.assertNotIn("flask-cors==5.0.0", text)

    def test_bootstrap_carries_a_version_check(self):
        source = (APP / "bootstrap.py").read_text(encoding="utf-8")
        self.assertIn("_VERSION_CHECK", source)
        self.assertIn("importlib.metadata", source)
        self.assertIn("md.version", source)

    def test_version_check_accepts_matching_and_rejects_drift(self):
        import importlib.metadata as md
        bootstrap = _load("bootstrap_r75", APP / "bootstrap.py")
        pip_version = md.version("pip")
        with tempfile.TemporaryDirectory() as td:
            sub = Path(td) / "sub.txt"
            sub.write_text(f"pip=={pip_version}\n", encoding="utf-8")
            main = Path(td) / "main.txt"
            main.write_text("-r sub.txt\n", encoding="utf-8")
            ok = subprocess.run([sys.executable, "-c", bootstrap._VERSION_CHECK, str(main)])
            self.assertEqual(ok.returncode, 0)
            sub.write_text("pip==0.0.0\n", encoding="utf-8")
            drift = subprocess.run([sys.executable, "-c", bootstrap._VERSION_CHECK, str(main)])
            self.assertEqual(drift.returncode, 1)


class Step0CiAndLintTests(unittest.TestCase):
    def test_ci_gates_are_real(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertNotIn("|| true", ci)
        self.assertIn("ruff check", ci)
        self.assertIn("sync_design_tokens.py --check", ci)

    def test_gitignore_covers_release_output(self):
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("dist/", lines)
        self.assertIn("*.zip", lines)

    def test_cleaned_lint_classes_stay_clean(self):
        ruff = Path(sys.executable).parent / "ruff"
        if not ruff.exists():
            self.skipTest("ruff not installed in this environment (CI installs it)")
        result = subprocess.run(
            [str(ruff), "check", "--select", "E9,F401,F541", str(APP)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class Step1ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.server = server

    def test_page_cache_serves_and_invalidates(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "page.html"
            path.write_text("one", encoding="utf-8")
            self.assertEqual(self.server._read_text_cached(path), "one")
            self.assertEqual(self.server._read_text_cached(path), "one")
            path.write_text("two!", encoding="utf-8")
            self.assertEqual(self.server._read_text_cached(path), "two!")

    def test_page_cache_missing_file_raises_oserror(self):
        with self.assertRaises(OSError):
            self.server._read_text_cached(Path(tempfile.gettempdir()) / "no-such-page-r75.html")

    def test_html_responses_carry_csp_report_only(self):
        with self.server.app.test_client() as client:
            response = client.get("/")
        self.assertEqual(response.status_code, 200)
        policy = response.headers.get("Content-Security-Policy-Report-Only", "")
        self.assertIn("default-src 'self'", policy)
        self.assertIn("object-src 'none'", policy)
        self.assertIsNone(response.headers.get("Content-Security-Policy"))

    def test_remote_api_read_requires_token_loopback_does_not(self):
        with self.server.app.test_client() as client:
            remote = client.get("/api/db/signals", environ_base={"REMOTE_ADDR": "192.168.1.50"})
            self.assertEqual(remote.status_code, 401)
            loopback = client.get("/api/db/signals", environ_base={"REMOTE_ADDR": "127.0.0.1"})
            self.assertNotEqual(loopback.status_code, 401)

    def test_remote_page_read_is_not_blocked(self):
        # Round 75 contract (superseded by Round 77 Bundle 2): only
        # /api/* reads were gated and pages stayed reachable. Round 77
        # closed that inconsistency (audit A18) — remote page reads now
        # fail closed exactly like API reads.
        with self.server.app.test_client() as client:
            page = client.get("/", environ_base={"REMOTE_ADDR": "192.168.1.50"})
        self.assertEqual(page.status_code, 401)


class Step1PublicDataTests(unittest.TestCase):
    def test_hub_reuses_one_executor_until_stop(self):
        from public_data import PublicDataHub, Provider
        with tempfile.TemporaryDirectory() as td:
            hub = PublicDataHub(True, 0.1, Path(td) / "c.json", Path(td) / "h.jsonl",
                                providers=[Provider("a", lambda t: {"kind": "spot", "price": 1}, 60)])
            first = hub._pool()
            self.assertIs(first, hub._pool())
            hub.refresh_once()
            self.assertIs(first, hub._pool())
            hub.stop()
            self.assertIsNone(hub._executor)


class Step1HygieneTests(unittest.TestCase):
    def test_dead_dashboard_module_removed(self):
        self.assertFalse((ENGINE / "dashboard.py").exists(),
                         "dashboard.py had no production or test importer; it returns via git history if ever needed")

    def test_no_html_references_unreleased_versions(self):
        builder = _load("build_release_r75", ROOT / "scripts" / "build_release.py")
        builder.check_html_versions("3.9.102-btc")  # must not raise
        with self.assertRaises(SystemExit):
            builder.check_html_versions("3.9.100-btc")

    def test_release_label_is_not_hardcoded_to_round74(self):
        source = (ROOT / "scripts" / "build_release.py").read_text(encoding="utf-8")
        self.assertIn("--label", source)
        self.assertNotIn("BTCUSD_Desktop_Round74_", source)


if __name__ == "__main__":
    unittest.main()
