$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$backend = Join-Path $root "backend"

if (-not (Test-Path $python)) {
  throw "Create .venv and install backend requirements first."
}

& $python -m pip install "pywin32>=306"
$env:PYTHONPATH = $backend
Set-Location $backend

$existing = Get-Service -Name "FileTrackNasMonitor" -ErrorAction SilentlyContinue
if ($existing) {
  if ($existing.Status -eq "Running") {
    & $python -m app.services.nas_windows_service stop
  }
} else {
  & $python -m app.services.nas_windows_service --startup auto install
}

sc.exe config FileTrackNasMonitor start= auto | Out-Null
sc.exe failure FileTrackNasMonitor reset= 86400 actions= restart/5000/restart/15000/restart/30000 | Out-Null
sc.exe failureflag FileTrackNasMonitor 1 | Out-Null
& $python -m app.services.nas_windows_service start
Get-Service -Name "FileTrackNasMonitor" | Format-Table Name, Status, StartType -AutoSize
