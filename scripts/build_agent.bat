@echo off
cd /d %~dp0..\agent
if not exist ..\.venv\Scripts\python.exe (
  echo Create .venv and install requirements first. See docs\setup.md
  exit /b 1
)
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name FileTrackingAgent --paths . ^
  --hidden-import watchdog.observers.read_directory_changes ^
  --hidden-import pystray._win32 ^
  --collect-submodules watchdog ^
  main.py
echo.
echo Executable: %cd%\dist\FileTrackingAgent.exe
