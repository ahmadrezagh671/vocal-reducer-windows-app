rem Sets PYEXE to a usable Python 3.10-3.12, installing a private one if needed.
rem Called from the app folder by start.bat and build_installer.bat.
set "PYEXE=%CD%\runtime\python\python.exe"
if exist "%PYEXE%" "%PYEXE%" "setup\pycheck.py" >nul 2>&1 && exit /b 0
set "PYEXE="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "setup\find_python.ps1"`) do set "PYEXE=%%P"
if defined PYEXE exit /b 0
powershell -NoProfile -ExecutionPolicy Bypass -File "setup\install_python.ps1"
if errorlevel 1 exit /b 1
set "PYEXE=%CD%\runtime\python\python.exe"
if exist "%PYEXE%" exit /b 0
exit /b 1
