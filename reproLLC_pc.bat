@echo off
setlocal
where py >nul 2>nul
if errorlevel 1 (
  python "%~dp0reprollc_windows.py"
) else (
  py -3 "%~dp0reprollc_windows.py"
)
if errorlevel 1 pause
