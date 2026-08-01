@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (echo Falta .venv. Consulte README.& pause & exit /b 1)
call .venv\Scripts\activate.bat
if not exist .env (echo Falta .env. Copie .env.example a .env.& pause & exit /b 1)
echo Panel: http://127.0.0.1:8000
uvicorn app.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 pause
