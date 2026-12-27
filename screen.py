"""Read frames at EPDiy Draw via the GDB remote protocol in esp-emu 1.6."""
from panel import FRAME_BYTES, decode


class Screen:
    def __init__(self, sock):
        self.sock = sock

    def command(self, command):
        # The replies we use are ASCII hex or stop packets. One outstanding
        # request, no console forwarding (the UART goes to a separate file).
        payload = command.encode("ascii")
        self.sock.sendall(b"$" + payload + b"#%02x" % (sum(payload) & 255))
        response = bytearray()
        while len(response) < 32768:
            block = self.sock.recv(32768)
            if not block:
                raise ConnectionError("GDB disconnected")
            response.extend(block)
            if len(response) >= 3 and response[-3] == ord("#"):
                break
        if not response.startswith(b"+$") or response[-3] != ord("#"):
            raise ValueError("Bad GDB packet")
        data = bytes(response[2:-3])
        if sum(data) & 255 != int(response[-2:], 16):
            raise ValueError("GDB checksum mismatch")
        self.sock.sendall(b"+")
        return data.decode("ascii")

    def read(self, start, length):
        data = bytearray()
        while len(data) < length:
            addr = start + len(data)
            count = min(8192, length - len(data))
            reply = self.command(f"m{addr:x},{count:x}")
            if len(reply) != 2 * count:
                raise ValueError(f"Read failed at {addr:#x}")
            data.extend(bytes.fromhex(reply))
        return bytes(data)

    def stream(self, symbols, publish):
        bp = f"0,{symbols['Draw']:x},2"
        if not self.command("?").startswith("T05"):
            raise RuntimeError("Expected a halted ESP32-S31")
        while True:
            if self.command("Z" + bp) != "OK":
                raise RuntimeError("Cannot set Draw breakpoint")
            reason = self.command("c")
            if not reason.startswith("T05"):
                raise RuntimeError(f"Firmware stopped: {reason}")
            # RV32 GDB register 32 is the program counter.
            pc = int.from_bytes(bytes.fromhex(self.command("g")[256:264]), "little")
            if pc != symbols["Draw"]:
                raise RuntimeError(f"Unexpected stop at {pc:#x}")
            front = int.from_bytes(self.read(symbols["state"], 4), "little")
            if not 0x50000000 <= front <= 0x51000000 - FRAME_BYTES:
                raise ValueError(f"Bad PSRAM pointer {front:#x}")
            raw = self.read(front, FRAME_BYTES)
            # Clear and single-step past the breakpoint before arming it again.
            if self.command("z" + bp) != "OK" or not self.command("s").startswith("T05"):
                raise RuntimeError("Cannot resume Draw")
            publish(decode(raw))
