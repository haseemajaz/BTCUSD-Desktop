"""Round 84 Bundle 6: bootstrap.py tests.

Baseline (Round 83 extraction): bootstrap.py 26.3% — the one-runner
setup tool was effectively untested. Two surfaces:

- _VERSION_CHECK is a self-contained program string: it is executed
  with the real interpreter against temp requirements files (matching
  pin -> exit 0, drifted or missing pin -> exit 1, -r includes
  followed).
- main() runs behind fakes for everything platform-bound: os.name /
  architecture report a 64-bit Windows host, desktop_app's
  SingleInstance comes from a stub module, subprocess and venv are
  recording fakes, and the venv lives in a temp dir. No real venv is
  created, nothing is installed, nothing launches.
"""
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import patch

APP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(APP))
import bootstrap


class VersionCheckProgramTests(unittest.TestCase):
    def run_check(self, requirements_text, extra=None):
        with tempfile.TemporaryDirectory() as td:
            req = Path(td) / "requirements.txt"
            req.write_text(requirements_text)
            if extra:
                for name, text in extra.items():
                    (Path(td) / name).write_text(text)
            return subprocess.run(
                [sys.executable, "-c", bootstrap._VERSION_CHECK, str(req)],
                capture_output=True, timeout=60).returncode

    def test_matching_pin_passes(self):
        import flask
        self.assertEqual(
            self.run_check(f"flask=={flask.__version__}\n"), 0)

    def test_drifted_and_missing_pins_fail(self):
        self.assertEqual(self.run_check("flask==0.0.1\n"), 1)
        self.assertEqual(
            self.run_check("definitely-not-installed-pkg==1.0\n"), 1)

    def test_include_files_are_followed(self):
        import flask
        code = self.run_check(
            "-r pins.txt\n", {"pins.txt": f"flask=={flask.__version__}\n"})
        self.assertEqual(code, 0)
        code = self.run_check(
            "-r pins.txt\n", {"pins.txt": "flask==0.0.1\n"})
        self.assertEqual(code, 1)


class FakeBuilder:
    def __init__(self, **kwargs):
        pass

    def create(self, env_dir):
        # env_dir arrives as a Path; do not rebuild it with Path(...)
        # while os.name is patched to "nt" (pathlib would pick
        # WindowsPath and refuse on this host).
        scripts = env_dir / "Scripts"
        scripts.mkdir(parents=True, exist_ok=True)
        (scripts / "python.exe").touch()
        (scripts / "pythonw.exe").touch()


class MainHarness:
    """Context manager wiring every fake main() needs."""

    def __init__(self, *, answer="y", import_check_rc=0, verify_rc=0,
                 preexisting=True, pythonw=True):
        self.answer = answer
        self.import_check_rc = import_check_rc
        self.verify_rc = verify_rc
        self.preexisting = preexisting
        self.pythonw = pythonw
        self.runs = []
        self.popen = NS(poll=lambda: None, returncode=None)

    def __enter__(self):
        td = tempfile.TemporaryDirectory()
        self.td = td
        root = Path(td.name)
        self.venv = root / "venv"
        if self.preexisting:
            scripts = self.venv / "Scripts"
            scripts.mkdir(parents=True)
            (scripts / "python.exe").touch()
            if self.pythonw:
                (scripts / "pythonw.exe").touch()
        self.runtime = root / "runtime"

        @contextmanager
        def single_instance(path):
            yield

        desktop = ModuleType("desktop_app")
        desktop.SingleInstance = single_instance

        def fake_run(cmd, **kwargs):
            self.runs.append(cmd)
            joined = " ".join(str(c) for c in cmd)
            if "import flask, flask_cors, numpy" in joined:
                return NS(returncode=self.import_check_rc)
            if "_VERSION_CHECK" in joined or "importlib.metadata" in joined:
                return NS(returncode=self.verify_rc)
            return NS(returncode=0)

        def fake_popen(cmd, **kwargs):
            self.runs.append(cmd)
            return self.popen

        self.stack = [
            patch.object(bootstrap.os, "name", "nt"),
            patch.object(bootstrap.platform, "architecture",
                         return_value=("64bit", "WindowsPE")),
            patch.dict(sys.modules, {"desktop_app": desktop}),
            patch.object(bootstrap, "RUNTIME", self.runtime),
            patch.object(bootstrap, "VENV", self.venv),
            patch.object(bootstrap.subprocess, "run", fake_run),
            patch.object(bootstrap.subprocess, "Popen", fake_popen),
            # Windows-only constant, absent from Linux subprocess.
            patch.object(bootstrap.subprocess, "CREATE_NO_WINDOW", 0,
                         create=True),
            patch.object(bootstrap.venv, "EnvBuilder", FakeBuilder),
            patch.object(bootstrap.time, "sleep", lambda s: None),
            patch("builtins.input", return_value=self.answer),
        ]
        for p in self.stack:
            p.__enter__()
        return self

    def __exit__(self, *exc):
        for p in reversed(self.stack):
            p.__exit__(*exc)
        self.td.cleanup()
        return False


class MainTests(unittest.TestCase):
    def test_platform_gate_rejects_non_windows(self):
        with self.assertRaises(RuntimeError):
            bootstrap.main()  # this suite runs on Linux

    def test_existing_healthy_venv_launches_without_install(self):
        with MainHarness() as h:
            self.assertEqual(bootstrap.main(), 0)
            joined = [" ".join(str(c) for c in cmd) for cmd in h.runs]
            self.assertFalse(any("pip" in j for j in joined))
            self.assertTrue(any("desktop_app.py" in j for j in joined))

    def test_fresh_venv_is_created_after_consent(self):
        with MainHarness(preexisting=False) as h:
            self.assertEqual(bootstrap.main(), 0)
            joined = [" ".join(str(c) for c in cmd) for cmd in h.runs]
            self.assertTrue(any("pip" in j for j in joined))

    def test_declining_setup_cancels(self):
        with MainHarness(preexisting=False, answer="n"):
            with self.assertRaises(RuntimeError):
                bootstrap.main()

    def test_drifted_pins_trigger_install_offer(self):
        with MainHarness(verify_rc=1, answer="n"):
            with self.assertRaises(RuntimeError):
                bootstrap.main()
        with MainHarness(verify_rc=1, answer="y") as h:
            self.assertEqual(bootstrap.main(), 0)
            joined = [" ".join(str(c) for c in cmd) for cmd in h.runs]
            self.assertTrue(any("pip" in j for j in joined))

    def test_missing_pythonw_is_a_repair_error(self):
        with MainHarness(pythonw=False):
            with self.assertRaises(RuntimeError):
                bootstrap.main()


if __name__ == "__main__":
    unittest.main()
