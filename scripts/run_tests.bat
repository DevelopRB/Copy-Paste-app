@echo off
cd /d %~dp0..
if not exist .venv\Scripts\python.exe (
  echo Create .venv first. See docs\setup.md
  exit /b 1
)
.venv\Scripts\python.exe -m pytest
exit /b %ERRORLEVEL%
