"""Mouse-operated Metalio 470 window for macOS."""
import argparse
from datetime import datetime
import fcntl
import os
from pathlib import Path
import signal
import time
import tkinter as tk

from capture import ROOT
from runtime import Reader
from PIL import Image, ImageTk

BODY, FACE, INK, DIM, LIGHT = "#1c2025", "#303840", "#f7f8fa", "#b1bbc5", "#68e1b0"
TOP, BOTTOM = 42, 56
VKEYS = {"prev": (200, 1600), "home": (100, 1600), "next": (300, 1600)}


class Window:
    def __init__(self, root, reader):
        self.root = root
        self.reader = reader
        self.w = self.h = 0
        self.image = self.photo = None
        self.active = None
        self.count = 0
        self.last_action = time.monotonic()
        self.note = ""
        self.error = None
        mode = "全新体验" if reader.fresh else ("断网 · SD" if reader.offline else "虚拟 Wi-Fi · SD")
        root.title(f"Metalio 470  ·  {mode}")
        root.configure(bg=BODY)
        k = max(27, min(70, (root.winfo_screenheight() - 226) // 16))
        root.geometry(f"{9*k+24}x{16*k+TOP+BOTTOM}")
        root.minsize(278, 540)
        self.canvas = c = tk.Canvas(root, highlightthickness=0, bg=BODY)
        c.pack(expand=True, fill="both")
        c.bind("<Configure>", self.layout)
        c.bind("<ButtonPress-1>", self.down)
        c.bind("<B1-Motion>", self.move)
        c.bind("<ButtonRelease-1>", self.up)
        c.bind("<Motion>", self.hover)
        root.bind("<FocusOut>", self.up)
        for key, action in [("Left", "prev"), ("Right", "next"), ("Escape", "prev"),
                            ("Home", "home")]:
            root.bind(f"<{key}>", lambda e, a=action: self.key(a))
        root.bind("<space>", lambda e: self.pause(not self.reader.paused))
        root.bind("<Command-w>", lambda e: root.quit())
        root.bind("<Command-s>", lambda e: self.snapshot())
        root.protocol("WM_DELETE_WINDOW", root.quit)
        if root.tk.call("tk", "windowingsystem") == "aqua":
            root.createcommand("tk::mac::Quit", root.quit)
        root.after(30, self.pump)

    def layout(self, event):
        c = self.canvas
        w, h = event.width, event.height
        k = max(1, min((w-24)//9, (h-TOP-BOTTOM)//16))
        self.w, self.h = 9*k, 16*k
        self.x, self.y = (w-self.w)//2, TOP+(h-TOP-BOTTOM-self.h)//2
        c.delete("all")
        c.create_text(15, TOP//2, text="METALIO", anchor="w", fill=INK,
                      font=("Avenir Next", 14, "bold"))
        c.create_text(92, TOP//2, text="470", anchor="w", fill=DIM, font=("Menlo", 12))
        self.status = c.create_text(w-58, TOP//2, anchor="e", font=("PingFang SC", 12))
        c.create_line(w-45, 13, w-45, 29, fill=FACE)
        c.create_line(w-33, 15, w-29, 15, w-27, 12, w-21, 12, w-19, 15, w-15, 15,
                      w-15, 28, w-33, 28, w-33, 15, fill=INK, width=1.5, joinstyle="round")
        c.create_oval(w-28, 17, w-20, 25, outline=INK, width=1.5)
        c.create_rectangle(self.x, self.y, self.x+self.w, self.y+self.h, width=0, fill="#f1f1ee")
        self.display = c.create_image(self.x, self.y, anchor="nw")
        self.message = c.create_text(w//2, self.y+self.h//2, text="正在启动阅读器…",
                                     fill=FACE, width=self.w-32, font=("PingFang SC", 14))
        y = h - BOTTOM//2
        for i, key in enumerate(VKEYS):
            x = self.x + self.w*(i*2+1)//6
            c.create_oval(x-20, y-20, x+20, y+20, width=0, fill=BODY, tags=key)
            if key == "home":
                c.create_line(x-10,y, x,y-9, x+10,y, x+8,y, x+8,y+8, x+2,y+8, x+2,y+2,
                              x-2,y+2, x-2,y+8, x-8,y+8, x-8,y, x-10,y,
                              fill=INK, width=1.6, joinstyle="round")
            else:
                d = 4 if key == "prev" else -4
                c.create_line(x+d,y-8, x-d,y, x+d,y+8, fill=INK, width=2,
                              capstyle="round", joinstyle="round")
        self.render()
        self.update_status()

    def render(self):
        if self.image is None or not self.w:
            return
        scaled = self.image.resize((self.w, self.h), Image.Resampling.LANCZOS)
        self.photo = ImageTk.PhotoImage(scaled)
        self.canvas.itemconfigure(self.display, image=self.photo)
        self.canvas.itemconfigure(self.message, text="")

    def update_status(self):
        if self.error:
            self.canvas.itemconfigure(self.status, text="运行中断", fill="#ffac93")
        elif self.reader.paused:
            self.canvas.itemconfigure(self.status, text="▶  继续", fill="#ffd384")
        else:
            text = self.note or ("●  运行中" if self.count else "启动中")
            self.canvas.itemconfigure(self.status, text=text, fill=LIGHT)

    def pump(self):
        if not self.w:
            self.root.after(25, self.pump)
            return
        if not self.reader.errors.empty():
            self.error = self.reader.errors.get()
            self.canvas.itemconfigure(self.display, image="")
            self.canvas.itemconfigure(self.message, text=f"{self.error}\n\n请查看 {self.reader.out}/uart.log")
            self.update_status()
            print(self.error, flush=True)
            return
        if not self.reader.frames.empty():
            while not self.reader.frames.empty():
                self.image = self.reader.frames.get()
                self.count += 1
            self.render()
            self.update_status()
        if not self.reader.paused and time.monotonic()-self.last_action > (120 if self.reader.fresh else 360):
            self.pause(True)
        self.root.after(25, self.pump)

    def zone(self, x, y):
        if y < TOP:
            if x > self.canvas.winfo_width()-45:
                return "save"
            if x > self.canvas.winfo_width()-126:
                return "pause"
        if self.x <= x < self.x+self.w:
            if y >= self.canvas.winfo_height()-BOTTOM:
                return tuple(VKEYS)[3*(x-self.x)//self.w]
            if self.y <= y < self.y+self.h:
                return "panel"
        return None

    def point(self, event):
        x = (event.x-self.x)*684//self.w
        y = (event.y-self.y)*1216//self.h
        return max(0, min(683, x)), max(0, min(1215, y))

    def hover(self, event):
        zone = self.zone(event.x, event.y)
        self.canvas.configure(cursor="hand2" if zone else "")
        for key in VKEYS:
            self.canvas.itemconfigure(key, fill=FACE if key == zone else BODY)

    def pause(self, enabled):
        self.up()
        self.last_action = time.monotonic()
        self.reader.pause(enabled)
        self.update_status()

    def down(self, event):
        zone = self.zone(event.x, event.y)
        if zone == "save":
            self.snapshot()
        elif zone == "pause":
            self.pause(not self.reader.paused)
        elif zone and self.image and not self.error:
            self.pause(False)
            self.active = zone
            xy = self.point(event) if zone == "panel" else VKEYS[zone]
            self.reader.touch.post("down", *xy)
            if zone == "panel":
                self.canvas.create_oval(event.x-9, event.y-9, event.x+9, event.y+9,
                                        outline="#1d9d81", width=2, tags="tap")

    def move(self, event):
        if self.active == "panel":
            self.reader.touch.post("move", *self.point(event))
            self.canvas.coords("tap", event.x-9, event.y-9, event.x+9, event.y+9)

    def up(self, event=None):
        if self.active:
            self.active = None
            self.reader.touch.post("up")
            self.canvas.delete("tap")

    def key(self, key):
        if self.image and not self.error:
            self.pause(False)
            self.reader.touch.post("down", *VKEYS[key])
            self.reader.touch.post("up")

    def snapshot(self):
        if self.image:
            path = self.reader.out / datetime.now().strftime("%Y%m%d-%H%M%S-%f.png")
            self.image.save(path)
            print(f"Saved {path}", flush=True)
            self.note = "已保存"
            self.update_status()
            self.root.after(1400, self.clear_note)

    def clear_note(self):
        self.note = ""
        self.update_status()


def run(build, fresh=False, on_ready=None, offline=False):
    os.umask(0o077)
    folder = ROOT / "out" / ("fresh" if fresh else "live")
    folder.mkdir(exist_ok=True, parents=True)
    with (folder / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("This virtual reader is already open.")
        reader = Reader(build, fresh, offline)
        root = tk.Tk(className="Metalio")
        try:
            window = Window(root, reader)
            reader.start()
            signal.signal(signal.SIGINT, lambda *_: root.quit())
            signal.signal(signal.SIGTERM, lambda *_: root.quit())
            if on_ready:
                on_ready(window)
            root.mainloop()
        finally:
            root.destroy()
            reader.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=ROOT.parent / "weread-firmware/build/470-reader")
    parser.add_argument("--fresh", action="store_true", help="Isolated, non-persistent cold start")
    parser.add_argument("--offline", action="store_true", help="Boot with SD but no saved access point")
    options = parser.parse_args()
    run(options.build, options.fresh, offline=options.offline)
