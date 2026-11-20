# Windows setup and MetaTrader5 troubleshooting

## `[WinError 32]`, `invalid distribution ~ip`, or a broken pip upgrade

This means the old `.venv` was damaged while pip attempted to replace itself.
The v1.3.0 installer no longer upgrades pip in place.

Recommended repair:

1. Close all BTCUSD Agent command windows and Python/IDE terminals.
2. Run `REPAIR_WINDOWS.bat`.
3. Confirm the repair when prompted.
4. After setup completes, open MT5 and run `START_SCANNER.bat`.

If Windows still says `.venv` is in use, restart Windows, manually delete the
project's `.venv` folder, then run `SETUP_WINDOWS.bat`. Do not delete the whole
project; research databases and configuration live outside `.venv`.

The installer writes the detailed package-install output to
`setup_windows.log`. Antivirus or Controlled Folder Access may also need to
allow the extracted project folder and its `.venv\Scripts\python.exe`.

## `ModuleNotFoundError: No module named 'MetaTrader5'`

Run `SETUP_WINDOWS.bat` from the extracted project folder. It creates a local
`.venv`, installs `requirements.txt`, and verifies the MetaTrader5 import.

The launchers then use `.venv\Scripts\python.exe`, preventing the common issue
where `pip` installs into one Python installation but the scanner uses another.

If installation reports “No matching distribution found”:

1. Install 64-bit Python 3.12 from python.org.
2. Confirm Windows and Python are both 64-bit.
3. Delete the project’s `.venv` folder.
4. Run `SETUP_WINDOWS.bat` again.

Manual equivalent:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m ensurepip --upgrade
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -c "import MetaTrader5 as mt5; print(mt5.__version__)"
```

Then open the MetaTrader 5 desktop terminal, log in, make BTCUSD visible in
Market Watch, and run `START_SCANNER.bat`.