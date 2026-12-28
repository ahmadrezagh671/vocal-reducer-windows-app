@echo off
rem 1) builds VocalReducerApp.exe with PyInstaller  2) wraps it in a Setup .exe with Inno Setup
setlocal EnableExtensions
cd /d "%~dp0"
title Vocal Reducer App - Build

call "setup\get_python.bat"
if errorlevel 1 goto :fail
set "VPY=build\venv\Scripts\python.exe"
if not exist "%VPY%" "%PYEXE%" -m venv "build\venv"
"%VPY%" -m pip install --disable-pip-version-check pyinstaller==6.11.1
if errorlevel 1 goto :fail

echo.
echo Building the app .exe ...
"%VPY%" -m PyInstaller --noconfirm --clean --windowed --name VocalReducerApp --icon "%CD%\assets\icon.ico" --distpath dist --workpath build\work --specpath build run.py
if errorlevel 1 goto :fail

set "OUT=dist\VocalReducerApp"
robocopy assets "%OUT%\assets" /E >nul
if errorlevel 8 goto :fail
robocopy setup "%OUT%\setup" /E /XD __pycache__ >nul
if errorlevel 8 goto :fail
for %%F in (config.json requirements.txt README.md LICENSE) do copy /y "%%F" "%OUT%\" >nul

call :find_iscc
if defined ISCC goto :installer
echo.
echo Inno Setup was not found.
where winget >nul 2>&1
if errorlevel 1 goto :manual
choice /c YN /m "Install Inno Setup now with winget"
if errorlevel 2 goto :manual
winget install --id JRSoftware.InnoSetup -e --source winget
call :find_iscc
if not defined ISCC goto :manual

:installer
echo.
echo Building the installer with "%ISCC%" ...
"%ISCC%" "installer\installer.iss"
if errorlevel 1 goto :fail
echo.
echo Done. The installer is in the "dist" folder.
pause
exit /b 0

:manual
echo The app was built in %OUT%, but the installer needs Inno Setup.
echo Get it from https://jrsoftware.org/isdl.php and run this file again.
pause
exit /b 1

:fail
echo.
echo Build failed. See the messages above.
pause
exit /b 1

:find_iscc
set "ISCC="
for %%D in ("%ProgramFiles%\Inno Setup 7" "%ProgramFiles(x86)%\Inno Setup 7" "%LOCALAPPDATA%\Programs\Inno Setup 7" "%ProgramFiles(x86)%\Inno Setup 6" "%ProgramFiles%\Inno Setup 6" "%LOCALAPPDATA%\Programs\Inno Setup 6") do if not defined ISCC if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
if not defined ISCC for /f "delims=" %%P in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%P"
exit /b 0
