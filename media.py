"""Virtual Wi-Fi and a private FAT16 card shared by online/offline boots."""
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

SSID, PASSWORD = "Metalio-Sim", "virtual-470"
SETTINGS = Path("metalio/e-ink/settings")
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
