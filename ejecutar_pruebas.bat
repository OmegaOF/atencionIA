@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (echo Falta .venv.& pause & exit /b 1)
call .venv\Scripts\activate.bat
pytest -q
pause
