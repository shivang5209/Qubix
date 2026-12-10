@echo off
REM Runs Qubix on this laptop and shares it via the Firebase-hosted frontend + a free Cloudflare Tunnel.
cd /d "%~dp0"
where node >nul 2>nul || (echo Node.js is required: https://nodejs.org & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (python -m venv .venv || goto fail)
.venv\Scripts\python.exe -m pip install -q -r requirements.txt || goto fail
if not exist .env if exist .env.example copy .env.example .env >nul
node scripts\public-qubix.js
pause
exit /b 0
:fail
echo FAILED - see the message above.
pause
exit /b 1
