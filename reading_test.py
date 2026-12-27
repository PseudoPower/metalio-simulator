"""Read a synthetic book in two cold boots, without network or personal data."""
import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from PIL import Image

from cache import Card, position
from capture import ROOT, require
from live import VKEYS
from media import SETTINGS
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
　　他轻轻敲了敲窗框。小姑娘抬头看时，天边那轮月亮正好停在票根上那个圆点的位置。""",
            """　　船开到河心时，手机没有信号了。
　　小姑娘从外套口袋里拿出阅读器，翻到昨晚折了一角的那一页。船舱里很安静，只有水声一下一下拍着船舷。
　　她读完最后一行，抬头看见了对岸的灯火。""")
BODY = (0, 202, 684, 1100)
BANNER = (20, 206, 380, 252)


def mark(path):
    card = Card(path)
    files = card.root
    for part in (SETTINGS / "system/weread" / key("offline-fixture")).parts:
        files = card.folder(files, part)
    _, cluster, size = files[f"pos-{key('demo|1')}.wrp"]
    return position(card.chain(cluster)[:size])


def tap(reader, x, y):
    reader.touch.post("down", x, y)
    reader.touch.post("up")


def wait_for(reader, name, matches):
    deadline = time.monotonic() + 50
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
    with Image.open(ROOT / "docs/offline-shelf.png") as ref:
        offline = ref.crop(BANNER).tobytes()
    wait_for(reader, "home", lambda im, log: b"board ready display=ok sd=ok" in log
             and im.crop(grid).tobytes() == home)
    tap(reader, 341, 660)
    for event, title, point in [(5, "shelf", (341, 355)),
                                (4, "catalog", (585, 158) if saved else (330, 310))]:
        frame = wait_for(reader, title, lambda im, log: f"WeRead: request={event} cancelled=0".encode() in log
                 and im.crop(BANNER).tobytes() == offline)
        if title == "catalog":
            for top in (274, 357):
                badge = frame.crop((550, top, 654, top + 74))
                require(sum(badge.histogram()[:80]) > 200, "Missing cached chapter badge")
        tap(reader, *point)

    def page(name, uid, offset, expected=None):
        def shown(im, log):
            if b"chapter source=sd" not in log:
                return False
            try:
                chapter, start = mark(path)
            except (KeyError, ValueError):
                return False
            # An unrelated redraw can arrive between the progress commit and
            # the matching EPD frame. Require both before sending the next tap.
            return (chapter == uid and (start == offset if offset is not None else start > 0)
                    and (expected is None or im.crop(BODY).tobytes() == expected))
        return wait_for(reader, name, shown).crop(BODY).tobytes()

    if saved:
        page("cold resume", 1, saved[0], saved[1])
        tap(reader, *VKEYS["prev"])
        page("previous", 1, 0, saved[2])
        tap(reader, *VKEYS["next"])
        page("next", 1, saved[0], saved[1])
        return
    first = page("first page", 1, 0)
    tap(reader, 555, 690)
    second = page("touch next", 1, None)
    require(first != second, "Page did not change")
    _, saved_offset = mark(path)
    tap(reader, *VKEYS["next"])
    third = page("next chapter", 2, 0)
    require(third not in (first, second), "No chapter transition")
    tap(reader, 130, 690)
    page("previous chapter", 1, saved_offset, second)
    return saved_offset, second, first


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="metalio-reading-") as tmp:
        out = Path(tmp).resolve()
        prepare(out, CHAPTERS)
        saved = None
        for _ in range(2):
            reader = Reader(args.build, offline=True, out=out)
            try:
                reader.start()
                saved = exercise(reader, saved)
            finally:
                reader.close()
        stats = Card(out / "sdcard.img").counts()
        require((stats.cached_chapters, stats.positions, stats.invalid) == (2, 1, 0), "Invalid cache")


if __name__ == "__main__":
    main()
