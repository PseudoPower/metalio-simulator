"""One tap on an isolated 470. Convert complete local chapters, then boot on WRT only."""
import argparse
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import time
import zipfile
import zlib

from PIL import Image

from cache import Card, validate_text
from capture import require, ROOT
from media import WEREAD
from offline_test import key, prepare, snapshot
from reading_test import mark, tap, wait_for
from runtime import Reader


CHAPTERS = {1: "第一章 清晨的船靠在桥下。", 2: "第二章 桥上的人向船挥手。", 258: "第三章 船驶向远处的山。"}


def seed(folder, texts=None):
    # Replace the stock two-row fixture with non-contiguous UIDs in two buckets.
    (folder / f"toc-{key('demo|1')}.jsonl").unlink()
    v = folder / "books/demo/v1"
    v.mkdir(parents=True)
    snapshot(folder / "shelf.jsonl", "shelf", [
        dict(id="demo", title="渡口", author="测试", cover="", version=1, count=3, progress=0)])
    snapshot(v / "toc.jsonl", "catalog", [
        dict(title=f"第{i}章", uid=uid, index=i, level=1, paid=False)
        for i, uid in enumerate(CHAPTERS, 1)])
    for uid, body in CHAPTERS.items():
        bucket = v / "chapters" / str(uid // 256)
        bucket.mkdir(parents=True, exist_ok=True)
        if texts:
            (bucket / f"{uid}.wrt").write_bytes(texts[uid])
            continue
        if uid == 1:
            preview = "仅试读".encode()
            (bucket / "1.wrt").write_bytes(struct.pack("<4sII", b"WRT1", len(preview),
                                                       zlib.crc32(preview)) + preview)
        with zipfile.ZipFile(bucket / f"{uid}.wrc", "w") as archive:
            archive.writestr(f"OEBPS/c{uid}.xhtml", f"<html><body><p>{body}</p></body></html>")


def verify(path):
    card = Card(path)
    files = card.root
    for name in (*WEREAD.parts, key("offline-fixture"), "books", "demo", "v1", "chapters"):
        files = card.folder(files, name)
    texts = {}
    for uid, body in CHAPTERS.items():
        bucket = card.folder(files, str(uid // 256))
        require(f"{uid}.wrc" in bucket, "Existing illustrated chapter was removed")
        _, cluster, size = bucket[f"{uid}.wrt"]
        text = card.chain(cluster)[:size]
        validate_text(text)
        require(text[12:].decode().strip() == body, "WRT body mismatch")
        _, cluster, size = bucket["wrt.idx"]
        entry = struct.unpack_from("<III", card.chain(cluster)[:size], uid % 256 * 12)
        require(entry == (uid + 1, len(text) - 12, zlib.crc32(text[12:])), "Bad completion record")
        texts[uid] = text
    stats = card.counts()
    require(stats.cached_chapters == stats.wrt_chapters == stats.verified_wrt == stats.wrc_chapters == 3
            and not stats.invalid and not stats.positions and not stats.pending, "Invalid WRT totals")
    return texts


def enter(reader):
    reader.start()
    wait_for(reader, "home", lambda im, log: b"board ready display=ok sd=ok" in log)
    time.sleep(1)
    # The UART completion can precede the final idle layout on the EPD.
    # Require the offline label before tapping the next control.
    status = (20, 206, 380, 252)
    with Image.open(ROOT / "docs/offline-shelf.png") as ref:
        offline = ref.crop(status).tobytes()
    for label, code, y in (("shelf", 0, 660), ("catalog", 4, 355)):
        tap(reader, 341, y)
        wait_for(reader, label, lambda im, log: f"request={code} cancelled=0".encode() in log
                 and im.crop(status).tobytes() == offline)


def convert(build, out, expected_saved):
    reader = Reader(build, offline=True, out=out)
    try:
        enter(reader)
        tap(reader, 462, 162)
        wait_for(reader, "offline panel", lambda im, log: b"request=11 cancelled=0" in log)
        tap(reader, 342, 542)
        wait_for(reader, "one-tap WRT", lambda im, log: b"request=7 cancelled=0" in log)
        log = (out / "uart.log").read_bytes()
        batch = f"batch saved={expected_saved} skipped=0 failed=0 error=0".encode()
        require(b"WRT verified=3 total=3" in log and batch in log, "Incomplete WRT batch")
    finally:
        reader.close()
    return verify(out / "sdcard.img")


def exercise(build, out):
    prepare(out, customize=seed, open_catalog=True)
    texts = convert(build, out, 3)
    print("Verified all WRT bodies and indexes across two UID buckets", flush=True)

    # Model a torn payload on this disposable FAT16 fixture. Keep its receipt
    # and the two intact chapters. Rebooting must only rebuild that one UID.
    path = out / "sdcard.img"
    card = Card(path)
    files = card.root
    for name in (*WEREAD.parts, key("offline-fixture"), "books", "demo", "v1", "chapters", "0"):
        files = card.folder(files, name)
    _, cluster, size = files["2.wrt"]
    require(12 < size <= 512 and cluster >= 2, "Expected a single-sector test chapter")
    with path.open("r+b") as f:
        f.seek(card.first + (cluster - 2) * 512 + 12)
        f.write(b"x")
    require(Card(path).counts().verified_wrt == 2, "Damaged text counted as complete")
    require(convert(build, out, 1) == texts, "Resume failed to repair exactly one WRT")
    print("Verified WRT repair after restart", flush=True)
    # Only the generated WRT bytes are copied to the reading card, so rich
    # readers cannot mask a broken text file.
    cold = out / "cold"
    cold.mkdir()
    prepare(cold, customize=lambda folder: seed(folder, texts), open_catalog=True)
    reader = Reader(build, offline=True, out=cold)
    try:
        enter(reader)
        tap(reader, 310, 310)
        for i, uid in enumerate(CHAPTERS, 1):
            if i > 1:
                tap(reader, 555, 690)
            def reached(im, log):
                try:
                    return (b"uid=1 src=wrt" in log and mark(cold / "sdcard.img") == (uid, 0)
                            and log.count(b"chapter source=sd") >= i)
                except (KeyError, ValueError):
                    return False
            wait_for(reader, f"WRT-only chapter {i}", reached)
    finally:
        reader.close()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    with TemporaryDirectory(prefix="metalio-wrt-") as tmp:
        exercise(parser.parse_args().build, Path(tmp).resolve())
