@echo off
title PCD Management System - Server
echo ========================================================
echo       STARTING PCD MANAGEMENT SYSTEM (ERP PORTAL)
echo ========================================================
echo.

cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PYTHON_EXE=venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo [1/2] Opening browser to http://127.0.0.1:5000 ...
start "" "http://127.0.0.1:5000"

echo [2/2] Starting Flask server...
echo.
echo Press Ctrl+C in this window anytime to stop the server.
echo.
"%PYTHON_EXE%" app.py

pause
