@echo off
setlocal
cd /d "%~dp0"
echo.
echo   Auralink - local development
echo   ============================
where python >nul 2>nul || (echo Python 3.11+ is required: https://www.python.org/downloads/ & exit /b 1)
where npm >nul 2>nul || (echo Node.js 20+ is required: https://nodejs.org/ & exit /b 1)

set "PYTHON_PACKAGES=%LOCALAPPDATA%\Auralink\python-packages"
if not exist "%PYTHON_PACKAGES%" mkdir "%PYTHON_PACKAGES%"
cd backend
echo [1/5] Installing backend packages outside the project...
python -m pip install -q --target "%PYTHON_PACKAGES%" -r requirements-dev.txt || exit /b 1
set "PYTHONPATH=%PYTHON_PACKAGES%;%CD%"
if not exist .env (
  copy .env.example .env >nul
  echo       Created backend\.env from .env.example - add platform service keys privately.
)
echo [2/5] Applying database migrations...
python -m app.cli migrate || exit /b 1
python -m app.cli seed-demo
cd ..\frontend
if not exist node_modules (
  echo [3/5] Installing frontend dependencies...
  call npm ci --no-audit --no-fund || exit /b 1
)
echo [4/5] Starting API and web servers...
start "Auralink API" cmd /k "cd /d %~dp0backend && python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
start "Auralink Web" cmd /k "cd /d %~dp0frontend && npm run dev"
echo [5/5] Ready
echo.
echo   App:      http://localhost:5173
echo   API docs: http://localhost:8000/docs
echo   Create a platform admin:  cd backend ^&^& python -m app.cli create-admin
echo.
timeout /t 4 >nul
start http://localhost:5173
