# v0.6.1 — Windows setup repair

- added `SETUP_WINDOWS.bat`
- launchers now use a project-local `.venv`
- launchers verify `import MetaTrader5` before starting
- setup prefers compatible 64-bit Python 3.12 or 3.11
- added clear recovery instructions for unsupported Python installations
- fixed the existing minimal-mode launcher with `--no-dashboard` support

This addresses `ModuleNotFoundError: No module named 'MetaTrader5'`.