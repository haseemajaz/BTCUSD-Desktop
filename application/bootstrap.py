"""One-runner setup. No global installs, terminal login, or browser launch."""
from pathlib import Path
import json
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


def main():
    if os.name != 'nt' or platform.architecture()[0] != '64bit' or sys.version_info[:2] not in {(3,11),(3,12)}:
        raise RuntimeError('Use 64-bit Windows Python 3.11 or 3.12')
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
                check = subprocess.run([str(python), '-c', 'import flask, flask_cors, numpy, pandas, scipy, MetaTrader5, webview'],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
                install = check.returncode != 0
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
