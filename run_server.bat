@echo off
TITLE Stock Alpha Terminal - India Live Backend
echo ========================================================
echo   Stock Alpha Terminal India v3.0 - Live Backend Engine
echo ========================================================
echo.

echo Checking Python installation...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Python is not in PATH or not installed.
    echo Please install Python 3.10+ from https://www.python.org/downloads/
    pause
    exit /b 1
)

echo Installing / Verifying requirements...
pip install -r requirements.txt

echo.
echo Starting FastAPI Live Analysis Server on http://localhost:8001 ...
echo API Docs: http://localhost:8001/docs
echo NivMantra React UI route: http://localhost:5173/stocks/RELIANCE
echo Press Ctrl+C to stop the server.
echo.

python -m uvicorn backend.server:app --host 0.0.0.0 --port 8001 --reload
pause
