@echo off
cd /d "%~dp0"
title CSJMU Library AI Assistant
set PY=venv\Scripts\python.exe
if not exist "%PY%" (
  echo venv not found - creating it ...
  python -m venv venv || (echo Python is not installed or not in PATH. & pause & exit /b 1)
  "%PY%" -m pip install -r requirements.txt
)
"%PY%" -c "import uvicorn, starlette, pyodbc" 2>nul || (
  echo Installing / repairing packages ...
  "%PY%" -m pip install -r requirements.txt
)
if exist certs\server.crt (
  echo Starting with HTTPS on port 8443  ^(and HTTP on 8000 for the LAN^)
  start "Library Assistant HTTP" cmd /k ""%PY%" -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
  "%PY%" -m uvicorn app.main:app --host 0.0.0.0 --port 8443 --ssl-keyfile certs\server.key --ssl-certfile certs\server.crt
) else (
  echo Starting with HTTP on port 8000. For voice input on other PCs run:  venv\Scripts\python.exe tools\make_cert.py YOUR-SERVER-IP   then restart.
  "%PY%" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
)
echo.
echo Server stopped. Read any error above, then press a key to close.
pause
