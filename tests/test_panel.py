import unittest

from panel import FRAME_BYTES, decode


class PanelTest(unittest.TestCase):
    def test_nibbles_and_portrait_orientation(self):
        data = bytearray([0xff]) * FRAME_BYTES
        data[0] = 0x21
        data[-1] = 0x43
        image = decode(bytes(data))
        self.assertEqual(image.size, (684, 1216))
        self.assertEqual(image.mode, "L")
        self.assertEqual(image.getpixel((683, 0)), 17)
        self.assertEqual(image.getpixel((683, 1)), 34)
        self.assertEqual(image.getpixel((0, 1214)), 51)
        self.assertEqual(image.getpixel((0, 1215)), 68)
        self.assertEqual(image.getpixel((0, 0)), 255)

    def test_all_gray_levels(self):
        data = bytes(range(16)) * (FRAME_BYTES // 16)
        image = decode(data)
        self.assertEqual(set(image.tobytes()), set(range(0, 256, 17)))

    def test_reject_truncated_frame(self):
        with self.assertRaises(ValueError):
            decode(bytes(FRAME_BYTES - 1))
