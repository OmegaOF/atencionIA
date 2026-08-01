@echo off
where ollama >nul 2>nul || (echo Ollama no esta instalado. Descarguelo manualmente desde ollama.com.& pause & exit /b 1)
curl -s http://127.0.0.1:11434/api/tags | findstr /i "llama3.2:1b" >nul
if errorlevel 1 (echo El servicio no responde o falta llama3.2:1b. Ejecute descargar_modelo_ollama.bat.) else echo Ollama local y llama3.2:1b disponibles.
pause
