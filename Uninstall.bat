@echo off
cd /d "%~dp0"
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" set "PS=%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" (
  echo Windows PowerShell was not found on this computer. Install "Windows Management Framework 5.1" from Microsoft and run this again.
  pause
  exit /b 1
)
REM Removes the background service, firewall rules and shortcuts. Files, settings and accounts are NOT deleted.
net session >nul 2>&1 || ("%PS%" -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" & exit /b)
call "%~dp0Stop.bat" >nul
schtasks /Delete /TN "CSJMU Library AI Assistant" /F
set "HP=8000" & set "SP=8443"
if exist "%~dp0ports.txt" for /f "tokens=1,2" %%a in (%~dp0ports.txt) do (set "HP=%%a" & set "SP=%%b")
netsh advfirewall firewall delete rule name="CSJMU Library Assistant (%HP%)" >nul
netsh advfirewall firewall delete rule name="CSJMU Library Assistant (%SP%)" >nul
del "%PUBLIC%\Desktop\SOUL AI - *.lnk" 2>nul
echo Service removed. The folder, .env, accounts and logs were kept.
pause
