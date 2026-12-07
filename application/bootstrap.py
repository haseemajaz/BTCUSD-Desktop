"""One-runner setup. No global installs, terminal login, or browser launch."""
from pathlib import Path
import os
import platform
import subprocess
import sys
import time
import venv

APP = Path(__file__).resolve().parent
ROOT = APP.parent
RUNTIME = ROOT/'.runtime'
VENV = RUNTIME/'venv'
REQUIREMENTS = APP/'requirements-desktop.txt'

# Round 75: an existing venv was previously accepted if its packages merely
# imported — so a security pin bump (e.g. Flask 3.0.3 -> 3.1.3) never reached
# already-installed copies. This program runs inside the venv and exits
# non-zero when any installed distribution differs from its pinned version,
# following -r includes in the requirements files.
_VERSION_CHECK = r'''
import importlib.metadata as md
import pathlib
import sys

files = [pathlib.Path(sys.argv[1])]
pins = []
for req_file in files:
    for raw in req_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("-r "):
            files.append(req_file.parent / line[3:].strip())
            continue
        if not line or line.startswith("#") or "==" not in line:
            continue
        name, version = line.split(";", 1)[0].split("==", 1)
        pins.append((name.strip(), version.strip()))
mismatched = []
for name, want in pins:
    try:
        got = md.version(name)
    except md.PackageNotFoundError:
        got = None
    if got != want:
        mismatched.append(name)
sys.exit(1 if mismatched else 0)
'''


# Round 86: the pinned numpy/scipy have no CPython 3.11 wheels, so
# 3.12 is the only supported interpreter — enforced here, in
# RUN_BTCUSD.bat, in CI, and in pyproject (guard:
# tests/test_round86_python_floor.py). This program runs inside an
# existing venv and exits non-zero when the venv's interpreter is
# not 3.12 (e.g. a venv built under 3.11 by an older release).
_VENV_VERSION_CHECK = (
    "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 3)"
)


def venv_interpreter_supported(python) -> bool:
    check = subprocess.run(
        [str(python), '-c', _VENV_VERSION_CHECK],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    return check.returncode == 0


def main():
    if os.name != 'nt' or platform.architecture()[0] != '64bit' or sys.version_info[:2] != (3, 12):
        raise RuntimeError('Use 64-bit Windows Python 3.12')
    sys.path.insert(0, str(APP))
    from desktop_app import SingleInstance
    RUNTIME.mkdir(exist_ok=True)
    logs = RUNTIME/'logs';logs.mkdir(exist_ok=True)
    # Serialize setup and prevent an install while an existing app is using it.
    with SingleInstance(RUNTIME/'setup.lock'):
        with SingleInstance(RUNTIME/'desktop.lock'):
            python = VENV/'Scripts'/'python.exe'
            if not python.exists():
                print('First run creates a private Python environment under .runtime (no global installs).')
                if input('Create it and download dependencies from PyPI? [y/N] ').strip().lower() != 'y':
                    raise RuntimeError('Setup cancelled; no application or trading started')
                venv.EnvBuilder(with_pip=True).create(VENV)
                install = True
            else:
                if not venv_interpreter_supported(python):
                    raise RuntimeError(
                        'The private environment under .runtime was built '
                        'with an unsupported Python version. Delete the '
                        '.runtime folder and run again so it can be '
                        'rebuilt with Python 3.12.')
                check = subprocess.run([str(python), '-c', 'import flask, flask_cors, numpy, pandas, scipy, MetaTrader5, webview'],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
                install = check.returncode != 0
                if not install:
                    # Imports alone are not enough: reinstall when the
                    # installed versions drift from the pinned requirements
                    # (this is how security pin bumps reach existing users).
                    verify = subprocess.run([str(python), '-c', _VERSION_CHECK, str(REQUIREMENTS)],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
                    install = verify.returncode != 0
                if install and input('Private environment needs dependencies. Download/install them? [y/N] ').strip().lower() != 'y':
                    raise RuntimeError('Dependency installation cancelled')
            if install:
                print('Installing application dependencies. This can take several minutes…')
                with (logs/'setup.log').open('w', encoding='utf-8') as log:
                    subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check', '-r', str(REQUIREMENTS)],
                                   cwd=APP, stdout=log, stderr=subprocess.STDOUT, check=True)
            # Import preflight is visible before the app opens. The desktop
            # process logs detailed WebView2/MT5 errors after this point.
            subprocess.run([str(python), '-c', 'import flask, flask_cors, MetaTrader5, webview'], cwd=APP, check=True, timeout=60)
        # Lock handoff: desktop owns the process-lifetime lock, not the runner.
        # No shell=True, taskkill, port killing or destructive venv cleanup.
        pythonw = VENV/'Scripts'/'pythonw.exe'
        if not pythonw.exists():
            raise RuntimeError('Private pythonw.exe missing; repair Python installation')
        with (logs/'launch.log').open('a', encoding='utf-8') as log:
            process = subprocess.Popen([str(pythonw), str(APP/'desktop_app.py')], cwd=APP,
                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW)
        time.sleep(2)
        if process.poll() is not None:
            raise RuntimeError(f'Desktop exited during startup ({process.returncode}); see .runtime/logs')
        print('Desktop process started. No external browser is opened. Trading starts disarmed.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print(f'BTCUSD startup failed: {exc}', file=sys.stderr)
        sys.exit(1)
