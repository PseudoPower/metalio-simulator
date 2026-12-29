"""Read a synthetic book in two cold boots, without network or personal data."""
import argparse
import os
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import zipfile
import zlib

from PIL import Image

from cache import Card, position, sync_flags
from capture import ROOT, require
from live import VKEYS
from media import WEREAD
from offline_test import key, prepare
from runtime import Reader

CHAPTERS = ("""　　冬至前一天，渡口的售票室换了一扇新窗。老周把一块小小的墨水屏摆在窗台上，屏上只有一行字。
　　“今天的末班船，等月亮升起来再开。”
　　最先读到这句话的是个背着画板的小姑娘。她往河对岸看了一会儿，问老周，月亮要从哪座山后面出来？
　　老周把票根翻过来，在背面画了两道弧线。左边那座长满了松树，右边那座顶上有一座水塔。他在两座山之间点了一个圆点。
　　姑娘接过票根，说那我就坐在这里等。她从书包里摸出铅笔，开始画河边的芦苇。风吹过来，芦苇便往下游倒去。她只画了几笔就停住了，因为每一棵都在动。
　　“画它们停下来的时候吧。”老周说。
　　“风要是不停呢？”
　　老周没有回答。他把码头的灯一盏盏打开。岸边的石阶渐渐暗了下去，渡船的影子却在水里清楚起来。
　　远处传来几声雁鸣。卖橘子的阿姨收了摊，把最后两只橘子留在窗台上。老周分给小姑娘一只。她剥开橘子，把一片弯弯的橘皮按在画纸上。
　　等到第一缕月光照进售票室，老周走出来，看见画上的芦苇全都弯着腰，像是在跟一条刚刚离岸的小船道别。
　　他轻轻敲了敲窗框。小姑娘抬头看时，天边那轮月亮正好停在票根上那个圆点的位置。
　　老周把靠窗的最后一张椅子推回桌下，朝码头比了一个手势。小姑娘背好画板，没有急着走，先在窗台的墨水屏旁压下一张画。纸上是那扇明亮的新窗，窗子下面还有一架纸船。
　　“明天也在这个时候开船吗？”她站在门口问。
　　“明天的月亮要晚一点。”老周翻过那张画，写下明天的开船时间，请她带到对岸去。船铃响了两声。她从跳板上回过头来，看见老周又坐到了那扇窗前。""",
            """　　船开到河心时，手机没有信号了。
　　小姑娘从外套口袋里拿出阅读器，翻到昨晚折了一角的那一页。小船上很安静，只有水声一下一下拍着船舷。
　　她读完最后一行，抬头看见了对岸的灯火。""")
BODY = (0, 158, 684, 1100)


def seed_cache(folder):
    # An old bookmark and a cached chapter with a footnote from the rich reader.
    mark = struct.pack("<4sII", b"WRP1", 1, 0)
    (folder / f"pos-{key('demo|1')}.wrp").write_bytes(mark + struct.pack("<I", zlib.crc32(mark)))
    chapter = folder / f"ch-{key('demo|1')}-1.wrt"
    bucket = folder / "books/demo/v1/chapters/0"
    bucket.mkdir(parents=True)
    chapter.rename(bucket / "1.wrt")
    with zipfile.ZipFile(bucket / "2.wrc", "w") as archive:
        note = '<img class="qqreader-footnote" alt="样例脚注"/>'
        archive.writestr("OEBPS/c2.xhtml", f"<html><body><p>{CHAPTERS[1]}{note}</p></body></html>")
    # Same book in a different version and same version in a different account.
    payload = (bucket / "1.wrt").read_bytes()
    (bucket / "1.wrt.bak").write_bytes(payload)
    for account, version in ((folder, 2), (folder.parent / key("other-fixture"), 1)):
        other = account / f"books/demo/v{version}/chapters/0"
        other.mkdir(parents=True)
        (other / "1.wrt").write_bytes(payload)


