"""Virtual Wi-Fi and a private FAT16 card shared by online/offline boots."""
import argparse
import fcntl
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

SSID, PASSWORD = "Metalio-Sim", "virtual-470"
SETTINGS = Path("metalio/e-ink/settings")
FONTS_TTF = Path("metalio/e-ink/fonts_ttf")
WEREAD = Path("weread")
CARD_SIZE = 24 * 1024 * 1024


def seed_card(root):
    settings = root / SETTINGS
    settings.mkdir(parents=True, exist_ok=True)
    config = {"version": 1, "networks": [{"ssid": SSID, "password": PASSWORD}]}
    (settings / "wificonfig.json").write_text(json.dumps(config) + "\n", encoding="utf-8")


def format_card(root, path):
    idf = Path(os.environ.get("IDF_PATH", Path.home() / "esp/v6.1"))
    generator = idf / "components/fatfs/fatfsgen.py"
    if not generator.is_file():
        raise RuntimeError("Set IDF_PATH to ESP-IDF 6.1 to create the SD image")
    subprocess.run([sys.executable, generator, root, "--output_file", path,
                    "--partition_size", str(CARD_SIZE), "--sector_size", "512",
                    "--sectors_per_cluster", "1", "--fat_count", "2",
                    "--long_name_support", "--fat_type", "16"], check=True)
    # IDF 6.1 gives the top-level '..' entry cluster 1. FAT16 requires 0.
    # Normalize only freshly generated volumes, never an existing user's card.
    if sys.platform == "darwin":
        subprocess.run(["/sbin/fsck_msdos", "-y", path], check=True, capture_output=True)


def card(out):
    path = out / "sdcard.img"
    if not path.exists():
        with TemporaryDirectory(dir=out) as tmp:
            root = Path(tmp) / "files"
            seed_card(root)
            image = Path(tmp) / "card.img"
            format_card(root, image)
            image.chmod(0o600)
            # Install a complete volume without ever replacing a user's card.
            if image.stat().st_size != CARD_SIZE:
                raise RuntimeError("Incomplete SD image")
            os.link(image, path)
    if path.stat().st_size != CARD_SIZE:
        raise RuntimeError(f"Unexpected SD image size, preserving {path}")
    return path


def resolver(path=Path("/etc/resolv.conf")):
    # esp-emu 1.6 cannot forward IPv4 guest DNS to a host IPv6 resolver.
    override = os.environ.get("METALIO_DNS")
    if override:
        return IPv4Address(override)
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) >= 2 and fields[0] == "nameserver":
            try:
                return IPv4Address(fields[1])
            except ValueError:
                continue


def peripherals(out, fresh, offline):
    net = "user,net=10.0.2.0/24"
    if fresh:
        return ["--net", net + ",restrict=yes"]
    if offline:
        net += ",restrict=yes"
    elif dns := resolver():
        net += f",dns={dns}"
    # Hide the saved SSID as well as restricting traffic. The guest must
    # observe a disconnected station to select its offline code path.
    return ["--net", net, "--sd", card(out), "--wifi-ssid", "Metalio-Offline" if offline else SSID,
            "--wifi-password", PASSWORD, "--wifi-auth", "wpa2-psk"]


def install_font(out, font_path):
    """Copy a .ttf/.otf font into metalio/e-ink/fonts_ttf/ on an existing or new SD image."""
    src = Path(font_path).expanduser().resolve()
    if not src.is_file() or src.suffix.lower() not in (".ttf", ".otf"):
        raise ValueError(f"Unsupported font file: {font_path}")
    if sys.platform != "darwin":
        raise RuntimeError("Direct SD image font installation requires macOS hdiutil")
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Close the running simulator before installing fonts.")
        image = card(out)
        with TemporaryDirectory(prefix="metalio-mnt-") as mnt:
            res = subprocess.run(
                ["/usr/bin/hdiutil", "attach", "-imagekey", "diskimage-class=CRawDiskImage",
                 "-nobrowse", "-plist", "-mountpoint", mnt, str(image)],
                check=True, capture_output=True,
            )
            plist = plistlib.loads(res.stdout)
            dev = next((e["dev-entry"] for e in plist.get("system-entities", []) if "dev-entry" in e), None)
            try:
                dest_dir = Path(mnt) / FONTS_TTF
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / src.name
                need = src.stat().st_size - (dest.stat().st_size if dest.exists() else 0)
                free = shutil.disk_usage(mnt).free
                if need > free:
                    raise RuntimeError(f"Not enough space on virtual SD ({free // 1024} KiB free)")
                with src.open("rb") as fin, dest.open("wb") as fout:
                    shutil.copyfileobj(fin, fout, 1024 * 1024)
                for dot in dest_dir.glob("._*"):
                    dot.unlink(missing_ok=True)
            finally:
                subprocess.run(["/usr/bin/hdiutil", "detach", dev or mnt], check=True, capture_output=True)
    return src.name, src.stat().st_size


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Manage the simulator virtual SD card.")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "out/live")
    parser.add_argument("--install-font", type=Path, required=True)
    args = parser.parse_args()
    name, size = install_font(args.out, args.install_font)
    print(f"已安装字体 {name} ({size / (1024 * 1024):.2f} MiB) 到 {args.out / 'sdcard.img'}")
