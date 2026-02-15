# Packaging (PyInstaller)

Dieser Workflow baut native Binaries fuer macOS, Windows und Linux.

Hinweis: Baue auf der Ziel-Architektur (Intel vs ARM), da PyInstaller keine Cross-Arch-Builds erzeugt.

## Voraussetzungen

- Python 3.9+
- PyInstaller (`python -m pip install pyinstaller`)

## Linux

```bash
./packaging/build_linux.sh
```

## macOS

```bash
./packaging/build_macos.sh
```

## Windows (PowerShell)

```powershell
.\packaging\build_windows.ps1
```

## Output

- `dist/TeslaUSBFormatter` (Linux/macOS)
- `dist/TeslaUSBFormatter.exe` (Windows)

## Optional: Virtualenv

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip pyinstaller
```

## CI / Self-Hosted ARM

Der Workflow in `.github/workflows/build.yml` baut x64 auf GitHub-Hosted Runnern und ARM64 auf Self-Hosted Runnern.

Erwartete Runner-Labels:

- `self-hosted`, `linux`, `arm64`
- `self-hosted`, `macos`, `arm64`
- `self-hosted`, `windows`, `arm64`

Self-Hosted Voraussetzungen:

- Python 3.11+ im PATH (`python3` oder `python`)
- pip
- Tkinter
- macOS: Xcode Command Line Tools (fuer codesign/notary)
- Windows: Windows SDK (fuer signtool)

## Code Signing (optional)

Wenn die Secrets gesetzt sind, signiert der CI-Workflow automatisch.

macOS Secrets:

- `MACOS_CERT_B64` (base64 der .p12)
- `MACOS_CERT_PASSWORD`
- `MACOS_SIGNING_IDENTITY` (z.B. `Developer ID Application: ...`)
- `MACOS_NOTARY_APPLE_ID`
- `MACOS_NOTARY_PASSWORD`
- `MACOS_TEAM_ID`

Windows Secrets:

- `WIN_CERT_B64` (base64 der .pfx)
- `WIN_CERT_PASSWORD`
