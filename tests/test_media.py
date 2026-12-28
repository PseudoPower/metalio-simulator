from datetime import datetime, timezone
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import media
from touch import devices, FT6336U


class MediaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    @patch.dict(os.environ, {"METALIO_DNS": ""})
    def test_choose_ipv4_from_mac_resolvers(self):
        conf = self.out / "resolv.conf"
        conf.write_text("nameserver ::1\nnameserver 192.0.2.3\nnameserver 192.0.2.4\n")
        self.assertEqual(media.resolver(conf), IPv4Address("192.0.2.3"))
        conf.write_text("nameserver ::1\n")
        self.assertIsNone(media.resolver(conf))
        os.environ["METALIO_DNS"] = "192.0.2.5"
        self.assertEqual(media.resolver(conf), IPv4Address("192.0.2.5"))
        os.environ["METALIO_DNS"] = "192.0.2.5,restrict=no"
        with self.assertRaises(ValueError):
            media.resolver(conf)

    @patch.dict(os.environ, {"METALIO_DNS": "192.0.2.3"})
    def test_same_card_different_connectivity(self):
        image = self.out / "sdcard.img"
        with image.open("wb") as file:
            file.truncate(media.CARD_SIZE)
        media.seed_card(self.out)
        data = json.loads((self.out / media.SETTINGS / "wificonfig.json").read_text())
        network, = data["networks"]

        def options(offline):
            args = media.peripherals(self.out, fresh=False, offline=offline)
            return dict(zip(args[::2], args[1::2]))

        online, offline = options(False), options(True)
        self.assertEqual(online["--sd"], image)
        self.assertEqual(offline["--sd"], image)
        self.assertEqual(online["--wifi-ssid"], network["ssid"])
        self.assertEqual(online["--wifi-password"], network["password"])
        self.assertIn("dns=192.0.2.3", online["--net"])
        self.assertNotIn("restrict=yes", online["--net"])
        self.assertIn("restrict=yes", offline["--net"])
        self.assertNotIn("dns=", offline["--net"])
        self.assertNotEqual(offline["--wifi-ssid"], network["ssid"])

    def test_fresh_has_no_sd(self):
        args = media.peripherals(self.out, fresh=True, offline=False)
        self.assertNotIn("--sd", args)
        self.assertIn("restrict=yes", args[1])
        self.assertEqual(list(self.out.iterdir()), [])

    def test_never_reformat_existing_card(self):
        path = self.out / "sdcard.img"
        path.write_bytes(b"original")
        with self.assertRaises(RuntimeError):
            media.card(self.out)
        self.assertEqual(path.read_bytes(), b"original")

    def test_incomplete_card_not_installed(self):
        with patch("media.format_card", side_effect=lambda root, path: path.write_bytes(b"x")):
            with self.assertRaises(RuntimeError):
                media.card(self.out)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_rtc_utc_calendar(self):
        with patch("touch.datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 27, 18, 35, 49, tzinfo=timezone.utc)
            board = devices(FT6336U())
            self.assertEqual(board[0x51].transact(b"\x02", 7), bytes.fromhex("49 35 18 27 00 12 26"))
        self.assertNotIn(0x51, devices(FT6336U(), rtc=False))

    def test_install_font_validation(self):
        bad = self.out / "notes.txt"
        bad.write_text("not a font", encoding="utf-8")
        with self.assertRaises(ValueError):
            media.install_font(self.out, bad)
        with self.assertRaises(ValueError):
            media.install_font(self.out, self.out / "missing.ttf")
