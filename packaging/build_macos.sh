#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v pyinstaller >/dev/null 2>&1; then
  echo "PyInstaller nicht gefunden. Bitte installieren: python3 -m pip install pyinstaller"
  exit 1
fi

python3 -m PyInstaller --clean --onefile --windowed --name TeslaUSBFormatter tesla_formatter_gui.py

echo "Build fertig: $ROOT/dist/TeslaUSBFormatter"
