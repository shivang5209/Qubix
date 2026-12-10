@echo off
REM Starts the Qubix SaaS demo: FastAPI backend (port 8000) + web app (port 3000).
REM Demo-only keys below. Change them if anyone else can reach this computer.
cd /d "%~dp0"
set SA02_DEMO_KEY=demo-key-123
set SA02_STOREFRONT_ADMIN_KEY=demo-admin-456
set APP_ENV=demo
set SA02_STOREFRONT_DEMO_ENABLED=true

where node >nul 2>nul || (echo Node.js is required: install the LTS version from https://nodejs.org & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (
  echo [1/3] Creating Python environment...
  python -m venv .venv || goto fail
)
echo [2/3] Installing requirements (first run takes a minute)...
.venv\Scripts\python.exe -m pip install -q -r requirements.txt || goto fail
if not exist .env if exist .env.example copy .env.example .env >nul

echo [3/3] Starting Qubix...
start "Qubix backend (keep open)" cmd /k .venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
echo.
echo   Qubix app:        http://127.0.0.1:3000
echo   Operator sign-in: demo-key-123
echo   API docs:         http://127.0.0.1:8000/docs
echo.
echo   Keep both windows open. Close them to stop Qubix.
echo.
start "" cmd /c "timeout /t 6 >nul & start http://127.0.0.1:3000"
node frontend\server.js
pause
exit /b 0
:fail
echo.
echo FAILED - see the message above. Is Python 3.10+ installed? Try: python --version
pause
exit /b 1
