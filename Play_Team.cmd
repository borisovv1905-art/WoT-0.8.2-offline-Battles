@echo off
"%~dp0.venv\Scripts\python.exe" -B -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(int(s.connect_ex(('127.0.0.1',28782))==0))"
if errorlevel 1 (
  echo Close all previous WoT LAN servers on port 28782 and retry.
  pause
  exit /b 1
)
call "%~dp0Play_Duel.cmd" --team "%~1"