def record(path, suffix="wrp"):
    card = Card(path)
    files = card.root
    for part in (WEREAD / key("offline-fixture")).parts:
        files = card.folder(files, part)
    _, cluster, size = card.folder(files, "progress")[f"demo-v1.{suffix}"]
    data = card.chain(cluster)[:size]
    if suffix == "wrp":
        position(data)
    else:
        sync_flags(data)
    return data


def mark(path):
    return position(record(path))


def tap(reader, x, y):
    reader.touch.post("down", x, y)
    reader.touch.post("up")


def wait_for(reader, name, matches):
    deadline = time.monotonic() + 90
    frame = None
    while time.monotonic() < deadline:
        if not reader.errors.empty():
            raise RuntimeError(reader.errors.get())
        while not reader.frames.empty():
            frame = reader.frames.get()
            changed = time.monotonic()
        if frame and time.monotonic() - changed > 1.2:
            log = (reader.out / "uart.log").read_bytes()
            require(b"WifiStation: Got IP:" not in log, "Unexpected network connection")
            if matches(frame, log):
                print(f"Verified {name}", flush=True)
                return frame
        time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {name}")


def exercise(reader, saved=None):
    path = reader.out / "sdcard.img"
    with Image.open(ROOT / "docs/home.png") as ref:
        grid = (0, 520, 684, 1070)
        home = ref.crop(grid).tobytes()
    wait_for(reader, "home", lambda im, log: b"board ready display=ok sd=ok" in log
             and im.crop(grid).tobytes() == home)
    tap(reader, 341, 660)
    with Image.open(ROOT / "docs/offline-shelf.png") as ref:
        status = (20, 206, 380, 252)
        offline = ref.crop(status).tobytes()
    wait_for(reader, "shelf", lambda im, log: b"WeRead: request=0 cancelled=0" in log
             and im.crop(status).tobytes() == offline)
    # The default book tap now resumes directly. The second boot uses the
    # explicit resume shortcut, exercising both paths with the same SD card.
    tap(reader, 330, 162 if saved else 355)

    def page(name, uid, offset, expected=None):
        def shown(im, log):
            if b"open_svc fast=1 hit=1" not in log and b"chapter source=sd" not in log:
                return False
            try:
                chapter, start = mark(path)
            except (KeyError, ValueError):
                return False
            # An unrelated redraw can arrive between the progress commit and
            # the matching EPD frame. Require both before sending the next tap.
            body = im.crop(BODY)
            # The pending resume view may still be visible after WRP commit.
            # Require rendered lines, including on the short second page.
            ink = sum(body.histogram()[:80])
            if uid == 1 and offset == 0 and ink < 30000:
                return False
            return (chapter == uid and (start == offset if offset is not None else start > 0)
                    and ink > 1000 and (expected is None or body.tobytes() == expected))
        return wait_for(reader, name, shown).crop(BODY).tobytes()

    if saved:
        page("cold resume", 1, saved[0], saved[1])
        require(record(path) == saved[3] and record(path, "wrq") == saved[4],
                "Reopening changed the queued reading position")
        tap(reader, *VKEYS["prev"])
        page("previous", 1, 0, saved[2])
        tap(reader, *VKEYS["next"])
        page("next", 1, saved[0], saved[1])
        check_management(reader, path, saved[0])
        return
    first = page("first page", 1, 0)
    tap(reader, 555, 690)
    second = page("touch next", 1, None)
    require(first != second, "Page did not change")
    _, saved_offset = mark(path)
    summary = record(path)
    require(summary.startswith(b"WRP3") and struct.unpack_from("<q", summary, 32)[0] > 0
            and struct.unpack_from("<4I", summary, 12) == (1, 2, 2, 2),
            "Wrong shelf progress")
    log = (reader.out / "uart.log").read_bytes()
    require(b"open_svc fast=1 hit=1" in log and b"uid=1 src=wrt" in log
            and b"request=10 cancelled=0" in log and log.count(b"chapter source=sd") == 1
            and b"chapter source=sd imgs=0 notes=1" in log,
            "Next chapter not preloaded")
    # The page anchor must survive multiple repaginations in both directions.
    before_gap = None
    for name, point in [("reader menu", (342, 385)), ("wide line gap", (590, 808)),
                        ("show footer", (190, 1150)), ("hide footer", (190, 1150)),
                        ("standard line gap", (320, 808)), ("close menu", (590, 100))]:
        tap(reader, *point)
        frame = wait_for(reader, name, lambda im, log: True)
        require(mark(path) == (1, saved_offset), "Reflow moved position")
        sample = frame.crop((0, 158, 684, 490)).tobytes()
        if name == "reader menu":
            before_gap = sample
        if name == "wide line gap":
            require(sample != before_gap, "Spacing preset had no effect")
    require(frame.crop(BODY).tobytes() == second, "Restored layout changed")
    tap(reader, *VKEYS["next"])
    third = page("next chapter", 2, 0)
    require(third not in (first, second), "No chapter transition")
    require(b"request=6 cancelled=0" not in (reader.out / "uart.log").read_bytes(),
            "Loaded a prefetched chapter twice")
    tap(reader, 130, 690)
    page("previous chapter", 1, saved_offset, second)
    queue = record(path, "wrq")
    summary = record(path)
    require(sync_flags(queue) == (True, False) and queue[4:40] == summary[4:40],
            "Missing or stale offline progress")
    return saved_offset, second, first, summary, queue


