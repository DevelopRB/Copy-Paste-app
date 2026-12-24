$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
  throw "Create .venv and install requirements first."
}

$version = (Get-Content (Join-Path $root "VERSION") -Raw).Trim()
$release = Join-Path $root "release"
$dist = Join-Path $root "desktop\dist"
$build = Join-Path $root "desktop\build"

& $python -m pip install -r (Join-Path $root "backend\requirements.txt") -r (Join-Path $root "agent\requirements.txt") -r (Join-Path $root "desktop\requirements.txt")
Push-Location (Join-Path $root "frontend")
npm.cmd install
npm.cmd run build
Pop-Location

if (Test-Path $release) { Remove-Item $release -Recurse -Force }
New-Item -ItemType Directory -Path $release | Out-Null

& $python -m PyInstaller --noconfirm --clean --windowed --name FileTrack `
  --distpath $dist --workpath $build --specpath (Join-Path $root "desktop") `
  --paths (Join-Path $root "backend") --paths (Join-Path $root "desktop") `
  --add-data "$(Join-Path $root 'frontend\dist');frontend" `
  --add-data "$(Join-Path $root 'VERSION');." `
  --hidden-import tray_icon `
  --hidden-import app.main `
  --collect-submodules app `
  --collect-submodules uvicorn `
  --collect-all pandas `
  --collect-all openpyxl `
  --collect-all pystray `
  (Join-Path $root "desktop\launcher.py")

$payload = Join-Path $release "payload.zip"
if (Test-Path $payload) { Remove-Item $payload -Force }
Compress-Archive -Path (Join-Path $dist "FileTrack\*") -DestinationPath $payload

& $python -m PyInstaller --noconfirm --clean --onefile --windowed --name "FileTrack-Setup-$version" `
  --distpath $release --workpath $build --specpath (Join-Path $root "desktop") `
  --add-data "$payload;." `
  (Join-Path $root "desktop\setup.py")

& $python -m PyInstaller --noconfirm --clean --onefile --windowed --name FileTrackingAgent `
  --distpath $release --workpath (Join-Path $root "agent\build") --specpath (Join-Path $root "agent") `
  --paths (Join-Path $root "agent") `
  --hidden-import watchdog.observers.read_directory_changes `
  --hidden-import pystray._win32 `
  --collect-submodules watchdog `
  (Join-Path $root "agent\main.py")

Remove-Item $payload -Force
Write-Output "Release files are in $release"
Get-ChildItem $release | Select-Object Name, Length
