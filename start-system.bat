@echo off
setlocal

set "ROOT=%~dp0"
set "BACKEND=%ROOT%backend"
set "FRONTEND=%ROOT%frontend"

if not exist "%BACKEND%\app\main.py" (
    echo ERROR: Backend source was not found at "%BACKEND%".
    pause
    exit /b 1
)

if not exist "%FRONTEND%\package.json" (
    echo ERROR: Frontend package.json was not found at "%FRONTEND%".
    pause
    exit /b 1
)

if not exist "%FRONTEND%\node_modules\vite" (
    echo ERROR: Frontend dependencies are missing.
    echo Run "npm ci" from "%FRONTEND%" and try again.
    pause
    exit /b 1
)

if not exist "%BACKEND%\.env" (
    echo WARNING: "%BACKEND%\.env" is missing. Backend defaults will be used.
)

if exist "%BACKEND%\.venv\Scripts\activate.bat" (
    start "Database Assistant - Backend" /D "%BACKEND%" cmd /k "call .venv\Scripts\activate.bat && alembic upgrade head && python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8077"
) else (
    where alembic >nul 2>nul
    if errorlevel 1 (
        echo ERROR: Alembic was not found. Create backend\.venv and install backend\requirements.txt.
        pause
        exit /b 1
    )

    where python >nul 2>nul
    if errorlevel 1 (
        where py >nul 2>nul
        if errorlevel 1 (
            echo ERROR: Python was not found. Install Python 3.12 and try again.
            pause
            exit /b 1
        )
        start "Database Assistant - Backend" /D "%BACKEND%" cmd /k "alembic upgrade head && py -3.12 -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8077"
    ) else (
        start "Database Assistant - Backend" /D "%BACKEND%" cmd /k "alembic upgrade head && python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8077"
    )
)

start "Database Assistant - Frontend" /D "%FRONTEND%" cmd /k "npm run dev -- --host 127.0.0.1"

echo.
echo Backend API: http://127.0.0.1:8077
echo Frontend:    http://127.0.0.1:5173
echo Close the Backend and Frontend windows to stop the system.
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:5173"

endlocal
