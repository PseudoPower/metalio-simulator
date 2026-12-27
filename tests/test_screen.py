import unittest
from unittest.mock import Mock

from screen import Screen


class ProtocolTest(unittest.TestCase):
    def test_split_packets_and_batched_psram_reads(self):
        sock = Mock()
        data = b"11" * 8192
        sock.recv.side_effect = [b"+", b"$" + data, b"#00", b"+$ab#c", b"3"]
        self.assertEqual(Screen(sock).read(0x50000000, 8193), b"\x11" * 8192 + b"\xab")
        sent = [call.args[0].split(b"#")[0] for call in sock.sendall.call_args_list]
        self.assertEqual(sent, [b"$m50000000,2000", b"+", b"$m50002000,1", b"+"])

    def test_closed_channel(self):
        sock = Mock()
        sock.recv.return_value = b""
        with self.assertRaises(ConnectionError):
            Screen(sock).command("c")

    def test_bad_response(self):
        sock = Mock()
        sock.recv.return_value = b"+$ab#12"
        with self.assertRaisesRegex(ValueError, "checksum"):
            Screen(sock).read(0x50000000, 1)
