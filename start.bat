@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\bot.ps1" start
exit /b %ERRORLEVEL%
