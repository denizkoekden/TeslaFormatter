$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Get-Command pyinstaller -ErrorAction SilentlyContinue)) {
  Write-Host "PyInstaller nicht gefunden. Bitte installieren: python -m pip install pyinstaller"
  exit 1
}

python -m PyInstaller --clean --onefile --windowed --name TeslaUSBFormatter tesla_formatter_gui.py

Write-Host "Build fertig: $root\dist\TeslaUSBFormatter.exe"
