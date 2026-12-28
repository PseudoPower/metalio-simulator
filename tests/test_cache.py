import io
import struct
import unittest
import zipfile
import zlib
from unittest.mock import Mock

from cache import Card, snapshot, position, validate_text, validate_zip_archive


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        row = '{"title":"样例"}'.encode()
        self.data = (b'{"schema":1,"kind":"shelf","rows":2}\n' + (row+b"\n")*2 +
                     b'{"crc":"%08x"}\n' % zlib.crc32(row+row))

    def test_crc_omits_line_breaks(self):
        self.assertEqual(snapshot(self.data, "shelf"), 2)
        self.assertEqual(snapshot(b'{"schema":1,"kind":"catalog","rows":0}\n{"crc":"00000000"}\n',
                                  "catalog"), 0)

    def test_reject_bad_kind_crc_count_and_truncation(self):
        for data in (self.data.replace(b"shelf", b"catalog"), self.data.replace(b'":2', b'":0'),
                     self.data.replace("样".encode(), b"x"), self.data[:-1], self.data+b"junk\n"):
            with self.assertRaises(ValueError):
                snapshot(data, "shelf")

    def test_fallback_and_do_not_count_backup_twice(self):
        card = object.__new__(Card)
        card.root = {}
        files = {"shelf.jsonl": (False, 3, len(self.data)),
                 "shelf.jsonl.bak": (False, 4, len(self.data))}
        card.folder = lambda base, name: files if name == "a"*32 else {"a"*32: ()}
        card.chain = Mock(side_effect=[b"", self.data])
        stats = card.counts()
        self.assertEqual((stats.books, stats.backups, stats.invalid), (2, 1, 0))
        card.chain = Mock(return_value=self.data)
        self.assertEqual(card.counts().books, 2)
        card.chain = Mock(return_value=b"")
        self.assertEqual(card.counts().invalid, 1)

    def test_reject_fat_loop_and_follow_fragmented_file(self):
        card = object.__new__(Card)
        card.data = b"A"*512 + b"B"*512 + b"C"*512
        card.first = 0
        card.fat = struct.pack("<5H", 0, 0, 4, 0, 2)
        with self.assertRaises(ValueError):
            card.chain(2)
        card.fat = struct.pack("<5H", 0, 0, 4, 0, 0xffff)
        self.assertEqual(card.chain(2), b"A"*512 + b"C"*512)

    def test_chapter_and_position_integrity(self):
        text = "测试章节".encode()
        data = struct.pack("<4sII", b"WRT1", len(text), zlib.crc32(text)) + text
        validate_text(data)
        for bad in (data[:-1], data + b"x", data[:-1] + b"x", data[2:]):
            with self.assertRaises(ValueError):
                validate_text(bad)
        mark = struct.pack("<4sII", b"WRP1", 3, 6)
        mark += struct.pack("<I", zlib.crc32(mark))
        self.assertEqual(position(mark), (3, 6))
        for bad in (mark[:-1], mark + b"x", mark[:-1] + bytes([mark[-1] ^ 1])):
            with self.assertRaises(ValueError):
                position(bad)

    def test_position_summary(self):
        def saved(chapter=2, page=4, sequence=8):
            payload = struct.pack("<4s7I", b"WRP2", 57, 21, chapter, 3, page, 5, sequence)
            return payload + struct.pack("<I", zlib.crc32(payload))
        self.assertEqual(position(saved()), (57, 21))
        for bad in (saved(0), saved(4), saved(page=6), saved(sequence=0), saved()[:-1],
                    saved() + b"x", saved()[:20] + saved(page=3)[20:24] + saved()[24:]):
            with self.assertRaises(ValueError):
                position(bad)

    def test_wrc_and_epub_validation(self):
        def make_zip(entries):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
                for name, data in entries:
                    zf.writestr(name, data)
            return buf.getvalue()

        wrc = make_zip([("OEBPS/c1.xhtml", b"<html><body><p>ok</p></body></html>")])
        validate_zip_archive(wrc, "wrc")
        with self.assertRaises(ValueError):
            validate_zip_archive(wrc, "epub")
        with self.assertRaises(ValueError):
            validate_zip_archive(wrc[:-4], "wrc")
        epub = make_zip([
            ("mimetype", b"application/epub+zip"),
            ("META-INF/container.xml", b"<container/>"),
            ("OEBPS/content.opf", b"<package/>"),
        ])
        validate_zip_archive(epub, "epub")
        with self.assertRaises(ValueError):
            validate_zip_archive(epub, "wrc")
