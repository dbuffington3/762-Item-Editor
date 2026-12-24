@echo off
title itemkit
cd /d "%~dp0"
if not exist python\python.exe (
  echo The bundled Python is missing. Unzip the whole itemkit folder first.
  pause
  exit /b 1
)
python\python.exe app\server.py --open
if errorlevel 1 pause
