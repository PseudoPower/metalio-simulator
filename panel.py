"""Metalio 470 display wiring and EPDiy packed-frame decoder."""
from PIL import Image

# I2C1: TCA9555 inputs released, SY7636A STATUS = power good, no faults.
# esp-emu's register files retain the driver's configuration writes.
PANEL_ARGS = (
    "--i2c-dev", "1:0x20,fill=0xff",
    "--i2c-dev", "1:0x62,fill=0,reg=0x07=0x01",
)

NATIVE_WIDTH = 1216
NATIVE_HEIGHT = 684
FRAME_BYTES = NATIVE_WIDTH * NATIVE_HEIGHT // 2


def decode(raw: bytes) -> Image.Image:
    if len(raw) != FRAME_BYTES:
        raise ValueError(f"Expected {FRAME_BYTES} bytes, got {len(raw)}")
    # epd_draw_pixel: even physical x occupies the low nibble.
    pixels = bytearray(2 * FRAME_BYTES)
    pixels[::2] = raw.translate(bytes((b & 15) * 17 for b in range(256)))
    pixels[1::2] = raw.translate(bytes((b >> 4) * 17 for b in range(256)))
    native = Image.frombytes("L", (NATIVE_WIDTH, NATIVE_HEIGHT), bytes(pixels))
    # Inverse of epd_logical_to_physical(x, y) = (y, 683 - x).
    return native.transpose(Image.Transpose.ROTATE_270)
