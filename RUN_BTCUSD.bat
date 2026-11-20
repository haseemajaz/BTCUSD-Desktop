@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 goto no_python
py -3.12 -c "import struct; assert struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
  py -3.12 "%~dp0application\bootstrap.py"
  goto done
)
py -3.11 -c "import struct; assert struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
  py -3.11 "%~dp0application\bootstrap.py"
  goto done
)
:no_python
echo BTCUSD needs 64-bit Python 3.12 or 3.11 with the Python Launcher.
echo Install Python from https://www.python.org/downloads/windows/ then run again.
echo Also required: MT5 desktop and Microsoft Edge WebView2 Runtime.
pause
exit /b 1
:done
if errorlevel 1 (
  echo Startup did not complete. See .runtime\logs and documentation\START_HERE.md.
  pause
  exit /b 1
)
exit /b 0
