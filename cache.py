"""Read only the virtual FAT16 volume. Never extract files or print identifiers."""
from dataclasses import dataclass
import io
import json
from pathlib import Path
import re
import struct
import zipfile
import zlib

from media import CARD_SIZE, FONTS_TTF, SETTINGS, WEREAD


@dataclass
class Counts:
    shelves: int = 0
    books: int = 0
    catalogs: int = 0
    chapters: int = 0
    covers: int = 0
    invalid: int = 0
    backups: int = 0
    cached_chapters: int = 0
    positions: int = 0
    wrc_chapters: int = 0
    epubs: int = 0
    fonts: int = 0
    pending: int = 0
    conflicts: int = 0
    wrt_chapters: int = 0
    verified_wrt: int = 0
    wrz_chapters: int = 0


MAX_CHAPTER = 512 * 1024


def validate_zip_archive(data, kind):
    """Validate a libweread .wrc chapter container or whole-book .epub archive."""
    if len(data) < 22:
        raise ValueError("Truncated ZIP")
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            if zf.testzip() is not None:
                raise ValueError("Corrupt ZIP member")
            names = set(zf.namelist())
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid ZIP") from exc
    if kind == "wrc":
        if not any(re.fullmatch(r"OEBPS/c[0-9]+\.xhtml", n) for n in names):
            raise ValueError("Missing chapter XHTML in .wrc")
    elif kind == "epub":
        if not {"mimetype", "META-INF/container.xml", "OEBPS/content.opf"}.issubset(names):
            raise ValueError("Incomplete EPUB package")


def validate_text(data):
    if len(data) < 12:
        raise ValueError("Missing chapter header")
    magic, size, crc = struct.unpack_from("<4sII", data)
    text = data[12:]
    if (magic != b"WRT1" or not 0 < size <= MAX_CHAPTER or size != len(text) or
            crc != zlib.crc32(text) or b"\x00" in text or not text.decode("utf-8").strip("\ufeff \t\n\r\u3000")):
        raise ValueError("Invalid chapter")


def validate_wrz(data, expected_uid=None):
    if len(data) < 21 or data[:4] != b"WRZ1":
        raise ValueError("Invalid WRZ header")
    uid, fmt, flags, key_len, payload_len = struct.unpack_from("<iBBHI", data, 4)
    if (uid < 0 or (expected_uid is not None and uid != expected_uid) or
            fmt not in (1, 2) or flags > 1 or key_len >= 256 or
            not 0 < payload_len <= 4 * 1024 * 1024 or
            len(data) != 16 + key_len + payload_len + 4):
        raise ValueError("Invalid WRZ layout")
    crc, = struct.unpack_from("<I", data, len(data) - 4)
    if zlib.crc32(data[:-4]) != crc:
        raise ValueError("Invalid WRZ checksum")


def position(data):
    formats = {16: b"WRP1", 36: b"WRP2", 44: b"WRP3"}
    if len(data) not in formats:
        raise ValueError("Incomplete position")
    magic, uid, offset = struct.unpack_from("<4sII", data)
    crc, = struct.unpack_from("<I", data, len(data) - 4)
    if (magic != formats[len(data)] or uid > 0x7fffffff
            or offset >= MAX_CHAPTER or zlib.crc32(data[:-4]) != crc):
        raise ValueError("Invalid position")
    if magic == b"WRP3" and struct.unpack_from("<q", data, 32)[0] < 0:
        raise ValueError("Invalid position timestamp")
    if magic in (b"WRP2", b"WRP3"):
        chapter, chapters, page, pages, seq = struct.unpack_from("<5I", data, 12)
        if not (0 < chapter <= chapters <= 16384 and 0 < page <= pages <= MAX_CHAPTER and seq):
            raise ValueError("Invalid position summary")
    return uid, offset


def sync_flags(data):
    """Validate the firmware's write-ahead record without exposing reading data."""
    if len(data) != 92 or data[:4] != b"WRQ1":
        raise ValueError("Invalid queue length or magic")
    fields = struct.unpack("<23I", data)
    if fields[-1] != zlib.crc32(data[:-4]):
        raise ValueError("Invalid queue checksum")
    # WRQ1 starts with the same position and 64-bit timestamp as WRP3.
    mark = b"WRP3" + data[4:40]
    _, offset = position(mark + struct.pack("<I", zlib.crc32(mark)))
    flags, units, chapter, percent, overall, seconds, uid, _, start, cloud_percent, _, high = fields[10:22]
    if (flags > 15 or (flags & 2 and not flags & 1) or units > offset or
            not 0 < chapter <= 0x7fffffff or percent > 100 or (overall > 100 and overall != 0xffffffff)
            or seconds > 600 or (uid > 0x7fffffff and uid != 0xffffffff) or start > 0x7fffffff
            or cloud_percent > 100 or high > 0x7fffffff):
        raise ValueError("Invalid queue fields")
    return bool(flags & 1), bool(flags & 2)


