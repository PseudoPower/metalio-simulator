"""Replay the wizard. Only --login requests a QR code, never confirms it."""
import argparse
from pathlib import Path
import time

from PIL import Image
from live import ROOT, run


# Ignore the changing network and clock at the top of the display.
STEPS = [
    ("first-frame", (341, 1160)),
    ("network", (160, 1160)),
    ("finish", (340, 1160)),
    ("home", (341, 660)),
    ("weread", None),
]


def content(image, name, interactive):
    # A synchronized clock and calendar change on the desktop. Match the
    # app grid before touching anything. Keep strict full-page smoke checks.
    box = (0, 520, 684, 1070) if interactive and name == "home" else (0, 64, 684, 1216)
    return image.crop(box).tobytes()


def qr_visible(image):
    # In the QR request state the middle of the screen is otherwise blank.
    # Inspect only ink density. Do not store or decode the login challenge.
    return sum(image.crop((125, 220, 558, 900)).histogram()[:80]) > 70000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--stay", action="store_true", help="Open WeRead and leave the window running")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--login", action="store_true")
    args = parser.parse_args()
    if (args.login or args.offline) and not args.stay:
        parser.error("Interactive modes require --stay")
    expected = {}
    for name, _ in STEPS:
        with Image.open(ROOT / "docs" / f"{name}.png") as template:
            expected[name] = content(template, name, args.stay)
    if args.stay:
        with Image.open(ROOT / "docs/network-connected.png") as template:
            expected["connected"] = content(template, "network", True)
    passed = False

    def replay(window):
        nonlocal passed
        step = 0
        start = time.monotonic()
        last = 0

        def watch_qr():
            if window.error or time.monotonic() - start > 45:
                return
            if qr_visible(window.image):
                print("二维码已显示，请在手机微信内确认。", flush=True)
                return
            window.root.after(200, watch_qr)

        def check():
            nonlocal step, start, passed, last
            if window.error or time.monotonic() - start > 35:
                print("Stopped at", STEPS[step][0], window.error or "screen did not match", flush=True)
                if not args.stay:
                    window.root.quit()
                return
            if args.stay and STEPS[step][0] == "weread":
                if not args.login:
                    return
                log = (window.reader.out / "uart.log").read_bytes()
                if b"WeRead: request=5 cancelled=0" in log:
                    print("已恢复书架，无需扫码。", flush=True)
                    return
                if b"WeRead: request=0 cancelled=0" not in log or b"WifiStation: Got IP:" not in log:
                    window.root.after(250, check)
                    return
            if not window.image or window.count == last:
                window.root.after(75, check)
                return
            last = window.count
            if args.stay and step == 0 and content(window.image, "home", True) == expected["home"]:
                step = 3  # setup_done from a previous interactive session
            name, point = STEPS[step]
            if args.stay and name == "home" and not args.offline:
                # Give DHCP time to complete before the service's short online check.
                if time.monotonic() - start < 20 and b"WifiStation: Got IP:" not in (
                        window.reader.out / "uart.log").read_bytes():
                    last = 0
                    window.root.after(300, check)
                    return
            frame = content(window.image, name, args.stay)
            if args.stay and name == "network" and frame == expected["connected"]:
                point = (341, 1160)
            elif frame != expected[name]:
                window.root.after(75, check)
                return
            print(f"Frame {last}: verified {name}", flush=True)
            if not args.stay:
                window.image.save(window.reader.out / f"{name}.png")
            if point is None and args.login:
                point = (341, 1155)
            if point is None:
                passed = True
                if not args.stay:
                    window.root.after(500, window.root.quit)
                return

            x = window.x + point[0] * window.w // 684
            y = window.y + point[1] * window.h // 1216
            window.canvas.event_generate("<ButtonPress-1>", x=x, y=y)
            window.root.after(90, lambda: window.canvas.event_generate("<ButtonRelease-1>", x=x, y=y))
            step += 1
            start = time.monotonic()
            window.root.after(150, watch_qr if step == len(STEPS) else check)

        def ready():
            if "board ready display=ok" in (window.reader.out / "uart.log").read_text(errors="replace"):
                window.root.after(900, check)
            elif time.monotonic() - start < 22:
                window.root.after(200, ready)
            elif not args.stay:
                window.root.quit()

        window.root.after(200, ready)

    run(args.build, fresh=not args.stay, on_ready=replay, offline=args.offline)
    if not passed and not args.stay:
        raise SystemExit("WeRead smoke test failed")


if __name__ == "__main__":
    main()
