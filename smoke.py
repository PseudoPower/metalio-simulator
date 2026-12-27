"""Replay the 470-reader wizard using window events. Never tap a login button."""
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


def content(image):
    return image.crop((0, 64, 684, 1216)).tobytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--stay", action="store_true", help="Open WeRead and leave the window running")
    args = parser.parse_args()
    expected = {}
    for name, _ in STEPS:
        with Image.open(ROOT / "docs" / f"{name}.png") as template:
            expected[name] = content(template)
    passed = False

    def replay(window):
        nonlocal passed
        step = 0
        start = time.monotonic()
        last = 0

        def check():
            nonlocal step, start, passed, last
            if window.error or time.monotonic() - start > 24:
                print("Stopped at", STEPS[step][0], window.error or "screen did not match", flush=True)
                if not args.stay:
                    window.root.quit()
                return
            if not window.image or window.count == last:
                window.root.after(75, check)
                return
            last = window.count
            frame = content(window.image)
            if args.stay and step == 0 and frame == expected["home"]:
                step = 3  # setup_done from a previous interactive session
            name, point = STEPS[step]
            if frame != expected[name]:
                window.root.after(75, check)
                return
            print(f"Frame {last}: verified {name}", flush=True)
            if not args.stay:
                window.image.save(window.reader.out / f"{name}.png")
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
            window.root.after(150, check)

        def ready():
            if "board ready display=ok" in (window.reader.out / "uart.log").read_text(errors="replace"):
                window.root.after(900, check)
            elif time.monotonic() - start < 22:
                window.root.after(200, ready)
            elif not args.stay:
                window.root.quit()

        window.root.after(200, ready)

    run(args.build, fresh=not args.stay, on_ready=replay)
    if not passed and not args.stay:
        raise SystemExit("WeRead smoke test failed")


if __name__ == "__main__":
    main()
