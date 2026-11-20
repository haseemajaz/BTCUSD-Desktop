# BTCUSD Super Agent Research v1.1.1-btc

## Windows installer repair

- Removed in-place `pip` self-upgrade, which could lock its own files on Windows and leave invalid `~ip` folders.
- Setup now health-checks the existing environment and automatically rebuilds a damaged `.venv`.
- Added `REPAIR_WINDOWS.bat` for an explicit clean rebuild.
- Stops only Python processes running from this project's `.venv` before repair.
- Verifies 64-bit Python and imports MetaTrader5, pandas, NumPy, SciPy, and Flask.
- Writes detailed installation output to `setup_windows.log`.
- Tries binary wheels first, then performs a normal requirements installation if needed.
