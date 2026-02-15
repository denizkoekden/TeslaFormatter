# Tesla USB Formatter (GUI)

Plattformunabhaengiges GUI-Tool fuer das Erstellen der Tesla-USB-Partitionen auf **Linux (Intel/ARM)**, **Windows (Intel/ARM)** und **macOS (Intel/ARM)**. Mit Codex gebaut.

## Funktionen

- Erstellt die Partitionen `T_LIGHTSHOW`, `T_ASSETS` (optional), `T_MUSIK`, `T_DASHCAM`
- Formatiert exFAT und legt die Ordnerstruktur an
- Sicherheitsabfrage mit `ERASE`

## Voraussetzungen

### macOS

- `python3` (mit Tkinter)
- `diskutil` (bereits enthalten)

### Linux

- `python3`
- Tkinter: `python3-tk`
- Partitionierungstools: `parted`, `exfatprogs` (liefert `mkfs.exfat`)

Beispiel (Debian/Ubuntu):

```bash
sudo apt-get install -y python3-tk parted exfatprogs
```

### Windows

- Python 3.9+ (mit Tkinter)
- Ausfuehrung in **PowerShell als Administrator**

## Start

### macOS / Linux

```bash
sudo python3 /Users/denizkokden/Private-Repos/TeslaFormatter/tesla_formatter_gui.py
```

### Windows (PowerShell als Administrator)

```powershell
python C:\path\to\TeslaFormatter\tesla_formatter_gui.py
```

## Wichtige Hinweise

- **Der ausgewaehlte Datentraeger wird vollstaendig geloescht.**
- Fuer Linux kann der Auto-Mount je nach Desktop-Umgebung variieren. Das Tool versucht ggf. selbst zu mounten.
- Auf Windows wird `diskpart` nicht verwendet, sondern PowerShell-Cmdlets (`Get-Disk`, `New-Partition`, `Format-Volume`).
- Beim Start kannst du zwischen gefuehrtem Wizard und erweitertem Modus waehlen.

## Linux Dependencies

Wenn unter Linux benoetigte Tools fehlen, bietet die App eine automatische Installation an (Arch, Ubuntu, Debian, Linux Mint, Fedora).
Falls das nicht klappt, musst du die Pakete manuell installieren.

## Packaging

Siehe `/Users/denizkokden/Private-Repos/TeslaFormatter/packaging/README.md`

## CI Builds

Der GitHub Actions Workflow erstellt native Binaries und laedt sie als Artifacts hoch.
Hinweis: GitHub-Hosted Runner sind x64. Fuer ARM-Binaries brauchst du Self-Hosted Runner auf der Ziel-Architektur.
Release-Builds werden beim Tag `v*` erstellt und als GitHub Release veroeffentlicht.

## Ordnerstruktur

- `T_LIGHTSHOW/LightShow`
- `T_ASSETS/Boombox`, `T_ASSETS/LicensePlate`, `T_ASSETS/Wraps`
- `T_MUSIK/Musik`
- `T_DASHCAM/TeslaCam`

Wenn die Assets-Partition erstellt wurde, muss `LockChime.wav` manuell in den Root von `T_ASSETS` gelegt werden.