def snapshot(data, kind):
    """Check schema, row count and CRC over the concatenated JSON rows."""
    lines = data.split(b"\n")
    if len(lines) < 3 or lines[-1] or any(len(line) > 4094 for line in lines):
        raise ValueError("Truncated snapshot")
    header = json.loads(lines[0])
    rows = len(lines) - 3
    if (header != {"schema": 1, "kind": kind, "rows": rows}
            or rows > (4096 if kind == "shelf" else 16384)):
        raise ValueError("Invalid snapshot header")
    crc = 0
    for line in lines[1:-2]:
        row = json.loads(line)
        if not isinstance(row, dict) or not isinstance(row.get("title"), str):
            raise ValueError("Invalid snapshot row")
        crc = zlib.crc32(line, crc)
    if lines[-2] != b'{"crc":"%08x"}' % crc:
        raise ValueError("Snapshot CRC mismatch")
    return rows


class Card:
    """Bounded reader for our unpartitioned, 512-byte cluster FAT16 images."""
    def __init__(self, path):
        with path.open("rb") as source:
            self.data = source.read(CARD_SIZE + 1)
        data = self.data
        if len(data) != CARD_SIZE or data[510:512] != b"\x55\xaa":
            raise ValueError("Invalid SD image")
        size, spc, reserved, copies, entries, sectors, _, length = struct.unpack_from("<HBHBHHBH", data, 11)
        root = (reserved + copies * length) * 512
        self.first = root + entries * 32
        self.fat = data[reserved * 512:(reserved + length) * 512]
        if ((size, spc, copies, sectors) != (512, 1, 2, CARD_SIZE // 512)
                or not 0 < root < self.first < CARD_SIZE or length * 256 < (CARD_SIZE - self.first) // 512 + 2):
            raise ValueError("Unexpected FAT layout")
        self.root = self.directory(data[root:self.first])

    def chain(self, cluster):
        result = bytearray()
        seen = set()
        while cluster < 0xfff8:
            pos = self.first + (cluster - 2) * 512
            if cluster < 2 or pos + 512 > len(self.data) or cluster in seen:
                raise ValueError("Invalid FAT chain")
            seen.add(cluster)
            result.extend(self.data[pos:pos + 512])
            cluster = struct.unpack_from("<H", self.fat, 2 * cluster)[0]
        return bytes(result)

    @staticmethod
    def directory(data):
        files = {}
        long_name = b""
        for pos in range(0, len(data), 32):
            entry = data[pos:pos + 32]
            if entry[0] == 0:
                break
            attr = entry[11]
            if entry[0] == 0xe5:
                long_name = b""
                continue
            if attr == 15:
                if entry[0] & 64:
                    long_name = b""
                long_name = entry[1:11] + entry[14:26] + entry[28:32] + long_name
                continue
            if long_name:
                name = long_name.decode("utf-16le", "replace").split("\x00")[0]
                long_name = b""
            else:
                short = entry[:8].rstrip() + b"." + entry[8:11].rstrip()
                name = short.rstrip(b".").decode("ascii", "replace")
            if name and not attr & 8 and name not in (".", ".."):
                cluster, length = struct.unpack_from("<HI", entry, 26)
                files[name.lower()] = (bool(attr & 16), cluster, length)
        return files

    def folder(self, files, name):
        is_dir, cluster, _ = files.get(name, (False, 0, 0))
        return self.directory(self.chain(cluster)) if is_dir else {}

    def account_files(self, base):
        # Only visit the expected v2 directories. The legacy flat files remain
        # visible on unconverted cards. Use relative names for version isolation.
        files = dict(base)

        def add(folder, prefix):
            files.update((prefix + name, meta) for name, meta in folder.items() if not meta[0])

        for part in ("covers", "progress"):
            if part in base:
                add(self.folder(base, part), part + "/")
        if "books" in base:
            books = self.folder(base, "books")
            for book in books:
                versions = self.folder(books, book)
                for version in versions:
                    if not re.fullmatch(r"v-?[0-9]+", version):
                        continue
                    folder = self.folder(versions, version)
                    prefix = f"books/{book}/{version}/"
                    add(folder, prefix)
                    chapters = self.folder(folder, "chapters")
                    for bucket in chapters:
                        if bucket.isdecimal():
                            add(self.folder(chapters, bucket), f"{prefix}chapters/{bucket}/")
        return files

    def counts(self):
        stats = Counts()
        fonts_dir = self.root
        for name in FONTS_TTF.parts:
            fonts_dir = self.folder(fonts_dir, name)
        stats.fonts = sum(1 for n, meta in fonts_dir.items()
                          if len(meta) == 3 and not meta[0] and meta[2]
                          and not n.startswith(".") and n.endswith((".ttf", ".otf")))
        base = self.root
        for name in WEREAD.parts:
            base = self.folder(base, name)
        if not base:
            legacy = self.root
            for name in (SETTINGS / "system/weread").parts:
                legacy = self.folder(legacy, name)
            base = legacy
        for account in base:
            if not re.fullmatch("[0-9a-f]{32}", account):
                continue
            files = self.account_files(self.folder(base, account))
            stats.covers += sum(1 for n, (d, _, size) in files.items()
                                if not d and size and re.fullmatch(r"(?:[0-9a-f]{32}\.img|covers/[^/]+\.a2l8)", n))
            names = {n.removesuffix(".bak") for n in files}
            counted = set()
            indexes = {}
            for name in names:
                chapter = re.fullmatch(r"(books/[^/]+/v-?[0-9]+/chapters/)([0-9]+)/([0-9]+)(?:\.wrt|t?\.wr[cz])", name)
                if chapter:
                    uid = int(chapter[3])
                    if uid > 0x7fffffff or uid // 256 != int(chapter[2]):
                        stats.invalid += 1
                        continue
                    kind = "text" if name.endswith(".wrt") else ("wrz" if name.endswith(".wrz") else "wrc")
                elif re.fullmatch(r"books/[^/]+/v-?[0-9]+/toc\.jsonl", name):
                    kind = "catalog"
                elif re.fullmatch(r"books/[^/]+/v-?[0-9]+/book\.epub", name):
                    kind = "epub"
                elif re.fullmatch(r"progress/[^/]+-v-?[0-9]+\.wr[qp]", name):
                    kind = "queue" if name.endswith(".wrq") else "position"
                elif name == "shelf.jsonl":
                    kind = "shelf"
                elif re.fullmatch(r"toc-[0-9a-f]{32}\.jsonl", name):
                    kind = "catalog"
                elif re.fullmatch(r"ch-[0-9a-f]{32}-[0-9]+\.wrt", name):
                    kind = "text"
                elif re.fullmatch(r"[0-9a-f]{32}\.wrc", name):
                    kind = "wrc"
                elif re.fullmatch(r"[0-9a-f]{32}\.epub", name):
                    kind = "epub"
                elif re.fullmatch(r"pos-[0-9a-f]{32}\.wrp", name):
                    kind = "position"
                elif re.fullmatch(r"pos-[0-9a-f]{32}\.wrq", name):
                    kind = "queue"
                else:
                    continue
                for suffix in ("", ".bak"):
                    if name + suffix not in files:
                        continue
                    directory, cluster, size = files[name + suffix]
                    try:
                        data = self.chain(cluster)
                        if directory or len(data) < size:
                            raise ValueError("Truncated file")
                        if kind == "text":
                            validate_text(data[:size])
                        elif kind == "wrz":
                            validate_wrz(data[:size], uid if chapter else None)
                        elif kind in ("wrc", "epub"):
                            validate_zip_archive(data[:size], kind)
                        elif kind == "position":
                            position(data[:size])
                        elif kind == "queue":
                            pending, conflict = sync_flags(data[:size])
                        else:
                            rows = snapshot(data[:size], kind)
                    except ValueError:
                        continue
                    stats.backups += bool(suffix)
                    if kind == "shelf":
                        stats.shelves += 1
                        stats.books += rows
                    elif kind in ("text", "wrc", "wrz"):
                        identity = (chapter[1], uid) if chapter else name
                        if identity not in counted:
                            stats.cached_chapters += 1
                            counted.add(identity)
                        stats.wrc_chapters += kind == "wrc"
                        stats.wrz_chapters += kind == "wrz"
                        stats.wrt_chapters += kind == "text"
                        if chapter and kind == "text" and not suffix:
                            index = name.rsplit("/", 1)[0] + "/wrt.idx"
                            if index in files:
                                if index not in indexes:
                                    _, start, length = files[index]
                                    indexes[index] = self.chain(start)[:length]
                                slot = uid % 256 * 12
                                entry = indexes[index][slot:slot + 12]
                                stats.verified_wrt += entry == struct.pack("<I", uid + 1) + data[4:12]
                    elif kind == "epub":
                        stats.epubs += 1
                    elif kind == "position":
                        stats.positions += 1
                    elif kind == "queue":
                        stats.pending += pending
                        stats.conflicts += conflict
                    else:
                        stats.catalogs += 1
                        stats.chapters += rows
                    break
                else:
                    stats.invalid += 1
        return stats


if __name__ == "__main__":
    path = Path(__file__).resolve().parent / "out/live/sdcard.img"
    if not path.exists():
        raise SystemExit("请先运行 make login 创建 SD 卡并同步书架。")
    stats = Card(path).counts()
    print(f"书架 {stats.shelves} 份，共 {stats.books} 本书，目录 {stats.catalogs} 份，"
          f"共 {stats.chapters} 章，封面文件 {stats.covers} 个。")
    print(f"已缓存正文 {stats.cached_chapters} 章，WRT {stats.wrt_chapters} 章"
          f"（完整校验 {stats.verified_wrt} 章），WRC {stats.wrc_chapters} 章，"
          f"原包 WRZ {stats.wrz_chapters} 章，"
          f"完整 EPUB {stats.epubs} 本，已保存进度 {stats.positions} 份，外置字体 {stats.fonts} 个。")
    print(f"待同步 {stats.pending} 本，其中冲突 {stats.conflicts} 本。")
    print(f"使用备份 {stats.backups} 份，损坏 {stats.invalid} 份。")
    if stats.invalid or not stats.shelves:
        raise SystemExit("未检测到完整书架，或存在损坏的快照。")
