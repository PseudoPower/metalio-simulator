"""I2C1 devices on the 470. Host events cross into the bus thread here."""
from collections import deque
from datetime import datetime, timezone
from threading import Lock


class Registers:
    def __init__(self, fill=0):
        self.mem = bytearray([fill]) * 256
        self.reg = 0

    def transact(self, write, size):
        if write:
            self.reg = write[0]
            for b in write[1:]:
                self.mem[self.reg] = b
                self.reg = (self.reg + 1) % 256
        data = bytes(self.mem[(self.reg + i) % 256] for i in range(size))
        self.reg = (self.reg + size) % 256
        return data


class FT6336U(Registers):
    """Single contact, interrupt low while pressed. Hold each edge until sampled."""
    def __init__(self):
        super().__init__()
        self.mem[0xA3], self.mem[0x9F], self.mem[0xA6] = 0x64, 0x26, 0x04
        self.lock = Lock()
        self.queue = deque()
        self.pressed = False
        self.sampled = True
        self.last = (0, 0)
        self.reads = 0

    def post(self, kind, x=0, y=0):
        with self.lock:
            if kind == "move" and self.queue and self.queue[-1][0] == "move":
                self.queue.pop()
            self.queue.append((kind, x, y))

    def poll(self):
        if not self.sampled:
            return
        with self.lock:
            if not self.queue:
                return
            kind, x, y = self.queue.popleft()
        if kind == "move" and not self.pressed:
            return
        if kind == "up":
            x, y = self.last
        self.last = (x, y)
        self.pressed = kind != "up"
        self.sampled = False
        event = {"down": 0, "move": 2, "up": 1}[kind]
        self.mem[2:8] = bytes([int(self.pressed), (event << 6) | (x >> 8),
                                x & 255, y >> 8, y & 255, 32 if self.pressed else 0])
        if kind != "move":
            return not self.pressed

    def transact(self, write, size):
        reg = write[0] if write else self.reg
        data = super().transact(write, size)
        if reg == 2 and size >= 5:
            self.reads += 1
            self.sampled = True
            if self.pressed:
                self.mem[3] |= 0x80
        return data


class PCF8563(Registers):
    """Host-backed UTC calendar for the 470's boot-time RTC read."""
    def __init__(self):
        super().__init__()
        self.written = False

    def transact(self, write, size):
        if len(write) == 8 and write[0] == 2:
            self.written = True
        if size and not self.written:
            now = datetime.now(timezone.utc)
            values = (now.second, now.minute, now.hour, now.day, now.isoweekday() % 7,
                      now.month, now.year % 100)
            self.mem[2:9] = bytes(16 * (n // 10) + n % 10 for n in values)
        return super().transact(write, size)


def devices(touch, rtc=True):
    pmic = Registers()
    pmic.mem[7] = 1
    board = {0x20: Registers(0xff), 0x62: pmic, 0x38: touch}
    if rtc:
        board[0x51] = PCF8563()
    return board
