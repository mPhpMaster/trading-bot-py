@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "ACTION=%~1"

if "%ACTION%"=="" goto :menu
powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%bot.ps1" %ACTION%
exit /b %ERRORLEVEL%

:menu
echo.
echo =========================================
echo   Multi-Broker Trading Bot Control Menu
echo =========================================
echo   1. Start   (Backend + Frontend)
echo   2. Stop    (All services)
echo   3. Restart (Stop then Start)
echo   4. Status
echo   5. Logs
echo   6. Exit
echo =========================================
set /p CHOICE=Select an option [1-6]: 

if "%CHOICE%"=="1" set "ACTION=start"
if "%CHOICE%"=="2" set "ACTION=stop"
if "%CHOICE%"=="3" set "ACTION=restart"
if "%CHOICE%"=="4" set "ACTION=status"
if "%CHOICE%"=="5" set "ACTION=logs"
if "%CHOICE%"=="6" exit /b 0

if "%ACTION%"=="" (
    echo Invalid choice.
    goto :menu
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%bot.ps1" %ACTION%
echo.
pause
set "ACTION="
goto :menu
