@echo off
setlocal
rem Motor unico: start-jarvis.bat [perfil]  (principal, tributario, trilhum ou iurisnotitia; neste branch, sem
rem nada, iurisnotitia)
rem Cada perfil e um processo com porta, dados e log proprios (config\perfis\<perfil>.json e <perfil>.env).
rem Roda a partir da pasta deste script, onde quer que o projeto esteja.
cd /d "%~dp0"

set "PERFIL=%~1"
if "%PERFIL%"=="" set "PERFIL=iurisnotitia"
if not exist "config\perfis\%PERFIL%.json" (
  echo Perfil "%PERFIL%" nao existe. Perfis em config\perfis:
  dir /b "config\perfis\*.json"
  pause
  exit /b 1
)
set "JARVIS_PERFIL=%PERFIL%"
title J.A.R.V.I.S. 4.0 - %PERFIL%

if not exist ".venv\Scripts\python.exe" (
  echo Ambiente .venv ausente. Rode: python -m venv .venv ^&^& .venv\Scripts\pip install -e .[dev]
  pause
  exit /b 1
)

rem O HUD buildado e servido pela propria API (sem servidor de desenvolvimento do Vite); um build serve os perfis.
rem O build precisa existir antes de a API subir. Depois de mudar o HUD, rode "npm run build" em jarvis-hud.
if not exist "jarvis-hud\dist\index.html" (
  if not exist "jarvis-hud\node_modules" (
    echo HUD sem build e sem dependencias. Rode uma vez: cd jarvis-hud ^&^& npm ci
    pause
    exit /b 1
  )
  echo [1/2] Gerando o build do HUD...
  call npm --prefix jarvis-hud run build || (pause & exit /b 1)
) else (
  echo [1/2] Build do HUD encontrado.
)

rem A porta vem do perfil (ou do .env dele); a mesma leitura que a API fara ao subir.
set "PORTA="
for /f "usebackq delims=" %%p in (`.venv\Scripts\python -c "from jarvis.config import Settings; print(Settings().port)"`) do set "PORTA=%%p"
if "%PORTA%"=="" (
  echo Nao consegui ler a configuracao do perfil "%PERFIL%". Veja o erro acima.
  pause
  exit /b 1
)

echo [2/2] JARVIS (%PERFIL%) em http://127.0.0.1:%PORTA% ...
start "JARVIS-API-%PERFIL%" cmd /c ".venv\Scripts\python -m jarvis --perfil %PERFIL%"

echo.
echo Abra http://127.0.0.1:%PORTA% no navegador.
echo Pressione uma tecla para encerrar...
pause >nul
taskkill /fi "WINDOWTITLE eq JARVIS-API-%PERFIL%" >nul 2>&1
