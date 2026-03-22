@echo off
title PROJECT RAKSHAK v5 - Smart Ambulance Green Corridor
color 0B
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

echo.
echo  ================================================================
echo   PROJECT RAKSHAK v5 ^| Smart Ambulance Green Corridor
echo   City: Solapur, Maharashtra, India
echo  ================================================================
echo.
echo   CONTROLS:
echo     E  =  Trigger Emergency Dispatch
echo     Q  =  Quit Simulation
echo.
echo  ================================================================
echo.

cd /d "D:\tools\2026-03-18-22-53-42"

:: Verify Python is available
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.8+ and add to PATH.
    pause & exit /b 1
)

:: Verify SUMO is available
sumo-gui --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] sumo-gui not found. Install SUMO 1.26 and add to PATH.
    pause & exit /b 1
)

:: Launch Rakshak
echo [INFO] Starting Rakshak simulation...
echo.
python "D:\tools\2026-03-18-22-53-42\emergency_button_control.py" --end 43200

if errorlevel 1 (
    echo.
    echo [WARN] Simulation exited with an error.
    echo [INFO] Check that SUMO_HOME is set correctly.
    echo [INFO] Try: set SUMO_HOME=D:\tools
)

echo.
pause
