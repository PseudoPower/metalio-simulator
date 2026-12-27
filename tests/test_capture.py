import json
from pathlib import Path
import tempfile
import unittest

from capture import merge, save_frame
from panel import FRAME_BYTES


class CaptureTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = Path(directory.name)

    def test_wrong_elf_stops_before_merge(self):
        (self.out / "board-profile.txt").write_text("470-reader")
        (self.out / "flasher_args.json").write_text(json.dumps({
            "extra_esptool_args": {"chip": "esp32s31"},
            "flash_settings": {"flash_size": "16MB"},
            "app": {"offset": "0x80000", "file": "app.bin"},
        }))
        header = bytearray(0xd0)
        header[0x20:0x24] = bytes.fromhex("3254cdab")
        (self.out / "app.bin").write_bytes(header)
        (self.out / "app.elf").write_bytes(b"wrong build")
        with self.assertRaisesRegex(RuntimeError, "BIN and ELF"):
            merge(self.out, self.out)
        self.assertFalse((self.out / "reader.bin").exists())

    def test_mismatched_frames(self):
        (self.out / "front.raw").write_bytes(bytes(FRAME_BYTES))
        (self.out / "back.raw").write_bytes(bytes(FRAME_BYTES - 1) + b"\xff")
        with self.assertRaisesRegex(RuntimeError, "Frame changed"):
            save_frame(self.out)
        self.assertFalse((self.out / "first-frame.png").exists())

    def test_blank_display(self):
        for name in ("front.raw", "back.raw"):
            (self.out / name).write_bytes(b"\xff" * FRAME_BYTES)
        with self.assertRaisesRegex(RuntimeError, "black or white"):
            save_frame(self.out)
        self.assertFalse((self.out / "first-frame.png").exists())
