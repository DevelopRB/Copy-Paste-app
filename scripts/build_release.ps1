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

$payload = Join-Path $release "FileTrack-payload.zip"
if (Test-Path $payload) { Remove-Item $payload -Force }
Compress-Archive -Path (Join-Path $dist "FileTrack\*") -DestinationPath $payload

& $python -m PyInstaller --noconfirm --clean --onefile --windowed --name FileTrack-Install `
  --distpath $release --workpath $build --specpath (Join-Path $root "desktop") `
  --add-data "$(Join-Path $root 'VERSION');." `
  --hidden-import win32com.client `
  --hidden-import pythoncom `
  --hidden-import pywintypes `
  (Join-Path $root "desktop\setup.py")

$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
  $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe"
}
if (-not (Test-Path $csc)) {
  throw "The Windows C# compiler is required to build the setup stub."
}
$stubSource = Get-Content (Join-Path $root "desktop\setup_stub.cs") -Raw
$stubSource = $stubSource.Replace("__VERSION__", $version)
$stubFile = Join-Path $build "setup_stub.cs"
New-Item -ItemType Directory -Path $build -Force | Out-Null
Set-Content -Path $stubFile -Value $stubSource -Encoding UTF8
$setupExe = Join-Path $release "FileTrack-Setup-$version.exe"
& $csc /nologo /target:winexe /optimize+ /out:$setupExe `
  /reference:System.Management.dll `
  /reference:System.Windows.Forms.dll `
  $stubFile
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $setupExe)) {
  throw "The setup stub did not build."
}

& $python -m PyInstaller --noconfirm --clean --onefile --windowed --name FileTrackingAgent `
  --distpath $release --workpath (Join-Path $root "agent\build") --specpath (Join-Path $root "agent") `
  --paths (Join-Path $root "agent") `
  --hidden-import watchdog.observers.read_directory_changes `
  --hidden-import pystray._win32 `
  --collect-submodules watchdog `
  (Join-Path $root "agent\main.py")

Write-Output "Release files are in $release"
Get-ChildItem $release | Select-Object Name, Length
