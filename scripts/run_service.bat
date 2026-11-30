@echo off
REM Started by the "CSJMU Library AI Assistant" scheduled task (hidden, as SYSTEM). Use Start.bat / Stop.bat, not this file.
cd /d "%~dp0.."
"%~dp0..\venv\Scripts\python.exe" "%~dp0serve.py"
