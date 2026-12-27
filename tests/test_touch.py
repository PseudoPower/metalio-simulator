import unittest

from touch import FT6336U, devices


class TouchTest(unittest.TestCase):
    def setUp(self):
        self.touch = FT6336U()

    def read(self):
        return self.touch.transact(b"\x02", 6)

    def test_controller_and_mode(self):
        for reg, value in [(0xa3, 0x64), (0x9f, 0x26), (0xa6, 4)]:
            self.assertEqual(self.touch.transact(bytes([reg]), 1), bytes([value]))
        self.touch.transact(b"\xa4\x00", 0)
        self.assertEqual(self.touch.transact(b"\xa4", 1), b"\x00")
        self.assertEqual(self.read()[0], 0)

    def test_tap_cannot_disappear_between_polls(self):
        self.touch.post("down", 683, 1215)
        self.touch.post("up")
        self.assertIs(self.touch.poll(), False)
        self.assertIsNone(self.touch.poll())
        self.assertEqual(self.read(), bytes([1, 2, 171, 4, 191, 32]))
        self.assertIs(self.touch.poll(), True)
        self.assertEqual(self.read()[0], 0)
        self.assertIsNone(self.touch.poll())

    def test_move_and_hold(self):
        self.touch.post("down", 100, 200)
        self.touch.poll()
        self.assertEqual(self.read()[1], 0)
        self.assertEqual(self.read()[1], 0x80)
        self.touch.post("move", 200, 100)
        self.touch.post("move", 400, 800)
        self.touch.poll()
        self.assertEqual(self.read(), bytes([1, 0x81, 144, 3, 32, 32]))

    def test_cover_keys_and_rapid_second_press(self):
        for x in (200, 100, 300):
            self.touch.post("down", x, 1600)
            self.touch.post("up")
        for x in (200, 100, 300):
            self.assertIs(self.touch.poll(), False)
            self.assertEqual(self.read(), bytes([1, x >> 8, x & 255, 6, 64, 32]))
            self.assertIs(self.touch.poll(), True)
            self.assertIsNone(self.touch.poll())
            self.assertEqual(self.read()[0], 0)

    def test_panel_registers_on_same_bus(self):
        board = devices(self.touch)
        self.assertIs(board[0x38], self.touch)
        self.assertEqual(board[0x20].transact(b"\x00", 2), b"\xff\xff")
        board[0x62].transact(b"\x01\x12\x34", 0)
        self.assertEqual(board[0x62].transact(b"\x01", 1), b"\x12")
        self.assertEqual(board[0x62].transact(b"", 1), b"\x34")
        self.assertEqual(board[0x62].transact(b"\x07", 1), b"\x01")
