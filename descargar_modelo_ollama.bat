@echo off
where ollama >nul 2>nul || (echo Instale Ollama manualmente primero.& pause & exit /b 1)
echo La descarga puede tardar varios minutos y consumir mas de 1 GB.
ollama pull llama3.2:1b
pause