def check_management(reader, path, offset):
    def click(name, x, y, expected=b""):
        tap(reader, x, y)
        return wait_for(reader, name, lambda im, log: expected in log)

    click("reader controls", 340, 390)
    catalog = click("catalog", 83, 96)
    for top in (274, 357):
        badge = catalog.crop((550, top, 654, top + 74))
        require(sum(badge.histogram()[:80]) > 200, "Missing cached chapter badge")
    click("back to shelf", 64, 90)
    click("cache library", 423, 162, b"request=13 cancelled=0")
    panel = click("cache details", 332, 365, b"request=11 cancelled=0")
    prompt = click("confirmation", 341, 630)
    require(prompt.crop(BODY).tobytes() != panel.crop(BODY).tobytes(), "Missing confirmation")
    cancelled = click("cancel removal", 180, 692)
    require(panel.crop(BODY).tobytes() == cancelled.crop(BODY).tobytes(), "Cancel did not restore panel")
    before = Card(path).counts()
    require(before.cached_chapters == 4 and before.wrc_chapters == 1, "Cancelled removal lost data")
    click("confirm again", 341, 630)
    click("clear this book", 502, 692, b"request=12 cancelled=0")
    require(mark(path) == (1, offset), "Removal lost reading position")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="metalio-reading-") as tmp:
        out = Path(tmp).resolve()
        prepare(out, CHAPTERS[:1], customize=seed_cache)
        saved = None
        for _ in range(2):
            reader = Reader(args.build, offline=True, out=out)
            try:
                reader.start()
                saved = exercise(reader, saved)
            finally:
                reader.close()
        card = Card(out / "sdcard.img")
        stats = card.counts()
        require((stats.cached_chapters, stats.positions, stats.catalogs, stats.invalid) == (2, 1, 1, 0),
                "Removal should only clear the selected book")
        require((stats.pending, stats.conflicts) == (1, 0), "Removal lost pending progress")
        files = card.root
        for part in WEREAD.parts:
            files = card.folder(files, part)
        for account, version in (("offline-fixture", 2), ("other-fixture", 1)):
            bucket = card.folder(files, key(account))
            for part in ("books", "demo", f"v{version}", "chapters", "0"):
                bucket = card.folder(bucket, part)
            require("1.wrt" in bucket, "Another version or account was modified")
        print("Verified account and version isolation")


if __name__ == "__main__":
    main()
