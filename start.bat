@echo off
rem Runs the app from the source code. The installed app uses VocalReducerApp.exe instead.
setlocal EnableExtensions
cd /d "%~dp0"
call "setup\get_python.bat"
if errorlevel 1 goto :fail
"%PYEXE%" -m app.main
if errorlevel 1 goto :fail
exit /b 0

:fail
echo.
echo The app could not start. See the messages above and logs\app.log
pause
exit /b 1
