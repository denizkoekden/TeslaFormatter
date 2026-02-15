#!/usr/bin/env python3
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from queue import Queue, Empty
from tkinter import Tk, ttk, StringVar, BooleanVar, IntVar, messagebox, Text, END

LABEL_LIGHT = "T_LIGHTSHOW"
LABEL_ASSET = "T_ASSETS"
LABEL_MUSIC = "T_MUSIK"
LABEL_DASH = "T_DASHCAM"

MIN_LIGHT_MB = 32
MIN_ASSET_MB = 32
MIN_MUSIC_GB = 1

DEFAULT_LIGHT_MB = 50
DEFAULT_ASSET_MB = 200
DEFAULT_MUSIC_GB = 25


@dataclass
class Disk:
    id: str
    device: str
    name: str
    size_bytes: int
    detail: str
    serial: str = ""


def human_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "?"
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.0f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} PB"


def run_cmd(cmd, check=True, capture=True, shell=False):
    result = subprocess.run(
        cmd,
        shell=shell,
        check=False,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if check and result.returncode != 0:
        stderr = (result.stderr or "").strip()
        stdout = (result.stdout or "").strip()
        msg = stderr or stdout or f"Command failed: {cmd}"
        raise RuntimeError(msg)
    return (result.stdout or "").strip()


def run_powershell(ps_command: str) -> str:
    cmd = ["powershell", "-NoProfile", "-Command", ps_command]
    return run_cmd(cmd, check=True, capture=True)


def is_admin() -> bool:
    system = platform.system().lower()
    if system == "windows":
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    else:
        return os.geteuid() == 0


def detect_linux_distro() -> dict:
    info = {"id": "", "id_like": ""}
    try:
        with open("/etc/os-release", "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                val = val.strip().strip('"')
                if key == "ID":
                    info["id"] = val.lower()
                elif key == "ID_LIKE":
                    info["id_like"] = val.lower()
    except Exception:
        pass
    return info


def linux_pkg_manager():
    info = detect_linux_distro()
    distro = info.get("id", "")
    like = info.get("id_like", "")
    if distro in {"debian", "ubuntu", "linuxmint"} or "debian" in like or "ubuntu" in like:
        return "apt"
    if distro in {"arch", "manjaro", "endeavouros"} or "arch" in like:
        return "pacman"
    if distro in {"fedora", "rhel", "centos"} or "fedora" in like or "rhel" in like:
        return "dnf"
    return None


def linux_missing_deps() -> list:
    required_cmds = ["lsblk", "parted", "mkfs.exfat", "mount"]
    missing = []
    for cmd in required_cmds:
        if shutil.which(cmd) is None:
            missing.append(cmd)
    return missing


def linux_install_command(missing_cmds: list, as_root: bool) -> str:
    if not missing_cmds:
        return ""
    manager = linux_pkg_manager()
    if manager is None:
        return ""

    pkg_map = {}
    if manager == "apt":
        pkg_map = {
            "lsblk": "util-linux",
            "mount": "util-linux",
            "parted": "parted",
            "mkfs.exfat": "exfatprogs",
        }
        base_cmd = "apt-get update && apt-get install -y"
    elif manager == "pacman":
        pkg_map = {
            "lsblk": "util-linux",
            "mount": "util-linux",
            "parted": "parted",
            "mkfs.exfat": "exfatprogs",
        }
        base_cmd = "pacman -Sy --needed"
    elif manager == "dnf":
        pkg_map = {
            "lsblk": "util-linux",
            "mount": "util-linux",
            "parted": "parted",
            "mkfs.exfat": "exfatprogs",
        }
        base_cmd = "dnf install -y"
    else:
        return ""

    pkgs = []
    for cmd in missing_cmds:
        pkg = pkg_map.get(cmd)
        if pkg:
            pkgs.append(pkg)
    pkgs = sorted(set(pkgs))
    if not pkgs:
        return ""

    cmd = f"{base_cmd} {' '.join(pkgs)}"
    if not as_root:
        cmd = f"sudo {cmd}"
    return cmd

def list_disks_mac() -> list:
    disks = []
    try:
        out = run_cmd(["diskutil", "list", "-plist", "external", "physical"])
        data = plistlib.loads(out.encode("utf-8"))
        for item in data.get("AllDisksAndPartitions", []):
            ident = item.get("DeviceIdentifier")
            if not ident:
                continue
            size = int(item.get("Size", 0))
            name = item.get("MediaName") or item.get("Content") or "External Disk"
            detail = item.get("DeviceLocation") or "External"
            serial = ""
            try:
                info_raw = run_cmd(["diskutil", "info", "-plist", f"/dev/{ident}"], check=False)
                if info_raw:
                    info = plistlib.loads(info_raw.encode("utf-8"))
                    serial = (
                        info.get("Serial Number")
                        or info.get("SerialNumber")
                        or info.get("Device / Media Serial Number")
                        or ""
                    )
                    name = info.get("MediaName") or name
                    size = int(info.get("TotalSize", size) or size)
                    detail = info.get("Protocol") or detail
            except Exception:
                pass
            disks.append(
                Disk(
                    id=ident,
                    device=f"/dev/{ident}",
                    name=name,
                    size_bytes=size,
                    detail=detail,
                    serial=serial,
                )
            )
    except Exception:
        out = run_cmd(["diskutil", "list", "external", "physical"], check=False)
        for line in out.splitlines():
            m = re.search(r"/dev/(disk\d+)", line)
            if m:
                ident = m.group(1)
                disks.append(
                    Disk(
                        id=ident,
                        device=f"/dev/{ident}",
                        name=ident,
                        size_bytes=0,
                        detail="External",
                    )
                )
    return disks


def list_disks_linux() -> list:
    disks = []
    out = run_cmd(["lsblk", "-J", "-b", "-o", "NAME,MODEL,SIZE,TRAN,RM,TYPE,SERIAL,WWN"])
    data = json.loads(out)
    for dev in data.get("blockdevices", []):
        if dev.get("type") != "disk":
            continue
        rm = dev.get("rm")
        tran = (dev.get("tran") or "").lower()
        if not (rm == 1 or tran in {"usb", "mmc"}):
            continue
        name = (dev.get("model") or dev.get("name") or "Disk").strip()
        size = int(dev.get("size", 0))
        serial = (dev.get("serial") or dev.get("wwn") or "").strip()
        disks.append(
            Disk(
                id=dev.get("name"),
                device=f"/dev/{dev.get('name')}",
                name=name,
                size_bytes=size,
                detail=tran or "removable",
                serial=serial,
            )
        )
    return disks


def list_disks_windows() -> list:
    ps = (
        "Get-Disk | "
        "Where-Object { $_.BusType -in @('USB','SD','MMC') -and -not $_.IsBoot -and -not $_.IsSystem } | "
        "Select-Object Number, FriendlyName, Size, BusType, SerialNumber, UniqueId | ConvertTo-Json"
    )
    out = run_powershell(ps)
    if not out:
        return []
    data = json.loads(out)
    if isinstance(data, dict):
        data = [data]
    disks = []
    for item in data:
        number = item.get("Number")
        if number is None:
            continue
        name = item.get("FriendlyName") or "USB Disk"
        size = int(item.get("Size", 0))
        detail = item.get("BusType") or "USB"
        serial = (item.get("SerialNumber") or item.get("UniqueId") or "")
        disks.append(
            Disk(
                id=str(number),
                device=str(number),
                name=name,
                size_bytes=size,
                detail=detail,
                serial=serial,
            )
        )
    return disks


def list_disks() -> list:
    system = platform.system().lower()
    if system == "darwin":
        return list_disks_mac()
    if system == "linux":
        return list_disks_linux()
    if system == "windows":
        return list_disks_windows()
    return []


def wait_for_paths(paths, timeout_s=10):
    end = time.time() + timeout_s
    while time.time() < end:
        if all(os.path.isdir(p) for p in paths):
            return True
        time.sleep(0.25)
    return False


def linux_part_path(dev: str, idx: int) -> str:
    if re.search(r"\d$", dev):
        return f"{dev}p{idx}"
    return f"{dev}{idx}"


def linux_find_mountpoints():
    out = run_cmd(["lsblk", "-J", "-o", "NAME,LABEL,MOUNTPOINT"])
    data = json.loads(out)
    mounts = {}

    def walk(nodes):
        for n in nodes:
            label = n.get("label")
            mnt = n.get("mountpoint")
            name = n.get("name")
            if label and mnt:
                mounts[label] = mnt
            if n.get("children"):
                walk(n["children"])

    walk(data.get("blockdevices", []))
    return mounts


def format_exfat_linux(devpath: str, label: str):
    try:
        run_cmd(["mkfs.exfat", "-n", label, devpath])
    except RuntimeError:
        run_cmd(["mkfs.exfat", "-L", label, devpath])


def partition_mac(disk_id, light_mb, assets_mb, music_gb, make_assets, log):
    log(f"Unmount {disk_id}...")
    run_cmd(["diskutil", "unmountDisk", "force", f"/dev/{disk_id}"], check=False)

    cmd = ["diskutil", "partitionDisk", f"/dev/{disk_id}", "GPT"]
    cmd += ["ExFAT", LABEL_LIGHT, f"{light_mb}M"]
    if make_assets:
        cmd += ["ExFAT", LABEL_ASSET, f"{assets_mb}M"]
    cmd += ["ExFAT", LABEL_MUSIC, f"{music_gb}G"]
    cmd += ["ExFAT", LABEL_DASH, "R"]

    log("Partitionieren...")
    run_cmd(cmd)

    labels = [LABEL_LIGHT, LABEL_MUSIC, LABEL_DASH]
    if make_assets:
        labels.append(LABEL_ASSET)
    paths = [f"/Volumes/{l}" for l in labels]
    log("Warte auf Mounts...")
    if not wait_for_paths(paths, timeout_s=20):
        raise RuntimeError("Volumes wurden nicht automatisch gemountet. Bitte manuell mounten und erneut versuchen.")
    return {l: f"/Volumes/{l}" for l in labels}


def partition_linux(dev, light_mb, assets_mb, music_gb, make_assets, log):
    log("GPT Label erstellen...")
    run_cmd(["parted", "-s", dev, "mklabel", "gpt"])

    start = 1
    end_light = start + light_mb
    cmds = [
        ["parted", "-s", dev, "mkpart", "primary", "exfat", f"{start}MiB", f"{end_light}MiB"],
    ]

    start = end_light
    if make_assets:
        end_assets = start + assets_mb
        cmds.append(["parted", "-s", dev, "mkpart", "primary", "exfat", f"{start}MiB", f"{end_assets}MiB"])
        start = end_assets

    music_mb = music_gb * 1024
    end_music = start + music_mb
    cmds.append(["parted", "-s", dev, "mkpart", "primary", "exfat", f"{start}MiB", f"{end_music}MiB"])
    start = end_music

    cmds.append(["parted", "-s", dev, "mkpart", "primary", "exfat", f"{start}MiB", "100%"])

    log("Partitionen erstellen...")
    for c in cmds:
        run_cmd(c)

    if shutil.which("partprobe"):
        run_cmd(["partprobe", dev], check=False)
    if shutil.which("udevadm"):
        run_cmd(["udevadm", "settle"], check=False)

    part_paths = []
    idx = 1
    part_paths.append((LABEL_LIGHT, linux_part_path(dev, idx)))
    idx += 1
    if make_assets:
        part_paths.append((LABEL_ASSET, linux_part_path(dev, idx)))
        idx += 1
    part_paths.append((LABEL_MUSIC, linux_part_path(dev, idx)))
    idx += 1
    part_paths.append((LABEL_DASH, linux_part_path(dev, idx)))

    log("Formatiere exFAT...")
    for label, path in part_paths:
        format_exfat_linux(path, label)

    mounts = linux_find_mountpoints()
    result = {}
    log("Mounten...")
    for label, path in part_paths:
        if label in mounts:
            result[label] = mounts[label]
            continue
        mnt = f"/mnt/{label}"
        os.makedirs(mnt, exist_ok=True)
        run_cmd(["mount", path, mnt])
        result[label] = mnt
    return result


def partition_windows(disk_number, light_mb, assets_mb, music_gb, make_assets, log):
    log("Disk wird geloescht...")
    run_powershell(
        f"Get-Disk -Number {disk_number} | Clear-Disk -RemoveData -Confirm:$false"
    )
    run_powershell(
        f"Initialize-Disk -Number {disk_number} -PartitionStyle GPT"
    )

    def new_part_and_format(size_bytes, label, use_max=False):
        if use_max:
            ps = (
                f"$p=New-Partition -DiskNumber {disk_number} -UseMaximumSize -AssignDriveLetter;"
                f"Format-Volume -Partition $p -FileSystem exFAT -NewFileSystemLabel '{label}' -Confirm:$false -Force | Out-Null;"
                f"$p.DriveLetter"
            )
        else:
            ps = (
                f"$p=New-Partition -DiskNumber {disk_number} -Size {size_bytes} -AssignDriveLetter;"
                f"Format-Volume -Partition $p -FileSystem exFAT -NewFileSystemLabel '{label}' -Confirm:$false -Force | Out-Null;"
                f"$p.DriveLetter"
            )
        return run_powershell(ps).strip()

    result = {}
    log("Partitionen erstellen...")
    light_bytes = light_mb * 1024 * 1024
    result[LABEL_LIGHT] = f"{new_part_and_format(light_bytes, LABEL_LIGHT)}:/"

    if make_assets:
        assets_bytes = assets_mb * 1024 * 1024
        result[LABEL_ASSET] = f"{new_part_and_format(assets_bytes, LABEL_ASSET)}:/"

    music_bytes = music_gb * 1024 * 1024 * 1024
    result[LABEL_MUSIC] = f"{new_part_and_format(music_bytes, LABEL_MUSIC)}:/"

    result[LABEL_DASH] = f"{new_part_and_format(0, LABEL_DASH, use_max=True)}:/"

    return result


def create_folders(mounts, make_assets, log):
    log("Ordnerstruktur anlegen...")
    os.makedirs(os.path.join(mounts[LABEL_LIGHT], "LightShow"), exist_ok=True)

    if make_assets:
        os.makedirs(os.path.join(mounts[LABEL_ASSET], "Boombox"), exist_ok=True)
        os.makedirs(os.path.join(mounts[LABEL_ASSET], "LicensePlate"), exist_ok=True)
        os.makedirs(os.path.join(mounts[LABEL_ASSET], "Wraps"), exist_ok=True)

    os.makedirs(os.path.join(mounts[LABEL_MUSIC], "Musik"), exist_ok=True)
    os.makedirs(os.path.join(mounts[LABEL_DASH], "TeslaCam"), exist_ok=True)


def partition_and_prepare(disk: Disk, light_mb, assets_mb, music_gb, make_assets, log):
    system = platform.system().lower()
    if system == "darwin":
        mounts = partition_mac(disk.id, light_mb, assets_mb, music_gb, make_assets, log)
    elif system == "linux":
        mounts = partition_linux(disk.device, light_mb, assets_mb, music_gb, make_assets, log)
    elif system == "windows":
        mounts = partition_windows(disk.id, light_mb, assets_mb, music_gb, make_assets, log)
    else:
        raise RuntimeError("Nicht unterstuetztes Betriebssystem.")

    create_folders(mounts, make_assets, log)
    return mounts


class TeslaFormatterApp:
    def __init__(self, root: Tk):
        self.root = root
        self.root.title("Tesla USB Formatter")
        self.root.geometry("720x560")

        self.disk_var = StringVar()
        self.light_mb_var = IntVar(value=DEFAULT_LIGHT_MB)
        self.assets_mb_var = IntVar(value=DEFAULT_ASSET_MB)
        self.music_gb_var = IntVar(value=DEFAULT_MUSIC_GB)
        self.make_assets_var = BooleanVar(value=True)
        self.confirm_var = StringVar()

        self.disks = []
        self.log_queue = Queue()
        self.linux_deps_checked = False

        self._init_style()
        self.use_wizard = messagebox.askyesno(
            "Modus",
            "Gefuehrten Wizard verwenden?\n\nJa = Wizard\nNein = Erweitert",
        )
        if self.use_wizard:
            self._build_ui_wizard()
        else:
            self._build_ui_advanced()
        self.refresh_disks()
        self._poll_log()

    def _init_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Header.TLabel", font=("Helvetica", 18, "bold"))
        style.configure("Subheader.TLabel", font=("Helvetica", 11))

    def _build_ui_advanced(self):
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        title = ttk.Label(main, text="Tesla USB Formatter", style="Header.TLabel")
        title.pack(anchor="w")

        subtitle = ttk.Label(
            main,
            text="Erstellt die benoetigten Tesla-Partitionen auf einem USB-Stick.",
            style="Subheader.TLabel",
        )
        subtitle.pack(anchor="w", pady=(2, 10))

        disk_frame = ttk.LabelFrame(main, text="Datentraeger")
        disk_frame.pack(fill="x", pady=6)

        self.disk_combo = ttk.Combobox(disk_frame, textvariable=self.disk_var, state="readonly")
        self.disk_combo.pack(side="left", fill="x", expand=True, padx=6, pady=6)
        ttk.Button(disk_frame, text="Aktualisieren", command=self.refresh_disks).pack(side="left", padx=6)

        size_frame = ttk.LabelFrame(main, text="Groessen")
        size_frame.pack(fill="x", pady=6)

        row1 = ttk.Frame(size_frame)
        row1.pack(fill="x", pady=4)
        ttk.Label(row1, text="Lightshow (MB)").pack(side="left")
        ttk.Entry(row1, textvariable=self.light_mb_var, width=10).pack(side="left", padx=6)
        ttk.Label(row1, text=f"Min {MIN_LIGHT_MB} MB").pack(side="left")

        row2 = ttk.Frame(size_frame)
        row2.pack(fill="x", pady=4)
        ttk.Checkbutton(row2, text="Assets-Partition erstellen", variable=self.make_assets_var, command=self._toggle_assets).pack(side="left")
        ttk.Label(row2, text="Assets (MB)").pack(side="left", padx=(16, 0))
        self.assets_entry = ttk.Entry(row2, textvariable=self.assets_mb_var, width=10)
        self.assets_entry.pack(side="left", padx=6)
        ttk.Label(row2, text=f"Min {MIN_ASSET_MB} MB").pack(side="left")

        row3 = ttk.Frame(size_frame)
        row3.pack(fill="x", pady=4)
        ttk.Label(row3, text="Musik (GB)").pack(side="left")
        ttk.Entry(row3, textvariable=self.music_gb_var, width=10).pack(side="left", padx=6)
        ttk.Label(row3, text=f"Min {MIN_MUSIC_GB} GB").pack(side="left")

        warn_frame = ttk.LabelFrame(main, text="Warnung")
        warn_frame.pack(fill="x", pady=6)
        warn_text = (
            "ACHTUNG: Der ausgewaehlte Datentraeger wird KOMPLETT GELOESCHT.\n"
            "Zum Bestaetigen tippe exakt: ERASE"
        )
        ttk.Label(warn_frame, text=warn_text, foreground="#b00020").pack(anchor="w", padx=6, pady=6)
        ttk.Entry(warn_frame, textvariable=self.confirm_var).pack(fill="x", padx=6, pady=(0, 6))

        action_frame = ttk.Frame(main)
        action_frame.pack(fill="x", pady=6)
        self.start_button = ttk.Button(action_frame, text="Partitionieren", command=self.start_partition)
        self.start_button.pack(side="left")

        log_frame = ttk.LabelFrame(main, text="Protokoll")
        log_frame.pack(fill="both", expand=True, pady=6)
        self.log_text = Text(log_frame, height=12, state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=6, pady=6)

    def _build_ui_wizard(self):
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        title = ttk.Label(main, text="Tesla USB Formatter", style="Header.TLabel")
        title.pack(anchor="w")
        subtitle = ttk.Label(
            main,
            text="Gefuehrter Assistent fuer die USB-Partitionierung.",
            style="Subheader.TLabel",
        )
        subtitle.pack(anchor="w", pady=(2, 10))

        self.step_title = ttk.Label(main, text="", style="Subheader.TLabel")
        self.step_title.pack(anchor="w", pady=(0, 6))

        steps_container = ttk.Frame(main)
        steps_container.pack(fill="both", expand=True)

        self.step_frames = []
        self.step_index = 0

        # Schritt 1: Datentraeger
        step1 = ttk.Frame(steps_container)
        disk_frame = ttk.LabelFrame(step1, text="Datentraeger auswaehlen")
        disk_frame.pack(fill="x", pady=6)
        self.disk_combo = ttk.Combobox(disk_frame, textvariable=self.disk_var, state="readonly")
        self.disk_combo.pack(side="left", fill="x", expand=True, padx=6, pady=6)
        ttk.Button(disk_frame, text="Aktualisieren", command=self.refresh_disks).pack(side="left", padx=6)
        self.step_frames.append(step1)

        # Schritt 2: Groessen
        step2 = ttk.Frame(steps_container)
        size_frame = ttk.LabelFrame(step2, text="Groessen festlegen")
        size_frame.pack(fill="x", pady=6)

        row1 = ttk.Frame(size_frame)
        row1.pack(fill="x", pady=4)
        ttk.Label(row1, text="Lightshow (MB)").pack(side="left")
        ttk.Entry(row1, textvariable=self.light_mb_var, width=10).pack(side="left", padx=6)
        ttk.Label(row1, text=f"Min {MIN_LIGHT_MB} MB").pack(side="left")

        row2 = ttk.Frame(size_frame)
        row2.pack(fill="x", pady=4)
        ttk.Checkbutton(row2, text="Assets-Partition erstellen", variable=self.make_assets_var, command=self._toggle_assets).pack(side="left")
        ttk.Label(row2, text="Assets (MB)").pack(side="left", padx=(16, 0))
        self.assets_entry = ttk.Entry(row2, textvariable=self.assets_mb_var, width=10)
        self.assets_entry.pack(side="left", padx=6)
        ttk.Label(row2, text=f"Min {MIN_ASSET_MB} MB").pack(side="left")

        row3 = ttk.Frame(size_frame)
        row3.pack(fill="x", pady=4)
        ttk.Label(row3, text="Musik (GB)").pack(side="left")
        ttk.Entry(row3, textvariable=self.music_gb_var, width=10).pack(side="left", padx=6)
        ttk.Label(row3, text=f"Min {MIN_MUSIC_GB} GB").pack(side="left")
        self.step_frames.append(step2)

        # Schritt 3: Bestaetigung
        step3 = ttk.Frame(steps_container)
        warn_frame = ttk.LabelFrame(step3, text="Warnung")
        warn_frame.pack(fill="x", pady=6)
        warn_text = (
            "ACHTUNG: Der ausgewaehlte Datentraeger wird KOMPLETT GELOESCHT.\n"
            "Zum Bestaetigen tippe exakt: ERASE"
        )
        ttk.Label(warn_frame, text=warn_text, foreground="#b00020").pack(anchor="w", padx=6, pady=6)
        ttk.Entry(warn_frame, textvariable=self.confirm_var).pack(fill="x", padx=6, pady=(0, 6))

        action_frame = ttk.Frame(step3)
        action_frame.pack(fill="x", pady=6)
        self.start_button = ttk.Button(action_frame, text="Partitionieren", command=self.start_partition)
        self.start_button.pack(side="left")

        log_frame = ttk.LabelFrame(step3, text="Protokoll")
        log_frame.pack(fill="both", expand=True, pady=6)
        self.log_text = Text(log_frame, height=10, state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=6, pady=6)
        self.step_frames.append(step3)

        for frame in self.step_frames:
            frame.pack_forget()
        self.step_frames[0].pack(fill="both", expand=True)
        self._update_step_title()

        nav = ttk.Frame(main)
        nav.pack(fill="x", pady=(6, 0))
        self.back_button = ttk.Button(nav, text="Zurueck", command=self._prev_step)
        self.back_button.pack(side="left")
        self.next_button = ttk.Button(nav, text="Weiter", command=self._next_step)
        self.next_button.pack(side="right")
        self._update_nav_buttons()

    def _update_step_title(self):
        titles = ["Schritt 1/3: Datentraeger", "Schritt 2/3: Groessen", "Schritt 3/3: Bestaetigung"]
        self.step_title.configure(text=titles[self.step_index])

    def _update_nav_buttons(self):
        self.back_button.configure(state="normal" if self.step_index > 0 else "disabled")
        self.next_button.configure(state="normal" if self.step_index < len(self.step_frames) - 1 else "disabled")

    def _next_step(self):
        if self.step_index >= len(self.step_frames) - 1:
            return
        if self.step_index == 0 and self.disk_combo.current() < 0:
            messagebox.showerror("Fehler", "Bitte einen Datentraeger auswaehlen.")
            return
        self.step_frames[self.step_index].pack_forget()
        self.step_index += 1
        self.step_frames[self.step_index].pack(fill="both", expand=True)
        self._update_step_title()
        self._update_nav_buttons()

    def _prev_step(self):
        if self.step_index <= 0:
            return
        self.step_frames[self.step_index].pack_forget()
        self.step_index -= 1
        self.step_frames[self.step_index].pack(fill="both", expand=True)
        self._update_step_title()
        self._update_nav_buttons()

    def _toggle_assets(self):
        state = "normal" if self.make_assets_var.get() else "disabled"
        self.assets_entry.configure(state=state)

    def log(self, msg: str):
        self.log_queue.put(msg)

    def _poll_log(self):
        try:
            while True:
                msg = self.log_queue.get_nowait()
                self.log_text.configure(state="normal")
                self.log_text.insert(END, msg + "\n")
                self.log_text.see(END)
                self.log_text.configure(state="disabled")
        except Empty:
            pass
        self.root.after(100, self._poll_log)

    def _run_install_command(self, cmd: str):
        self.log(f"Installiere Abhaengigkeiten: {cmd}")
        try:
            run_cmd(cmd, check=True, capture=False, shell=True)
            self.log("Installation abgeschlossen.")
            return True
        except Exception as e:
            self.log(f"Fehler bei der Installation: {e}")
            return False

    def check_linux_deps(self) -> bool:
        if platform.system().lower() != "linux":
            return True
        if self.linux_deps_checked:
            return True

        missing = linux_missing_deps()
        if not missing:
            self.linux_deps_checked = True
            return True

        missing_list = ", ".join(missing)
        install_cmd = linux_install_command(missing, as_root=is_admin())
        if not install_cmd:
            messagebox.showerror(
                "Fehlende Abhaengigkeiten",
                f"Fehlend: {missing_list}\n"
                "Bitte installiere die benoetigten Pakete manuell und starte das Tool erneut.",
            )
            return False

        if messagebox.askyesno(
            "Fehlende Abhaengigkeiten",
            f"Fehlend: {missing_list}\n\nJetzt automatisch installieren?",
        ):
            if not is_admin():
                messagebox.showerror(
                    "Rechte erforderlich",
                    "Bitte als root starten oder fuehre folgenden Befehl aus:\n"
                    f"{install_cmd}",
                )
                return False
            ok = self._run_install_command(install_cmd)
            if not ok:
                messagebox.showerror(
                    "Installation fehlgeschlagen",
                    "Die automatische Installation ist fehlgeschlagen.\n"
                    "Bitte installiere die Pakete manuell und starte das Tool erneut.",
                )
                return False
            missing = linux_missing_deps()
            if missing:
                messagebox.showerror(
                    "Abhaengigkeiten fehlen",
                    f"Fehlend: {', '.join(missing)}\n"
                    "Bitte installiere die Pakete manuell und starte das Tool erneut.",
                )
                return False
            self.linux_deps_checked = True
            return True

        messagebox.showinfo(
            "Manuelle Installation",
            "Bitte installiere die benoetigten Pakete manuell und starte das Tool erneut.\n"
            f"Befehl: {install_cmd}",
        )
        return False

    def refresh_disks(self):
        if not self.check_linux_deps():
            self.disks = []
            self.disk_combo["values"] = []
            self.disk_var.set("")
            return
        try:
            self.disks = list_disks()
        except Exception as e:
            messagebox.showerror("Fehler", f"Datentraeger konnten nicht geladen werden: {e}")
            self.disks = []

        values = []
        for d in self.disks:
            size = human_size(d.size_bytes)
            serial = f"  -  {d.serial}" if d.serial else ""
            values.append(f"{d.id}  -  {d.name}  -  {size}  -  {d.detail}{serial}")

        self.disk_combo["values"] = values
        if values:
            self.disk_combo.current(0)
            self.disk_var.set(values[0])
        else:
            self.disk_var.set("")

    def start_partition(self):
        if not is_admin():
            messagebox.showerror(
                "Rechte erforderlich",
                "Bitte als Administrator/root starten.\n\n"
                "macOS/Linux: mit sudo starten\n"
                "Windows: PowerShell als Administrator oeffnen",
            )
            return
        if not self.check_linux_deps():
            return

        if not self.disks:
            messagebox.showerror("Fehler", "Kein Datentraeger gefunden.")
            return

        if self.confirm_var.get().strip() != "ERASE":
            messagebox.showerror("Bestaetigung fehlt", "Bitte exakt 'ERASE' eingeben.")
            return

        try:
            light_mb = int(self.light_mb_var.get())
            assets_mb = int(self.assets_mb_var.get())
            music_gb = int(self.music_gb_var.get())
        except Exception:
            messagebox.showerror("Fehler", "Bitte gueltige Zahlen eingeben.")
            return

        if light_mb < MIN_LIGHT_MB:
            messagebox.showerror("Fehler", f"Lightshow muss >= {MIN_LIGHT_MB} MB sein.")
            return
        if self.make_assets_var.get() and assets_mb < MIN_ASSET_MB:
            messagebox.showerror("Fehler", f"Assets muss >= {MIN_ASSET_MB} MB sein.")
            return
        if music_gb < MIN_MUSIC_GB:
            messagebox.showerror("Fehler", f"Musik muss >= {MIN_MUSIC_GB} GB sein.")
            return

        selected_index = self.disk_combo.current()
        if selected_index < 0:
            messagebox.showerror("Fehler", "Bitte einen Datentraeger auswaehlen.")
            return
        disk = self.disks[selected_index]
        if disk.size_bytes:
            required_mb = light_mb + (assets_mb if self.make_assets_var.get() else 0) + (music_gb * 1024)
            required_bytes = required_mb * 1024 * 1024
            if required_bytes >= disk.size_bytes:
                messagebox.showerror(
                    "Fehler",
                    "Die gewaehlten Groessen passen nicht auf den Datentraeger.",
                )
                return

        if not messagebox.askyesno(
            "Letzte Warnung",
            f"Wirklich {disk.id} ({disk.name}) vollstaendig loeschen und partitionieren?",
        ):
            return

        self.start_button.configure(state="disabled")
        self.log_text.configure(state="normal")
        self.log_text.delete(1.0, END)
        self.log_text.configure(state="disabled")

        def worker():
            try:
                self.log("Starte...")
                mounts = partition_and_prepare(
                    disk,
                    light_mb,
                    assets_mb,
                    music_gb,
                    self.make_assets_var.get(),
                    self.log,
                )
                self.log("FERTIG OK")
                if self.make_assets_var.get():
                    self.log(
                        f"WICHTIG: Lege LockChime.wav in den Root von {LABEL_ASSET}: {mounts.get(LABEL_ASSET)}"
                    )
                else:
                    self.log("Hinweis: Assets-Partition wurde nicht erstellt.")
                messagebox.showinfo("Fertig", "Partitionierung abgeschlossen.")
            except Exception as e:
                self.log(f"Fehler: {e}")
                messagebox.showerror("Fehler", str(e))
            finally:
                self.start_button.configure(state="normal")
                self.confirm_var.set("")

        threading.Thread(target=worker, daemon=True).start()


def main():
    root = Tk()
    app = TeslaFormatterApp(root)
    app._toggle_assets()
    root.mainloop()


if __name__ == "__main__":
    main()
