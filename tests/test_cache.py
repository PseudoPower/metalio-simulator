import io
import struct
import unittest
import zipfile
import zlib
from unittest.mock import Mock

from cache import Card, snapshot, position, sync_flags, validate_text, validate_wrz, validate_zip_archive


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

    def test_v2_full_text_and_illustrated_same_uid(self):
        text = "河边".encode()
        wrt = struct.pack("<4sII", b"WRT1", len(text), zlib.crc32(text)) + text
        index = bytes(24) + struct.pack("<I", 259) + wrt[4:12]
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("OEBPS/c258.xhtml", b"<html/>")
        data = {2: wrt, 3: index, 4: archive.getvalue()}
        card = object.__new__(Card)
        card.root = {}
        card.folder = lambda base, name: {"a"*32: ()} if name == "weread" else {}
        prefix = "books/demo/v7/chapters/1/"
        card.account_files = lambda base: {prefix + name: (False, i, len(data[i]))
                                           for name, i in (("258.wrt", 2), ("wrt.idx", 3), ("258t.wrc", 4))}
        card.chain = data.__getitem__
        stats = card.counts()
        self.assertEqual((stats.cached_chapters, stats.wrt_chapters, stats.verified_wrt,
                          stats.wrc_chapters, stats.invalid), (1, 1, 1, 1, 0))
        data[3] = index[:-1]
        self.assertEqual(card.counts().verified_wrt, 0)
        data[3] = index
        data[2] = wrt[:-1] + b"x"
        stats = card.counts()
        self.assertEqual((stats.cached_chapters, stats.verified_wrt, stats.invalid), (1, 0, 1))

    def test_v2_wrz_raw_package_validation(self):
        key = b"encKeyB64=="
        payload = b"PK\x03\x04dummy-encrypted-zip"
        body = struct.pack("<4siBBHI", b"WRZ1", 258, 1, 1, len(key), len(payload)) + key + payload
        wrz = body + struct.pack("<I", zlib.crc32(body))
        validate_wrz(wrz, 258)
        with self.assertRaises(ValueError):
            validate_wrz(wrz, 259)
        with self.assertRaises(ValueError):
            validate_wrz(wrz[:-5] + bytes([wrz[-5] ^ 1]) + wrz[-4:], 258)
        card = object.__new__(Card)
        card.root = {}
        card.folder = lambda base, name: {"a"*32: ()} if name == "weread" else {}
        prefix = "books/demo/v7/chapters/1/"
        card.account_files = lambda base: {prefix + "258.wrz": (False, 5, len(wrz))}
        card.chain = lambda c: wrz
        stats = card.counts()
        self.assertEqual((stats.cached_chapters, stats.wrz_chapters, stats.invalid), (1, 1, 0))

    def test_position_summary(self):
        def saved(chapter=2, page=4, sequence=8):
            payload = struct.pack("<4s7I", b"WRP2", 57, 21, chapter, 3, page, 5, sequence)
            return payload + struct.pack("<I", zlib.crc32(payload))
        self.assertEqual(position(saved()), (57, 21))
        for bad in (saved(0), saved(4), saved(page=6), saved(sequence=0), saved()[:-1],
                    saved() + b"x", saved()[:20] + saved(page=3)[20:24] + saved()[24:]):
            with self.assertRaises(ValueError):
                position(bad)

    def test_wrp3_time_and_backup_precedence(self):
        def mark(t, uid=57, page=4, seq=8, magic=b"WRP3"):
            payload = struct.pack("<4s7IQ", magic, uid, 21, 2, 3, page, 5, seq, t)
            return payload + struct.pack("<I", zlib.crc32(payload))
        for t in (0, 1, 1735000000, 2**32 + 10, 2**63-1):
            self.assertEqual(position(mark(t)), (57, 21))
        good = mark(1735000000)
        broken = good[:39] + bytes([good[39] ^ 1]) + good[40:]
        for bad in (broken, good[:-1], good + b"x", mark(2**63), mark(1, uid=2**31),
                    mark(1, magic=b"WRP2"), mark(1, page=0), mark(1, seq=0)):
            with self.assertRaises(ValueError):
                position(bad)
        card = object.__new__(Card)
        card.root = {}
        name = "pos-" + "b"*32 + ".wrp"
        files = {name: (False, 3, 44), name+".bak": (False, 4, 44)}
        card.folder = lambda base, n: files if n == "a"*32 else ({"a"*32: ()} if n == "weread" else {})
        card.chain = Mock(return_value=good)
        self.assertEqual(card.counts().backups, 0)
        card.chain.assert_called_once_with(3)
        card.chain = Mock(side_effect=[broken, good])
        stats = card.counts()
        self.assertEqual((stats.positions, stats.invalid, stats.backups), (1, 0, 1))

    def test_pending_and_conflict_records(self):
        def queue(flags, units=7):
            payload = struct.pack("<4s21I", b"WRQ1", 57, 21, 2, 3, 4, 5, 8, 30, 0,
                                  flags, units, 2, 30, 50, 7, 57, 2, 1, 1, 12, 0)
            return payload + struct.pack("<I", zlib.crc32(payload))
        self.assertEqual(sync_flags(queue(12)), (False, False))
        self.assertEqual(sync_flags(queue(1)), (True, False))
        self.assertEqual(sync_flags(queue(15)), (True, True))
        for bad in (queue(2), queue(16), queue(1, 25), queue(1)[:-1], queue(3)[:-4]+queue(1)[-4:]):
            with self.assertRaises(ValueError):
                sync_flags(bad)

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
