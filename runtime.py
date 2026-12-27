"""One local 470-reader instance. All UI updates are consumed on the Tk thread."""
import hashlib
import os
from pathlib import Path
import queue
import signal
import socket
import subprocess
import sys
import threading

from capture import ROOT, merge, symbols, require
from media import peripherals
from screen import Screen
from touch import FT6336U, devices

WIRE_HASH = "964a8ec72a1de97f5241af383a7dc85425f7357885f45a99692264c1b7a0f4e0"
NVS_OFFSET, NVS_SIZE = 0x9000, 0x4000


def ports():
    with socket.socket() as a, socket.socket() as b:
        for sock in (a, b):
            sock.bind(("127.0.0.1", 0))
        return a.getsockname()[1], b.getsockname()[1]


def bus(sock, wire, touch, rtc):
    board = devices(touch, rtc)
    claims = [wire.i2c_claim(addr, scl_pin=1, sda_pin=0) for addr in board]
    wire.send(sock, wire.register("metalio", wire.gpio_claim(1 << 5), *claims))
    _, ack = wire.recv(sock)
    ok, reason = wire.accepted(ack)
    require(ok, f"I2C registration refused: {reason}")
    wire.send(sock, wire.gpio_drive(0, 5, True))
    now = 0
    while True:
        topic, payload = wire.recv(sock)
        if topic is None:
            raise ConnectionError("Co-simulation disconnected")
        msg = wire.decode(payload)
        now = msg.get(wire.SIM_TIME, now)
        request = wire.i2c_request(msg)
        if request:
            ident, t = request
            device = board.get(t.addr)
            data = device.transact(t.write, t.read_len) if device else b""
            wire.send(sock, wire.i2c_reply(ident, data, ack=device is not None))
        level = touch.poll()
        if level is not None:
            wire.send(sock, wire.gpio_drive(now, 5, level))


class Reader:
    def __init__(self, build, fresh=False, offline=False, out=None):
        self.offline = offline
        self.fresh = fresh
        self.out = out or ROOT / "out" / ("fresh" if fresh else "live")
        self.out.mkdir(parents=True, exist_ok=True)
        self.flash, self.elf = merge(build.resolve(), self.out)
        self.symbols = symbols(self.elf)
        self.nvs = self.out / "settings.bin"
        # Only this firmware's virtual 16 KiB NVS partition can cross launches.
        with self.flash.open("r+b") as f:
            f.seek(0x8000)
            entry = f.read(32)
            require(entry[12:16] == b"nvs\0" and
                    int.from_bytes(entry[4:8], "little") == NVS_OFFSET and
                    int.from_bytes(entry[8:12], "little") == NVS_SIZE,
                    "Unexpected NVS partition")
            if not fresh and self.nvs.exists():
                data = self.nvs.read_bytes()
                require(len(data) == NVS_SIZE, "Unexpected settings size")
                f.seek(NVS_OFFSET)
                f.write(data)
        self.touch = FT6336U()
        self.frames = queue.SimpleQueue()
        self.errors = queue.SimpleQueue()
        self.closing = threading.Event()
        self.paused = False
        self.process = None

    def start(self):
        tools = ROOT / ".tools"
        require(hashlib.sha256((tools / "esp_wire.py").read_bytes()).hexdigest() == WIRE_HASH,
                "Unexpected esp_wire.py, check the pinned esp-emu tools")
        sys.path.insert(0, str(tools))
        import esp_wire as wire
        debug, cosim = ports()
        emu = Path(os.environ.get("ESP_EMU_PATH", tools / "esp-emu")).resolve()
        args = [emu, "--chip", "esp32s31", "--firmware", self.flash, "--elf", self.elf,
                "--psram-size", "16M", *peripherals(self.out, self.fresh, self.offline),
                "--log-color", "never", "--gdb", str(debug), "--gdb-halt",
                "--cosim-tcp", f"127.0.0.1:{cosim}"]
        if not self.fresh:
            args.append("--save-state")
        with (self.out / "uart.log").open("wb") as log:
            self.process = subprocess.Popen(args, cwd=self.out, stdin=subprocess.DEVNULL,
                                            stdout=log, stderr=subprocess.STDOUT,
                                            start_new_session=True)

        def worker(port, target):
            try:
                with wire.connect(port) as sock:
                    target(sock)
            except (Exception, SystemExit) as err:
                if not self.closing.is_set():
                    self.errors.put(str(err))

        for port, target in [(cosim, lambda sock: bus(sock, wire, self.touch, not self.fresh)),
                             (debug, lambda sock: Screen(sock).stream(self.symbols, self.frames.put))]:
            threading.Thread(target=worker, args=(port, target), daemon=True).start()

    def pause(self, enabled):
        if self.process.poll() is None and self.paused != enabled:
            self.process.send_signal(signal.SIGSTOP if enabled else signal.SIGCONT)
            self.paused = enabled

    def close(self):
        if not self.process or self.closing.is_set():
            return
        self.closing.set()
        self.pause(False)
        if self.process.poll() is not None:
            return
        self.process.send_signal(signal.SIGINT)
        try:
            status = self.process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise RuntimeError("Emulator did not exit, preserving previous settings")
        if not self.fresh and status == 0 and self.touch.reads:
            with self.flash.open("rb") as f:
                f.seek(NVS_OFFSET)
                data = f.read(NVS_SIZE)
            require(len(data) == NVS_SIZE, "Truncated saved flash")
            temp = self.nvs.with_suffix(".tmp")
            temp.write_bytes(data)
            temp.replace(self.nvs)
