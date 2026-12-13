@echo off
rem Ставит мод из репозитория в игру. Примеры:
rem   deploy.bat "D:\Games\WoT082"      первый раз, с путём к игре
rem   deploy.bat                        дальше без пути
rem   deploy.bat --network 127.0.0.1    включить LAN-режим
rem   deploy.bat --offline              выключить LAN-режим
chcp 65001 >nul
cd /d "%~dp0"
python tools\deploy.py %*
if errorlevel 1 pause
