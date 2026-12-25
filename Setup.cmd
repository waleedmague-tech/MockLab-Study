@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "MLROOT=%USERPROFILE%\.mocklab"
set "MLPY="
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONPATH="
set "PYTHONHOME="
if not exist "%MLROOT%" mkdir "%MLROOT%"
if not exist "%MLROOT%" exit /b 1
echo Setting up MockLab. Initial downloads can take a while.
echo Follow progress in "%MLROOT%\setup.log"
call :prepare > "%MLROOT%\setup.log" 2>&1
if errorlevel 1 (
    echo MockLab setup failed. See "%MLROOT%\setup.log" for details.
    exit /b 1
)
echo Setup complete. Open Launch.vbs to start MockLab.
exit /b 0

:prepare
echo Checking for 64-bit Python 3.12 with Tk...
call :check "%MLROOT%\venv\Scripts\python.exe"
if not defined MLPY call :check "%MLROOT%\python312\python.exe"
if not defined MLPY call :check "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined MLPY call :check "%ProgramFiles%\Python312\python.exe"
if not defined MLPY for /f "delims=" %%P in ('py.exe -3.12 -I -c "import sys;print(sys.executable)" 2^>nul') do call :check "%%P"
if defined MLPY goto :bootstrap

echo Installing Python for this user only...
set "MLINSTALL=%MLROOT%\python-3.12.10-amd64.exe"
"%SystemRoot%\System32\curl.exe" -fsSL --retry 3 -o "%MLINSTALL%" "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
if errorlevel 1 exit /b 1
rem SHA-256 from the Python Software Foundation's published Sigstore bundle.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "if ((Get-FileHash -Algorithm SHA256 -LiteralPath $env:MLINSTALL).Hash -ne '67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb') { throw 'Python download failed verification.' }"
if errorlevel 1 exit /b 1
"%MLINSTALL%" /quiet InstallAllUsers=0 Include_launcher=0 Include_pip=1 Include_tcltk=1 Include_test=0 Shortcuts=0 AssociateFiles=0 PrependPath=0 TargetDir="%MLROOT%\python312"
if errorlevel 1 exit /b 1
call :check "%MLROOT%\python312\python.exe"
if not defined MLPY (
    echo No working 64-bit Python 3.12 with Tk found after installation.
    exit /b 1
)

:bootstrap
"%MLPY%" -I -u "%~dp0bootstrap.py"
exit /b %errorlevel%

:check
if not exist "%~1" exit /b 0
"%~1" -I -c "import sys, tkinter, venv; assert sys.version_info[:2] == (3,12) and sys.maxsize > 2**32"
if not errorlevel 1 set "MLPY=%~1"
exit /b 0
