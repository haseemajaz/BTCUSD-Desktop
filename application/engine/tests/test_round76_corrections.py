"""Round 76 corrections-pack regression tests.

Covers: THIRD-PARTY-NOTICES vs pins + README round builder checks, the
_build.py runtime stamp, the PublicDataHub stop/pool lifecycle race,
integrity coverage for the paper DB and the DEMO execution journal, MT5
log redaction, session-log rotation, the JS syntax gate, and the
validate_filter.py retirement.
"""
import importlib.util
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
ROOT = ENGINE.parent.parent
sys.path.insert(0, str(ENGINE))

from public_data import Provider, PublicDataHub  # noqa: E402
import integrity_check  # noqa: E402


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_release", ROOT / "scripts" / "build_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestBuilderChecks(unittest.TestCase):
    def test_notices_agree_with_pins(self):
        _load_builder().check_notices_agree()  # raises SystemExit on drift

    def test_readme_round_matches_label(self):
        builder = _load_builder()
        builder.check_readme_round("Round101")  # Round 101 packaging
        with self.assertRaises(SystemExit):
            builder.check_readme_round("Round100")

    def test_build_stamp_written_before_manifest(self):
        builder = _load_builder()
        with tempfile.TemporaryDirectory() as td:
            builder.ENGINE = Path(td)
            builder.write_build_stamp("Round76")
            text = (Path(td) / "_build.py").read_text(encoding="utf-8")
        self.assertIn('BUILD_LABEL = "Round76"', text)


class TestBuildStampRuntime(unittest.TestCase):
    def test_stamp_is_a_nonempty_label(self):
        # "dev" in an unstamped tree, the round label after a release build —
        # either way it must exist and be a usable identifier.
        import _build
        self.assertIsInstance(_build.BUILD_LABEL, str)
        self.assertTrue(_build.BUILD_LABEL)

    def test_system_status_reports_build(self):
        import server
        with server.app.test_client() as client:
            payload = client.get("/api/system/status").get_json()
        self.assertEqual(payload["build"], server.BUILD_LABEL)


class TestHubLifecycle(unittest.TestCase):
    def _hub(self, td):
        return PublicDataHub(
            True, 0.1, Path(td) / "cache.json", Path(td) / "hist.jsonl",
            providers=[Provider("fake", lambda t: {"kind": "spot", "price": 100000}, 60)])

    def test_no_pool_resurrection_after_stop(self):
        import time
        with tempfile.TemporaryDirectory() as td:
            hub = self._hub(td)
            hub.start()
            hub.refresh_once()
            hub.stop()
            self.assertTrue(hub._stopped)
            self.assertIsNone(hub._pool())
            self.assertIsNone(hub._executor)
            # A scheduler that was blocked on the lifecycle lock during
            # stop() must not create a fresh pool afterwards.
            time.sleep(0.3)
            self.assertIsNone(hub._executor)
            # refresh_once keeps its contract: a snapshot, never a raise.
            snap = hub.refresh_once()
            self.assertIn("feeds", snap)

    def test_restart_after_stop_revives(self):
        with tempfile.TemporaryDirectory() as td:
            hub = self._hub(td)
            hub.start(); hub.stop()
            hub.start()
            try:
                self.assertFalse(hub._stopped)
                snap = hub.refresh_once()
                self.assertEqual(snap["feeds"]["fake"]["status"], "ONLINE")
            finally:
                hub.stop()

    def test_one_shot_refresh_before_start_still_works(self):
        with tempfile.TemporaryDirectory() as td:
            hub = self._hub(td)
            snap = hub.refresh_once()  # public_data_check.py relies on this
            self.assertEqual(snap["feeds"]["fake"]["status"], "ONLINE")
            hub.stop()


class TestIntegrityCoverage(unittest.TestCase):
    def test_paper_db_and_journal_are_checked(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            root = base / "application" / "engine"
            (root / "data").mkdir(parents=True)
            journal = base / ".runtime" / "trading" / "demo-execution.sqlite3"
            journal.parent.mkdir(parents=True)
            conn = sqlite3.connect(journal); conn.execute("CREATE TABLE t (x)"); conn.close()
            (root / "data" / "paper-auto.sqlite3").write_bytes(b"not a database")
            result = integrity_check.run_all(root)
            self.assertIn("paper_database", result["checks"])
            self.assertIn("execution_journal", result["checks"])
            self.assertFalse(result["checks"]["paper_database"]["ok"])
            self.assertTrue(result["checks"]["execution_journal"]["ok"])

    def test_absent_stores_are_skips_not_failures(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "application" / "engine"
            (root / "data").mkdir(parents=True)
            result = integrity_check.run_all(root)
            self.assertTrue(result["checks"]["paper_database"].get("skipped"))
            self.assertTrue(result["checks"]["execution_journal"].get("skipped"))


class TestRedactionAndLogs(unittest.TestCase):
    def test_mt5_feed_never_prints_account_identifiers(self):
        source = (ENGINE / "mt5_feed.py").read_text(encoding="utf-8")
        self.assertNotIn("acct.login", source)
        self.assertNotIn("acct.balance", source)
        self.assertNotIn("acct.server", source)
        self.assertIn("Account : connected", source)

    def test_session_log_rotates_before_truncation(self):
        source = (ENGINE.parent / "desktop_app.py").read_text(encoding="utf-8")
        self.assertIn("session.1.log", source)
        rotate_at = source.index("session.1.log")
        open_at = source.index("(logs/'session.log').open('w'")
        self.assertLess(rotate_at, open_at)


class TestJsGateAndRetirement(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_js_syntax_gate_passes(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check_js_syntax.py")],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("JS syntax OK", result.stdout)

    def test_validate_filter_retired(self):
        self.assertFalse((ENGINE / "validate_filter.py").exists())


if __name__ == "__main__":
    unittest.main()
