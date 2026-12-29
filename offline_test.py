"""Use an isolated, network-disabled 470 to read a synthetic shelf and catalog."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
import zlib

from PIL import Image

from cache import Card, Counts
from capture import ROOT, require
from runtime import Reader
from media import format_card, seed_card, WEREAD


def key(value):
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def snapshot(path, kind, rows):
    lines = [json.dumps(row, separators=(",", ":"), ensure_ascii=False).encode() for row in rows]
    crc = zlib.crc32(b"".join(lines))
    header = json.dumps(dict(schema=1, kind=kind, rows=len(rows))).encode()
    path.write_bytes(b"\n".join([header, *lines, b'{"crc":"%08x"}' % crc, b""]))


def prepare(out, chapters=(), customize=None, *, open_catalog=False):
    csv = out / "fixture.csv"
    csv.write_text(f"""key,type,encoding,value
ui_cn,namespace,,
setup_done,data,i32,0
reader,namespace,,
wr_flags,data,i32,{6 if open_catalog else 2}
weread,namespace,,
vid,data,string,offline-fixture
access_token,data,string,not-a-real-session
user_name,data,string,离线测试
""")
    subprocess.run([sys.executable, "-m", "esp_idf_nvs_partition_gen", "generate",
                    csv.name, "settings.bin", "0x4000"], cwd=out, check=True)
    root = out / "files"
    seed_card(root)
    folder = root / WEREAD / key("offline-fixture")
    folder.mkdir(parents=True)
    snapshot(folder / "shelf.jsonl", "shelf", [
        dict(id="demo", title="模拟器测试用书", author="本地样例", cover="", version=1, count=2, progress=42)])
    snapshot(folder / f"toc-{key('demo|1')}.jsonl", "catalog", [
        dict(title="第一章 虚拟墨水屏", uid=1, index=1, level=1, paid=False),
        dict(title="第二章 离线模式", uid=2, index=2, level=1, paid=False)])
    for uid, text in enumerate(chapters, start=1):
        payload = text.encode("utf-8")
        data = struct.pack("<4sII", b"WRT1", len(payload), zlib.crc32(payload)) + payload
        (folder / f"ch-{key('demo|1')}-{uid}.wrt").write_bytes(data)
    if customize:
        customize(folder)
    format_card(root, out / "sdcard.img")


def verify(reader):
    log = reader.out / "uart.log"
    for name, tap, box in [
        ("home", 660, (0, 520, 684, 1070)),
        ("offline-shelf", 355, (0, 64, 684, 1216)),
        ("offline-catalog", None, (0, 64, 684, 1216)),
    ]:
        # Single-slot firmware uses a smaller font pack without the bold
        # title face. Compare the complete page for its own profile.
        suffix = "-single" if reader.user_font_region and name != "home" else ""
        with Image.open(ROOT / "docs" / f"{name}{suffix}.png") as ref:
            expected = ref.crop(box).tobytes()
        deadline = time.monotonic() + 90
        frame = None
        while time.monotonic() < deadline:
            if not reader.errors.empty():
                raise RuntimeError(reader.errors.get())
            while not reader.frames.empty():
                frame = reader.frames.get()
            if (frame and frame.crop(box).tobytes() == expected and
                    b"board ready display=ok sd=ok" in log.read_bytes()):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError(f"Timed out waiting for {name}")
        print(f"Verified {name}", flush=True)
        if tap:
            if name == "home":
                time.sleep(1)
            reader.touch.post("down", 341, tap)
            reader.touch.post("up")
    require(b"WifiStation: Got IP:" not in log.read_bytes(), "Unexpected network connection")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="metalio-offline-") as tmp:
        out = Path(tmp).resolve()
        prepare(out, open_catalog=True)
        reader = Reader(args.build, offline=True, out=out)
        try:
            reader.start()
            verify(reader)
        finally:
            reader.close()
        require(Card(out / "sdcard.img").counts() == Counts(1, 1, 1, 2), "Unexpected SD contents")


if __name__ == "__main__":
    main()
