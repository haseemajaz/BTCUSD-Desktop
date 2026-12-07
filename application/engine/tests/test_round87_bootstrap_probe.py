"""Round 87: bootstrap's probe-integration branch, driven end to end.

Round 86 unit-tested venv_interpreter_supported both ways and the
Round 84 battery drives main()'s healthy paths, but no test drove
main() itself into the new repair-message branch: an existing venv
whose interpreter fails the 3.12 probe. This harness reuses the
Round 84 fake pattern with the probe programmed to fail.
"""
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import patch

ENGINE = Path(__file__).resolve().parent.parent
APP = ENGINE.parent
sys.path.insert(0, str(APP))
import bootstrap


class ProbeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        root = Path(self.td.name)
        self.runtime = root / ".runtime"
        self.venv = self.runtime / "venv"
        scripts = self.venv / "Scripts"
        scripts.mkdir(parents=True)
        (scripts / "python.exe").touch()
        (scripts / "pythonw.exe").touch()
        (self.runtime / "logs").mkdir()

    def run_main(self, probe_rc):
        @contextmanager
        def single_instance(path):
            yield

        desktop = ModuleType("desktop_app")
        desktop.SingleInstance = single_instance

        def fake_run(cmd, **kwargs):
            joined = " ".join(str(c) for c in cmd)
            if bootstrap._VENV_VERSION_CHECK in joined:
                return NS(returncode=probe_rc)
            return NS(returncode=0)

        patches = [
            patch.object(bootstrap.os, "name", "nt"),
            patch.object(bootstrap.platform, "architecture",
                         return_value=("64bit", "WindowsPE")),
            patch.dict(sys.modules, {"desktop_app": desktop}),
            patch.object(bootstrap, "RUNTIME", self.runtime),
            patch.object(bootstrap, "VENV", self.venv),
            patch.object(bootstrap.subprocess, "run", fake_run),
            patch.object(bootstrap.subprocess, "Popen",
                         return_value=NS(poll=lambda: None)),
            patch.object(bootstrap.subprocess, "CREATE_NO_WINDOW", 0,
                         create=True),
            patch.object(bootstrap.time, "sleep", lambda s: None),
            patch("builtins.input", return_value="y"),
        ]
        for item in patches:
            item.__enter__()
            self.addCleanup(item.__exit__, None, None, None)
        return bootstrap.main()

    def test_stale_venv_fails_with_repair_message(self):
        with self.assertRaises(RuntimeError) as caught:
            self.run_main(probe_rc=3)
        message = str(caught.exception)
        self.assertIn(".runtime", message)
        self.assertIn("Python 3.12", message)

    def test_healthy_venv_passes_the_probe_and_launches(self):
        self.assertEqual(self.run_main(probe_rc=0), 0)


if __name__ == "__main__":
    unittest.main()
