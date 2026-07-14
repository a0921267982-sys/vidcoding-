@echo off
echo === Claude Code Traffic Light ===
start "" pythonw "%~dp0traffic_light.py"
echo Started! Look for the traffic light on the right side of your screen.
timeout /t 2 >nul
