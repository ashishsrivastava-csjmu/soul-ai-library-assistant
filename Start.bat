@echo off
schtasks /Run /TN "CSJMU Library AI Assistant"
timeout /t 6 >nul
call "%~dp0Status.bat"
