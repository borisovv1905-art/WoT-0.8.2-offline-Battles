@echo off
setlocal
cd /d "%~dp0"
set "WOT_RL_ARMOR=fleet"
if /i "%~1"=="--candidate" set "WOT_RL_ARMOR=fleet_v2"
set "WOT_ROUTE_TRACE=1"
set "WOT_TEAM_TEST="
set "MAP_OPTS="
if /i "%~1"=="--team" (
  set "WOT_TEAM_TEST=1"
  if "%~2"=="15" set "WOT_TEAM_TEST=15"
  set "MAP_OPTS=--map 04_himmelsdorf"
)
set "PY=%CD%\.venv\Scripts\python.exe"
"%PY%" -B -c "import sys; sys.path.insert(0,'server'); from server_bot_ai import BotPlanner; sys.exit(0 if BotPlanner().duelist else 1)"
if errorlevel 1 (
  echo Duel model or Python environment unavailable.
  pause
  exit /b 1
)
if exist ".venv\pending-duel.json" (
  powershell.exe -NoProfile -Command "if (Get-Process WorldOfTanks -ErrorAction SilentlyContinue) { exit 1 }"
  if errorlevel 1 (
    echo Close World of Tanks before updating the client.
    pause
    exit /b 1
  )
  "%PY%" -B tools\pending_duel.py
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
start "WoT Duel - local server" /D "%CD%\server" "%PY%" -B lan_battle_server.py --host 127.0.0.1 %MAP_OPTS%
"%PY%" -B tools\launcher.py
if errorlevel 1 pause
