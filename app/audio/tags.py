from __future__ import annotations
import os
import shutil
import struct
import threading
from dataclasses import dataclass
from pathlib import Path

from app.audio.ffmpeg import _run

# MP3 and WAV both get an ID3 tag (WAV keeps it in an "id3 " chunk)
_TEXT_FRAMES = {"title": "TIT2", "artist": "TPE1", "album": "TALB", "album_artist": "TPE2", "composer": "TCOM",
                "genre": "TCON", "track": "TRCK", "disc": "TPOS", "copyright": "TCOP", "publisher": "TPUB",
                "encoded_by": "TENC", "tbpm": "TBPM", "bpm": "TBPM", "date": "TYER", "year": "TYER",
                "performer": "TPE3", "language": "TLAN"}
_ALIASES = {"albumartist": "album_artist", "tracknumber": "track", "discnumber": "disc", "description": "comment"}
# Technical values, and loudness values that would be wrong once the vocals change.
_SKIP = ("encoder", "major_brand", "minor_version", "compatible_brands", "handler_name", "vendor_id",
         "creation_time", "duration", "replaygain", "itunsmpb", "itunnorm")
_INFO = {"title": b"INAM", "artist": b"IART", "album": b"IPRD", "genre": b"IGNR", "date": b"ICRD",
         "comment": b"ICMT", "track": b"ITRK"}
_LIMIT = 20 * 1024 * 1024  # largest tag we will carry over


@dataclass
class Tags:
    id3: bytes   # complete ID3v2 tag, or empty
    info: dict   # basic fields, also written as WAV INFO (what many Windows tools read)


def parse_ffmetadata(text: str) -> dict:
    entries, key, buf, i = {}, None, "", 0
    while i <= len(text):
        ch = text[i] if i < len(text) else "\n"
        if ch == "\\" and i + 1 < len(text):
            buf += text[i + 1]
            i += 2
            continue
        if ch == "=" and key is None:
            key, buf = buf, ""
        elif ch == "\n":
            if key is not None:
                entries[key] = buf
            elif buf.startswith("["):  # chapters and streams follow; not needed
                break
            key, buf = None, ""
        else:
            buf += ch
        i += 1
    return entries


def _read_metadata(ffmpeg: Path, source: Path, work: Path, cancel: threading.Event) -> dict:
    merged = {}
    # OGG and OPUS keep tags on the audio stream, other formats on the file.
    for extra in (["-map_metadata", "0:s:a:0"], []):
        out = work / "tags.txt"
        out.unlink(missing_ok=True)
        _run([ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", source, *extra, "-f", "ffmetadata", out], cancel)
        if out.exists():
            merged.update(parse_ffmetadata(out.read_text(encoding="utf-8", errors="replace")))
    result = {}
    for key, value in merged.items():
        low = key.lower()
        if value and not low.startswith(_SKIP):
            result[_ALIASES.get(low, key if low not in _TEXT_FRAMES else low)] = value
    return result


def _read_cover(ffmpeg: Path, source: Path, work: Path, cancel: threading.Event) -> tuple[str, bytes] | None:
    out = work / "cover.bin"
    _run([ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", source, "-map", "0:v:0", "-frames:v", "1",
          "-c:v", "copy", "-f", "image2", "-update", "1", out], cancel)
    if not out.exists() or out.stat().st_size > _LIMIT:
        return None
    data = out.read_bytes()
    for magic, mime in ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG", "image/png")):
        if data.startswith(magic):
            return mime, data
    return None


def _syncsafe(n: int) -> bytes:
    return bytes((n >> shift) & 0x7F for shift in (21, 14, 7, 0))


def _id3_length(head: bytes) -> int:
    if len(head) < 10 or head[:3] != b"ID3":
        return 0
    size = 0
    for byte in head[6:10]:
        size = (size << 7) | (byte & 0x7F)
    return 10 + size + (10 if head[5] & 0x10 else 0)


def _original_id3(source: Path) -> bytes:
    with open(source, "rb") as f:
        head = f.read(10)
        length = _id3_length(head)
        if not length or head[3] not in (3, 4) or head[5] & 0x10 or length > _LIMIT:
            return b""
        tag = head + f.read(length - 10)
    return tag if len(tag) == length else b""


def build_id3(meta: dict, cover: tuple[str, bytes] | None = None) -> bytes:
    text = lambda s: s.encode("utf-16")  # includes the byte-order mark
    end = "\0".encode("utf-16")
    frames = []

    def add(name: str, body: bytes):
        frames.append(name.encode() + struct.pack(">I", len(body)) + b"\0\0" + body)

    used = set()
    for key, value in meta.items():
        low = key.lower()
        if low.startswith(("lyrics", "unsyncedlyrics", "unsynced lyrics", "wm/lyrics")):
            if "USLT" not in used:
                lang = low[7:10] if low.startswith("lyrics-") and len(low) >= 10 else "eng"
                add("USLT", b"\x01" + lang.encode("ascii", "replace")[:3].ljust(3, b"x") + end + text(value))
                used.add("USLT")
        elif low == "comment":
            add("COMM", b"\x01eng" + end + text(value))
        elif low in _TEXT_FRAMES:
            frame = _TEXT_FRAMES[low]
            if frame not in used:
                add(frame, b"\x01" + text(value[:4] if frame == "TYER" else value))
                used.add(frame)
        else:
            add("TXXX", b"\x01" + text(key + "\0") + text(value))
    if cover:
        add("APIC", b"\0" + cover[0].encode() + b"\0\x03\0" + cover[1])
    body = b"".join(frames)
    return b"ID3\x03\0\0" + _syncsafe(len(body)) + body if body else b""


def read_tags(ffmpeg: Path, source: Path, work: Path, cancel: threading.Event) -> Tags:
    meta = _read_metadata(ffmpeg, source, work, cancel)
    info = {k: v for k, v in meta.items() if k in _INFO}
    id3 = _original_id3(source) if source.suffix.lower() == ".mp3" else b""
    if not id3:
        id3 = build_id3(meta, _read_cover(ffmpeg, source, work, cancel))
    return Tags(id3, info)


def tag_mp3(path: Path, tags: Tags) -> None:
    if not tags.id3:
        return
    temp = path.with_name(path.name + ".tag")
    try:
        with open(path, "rb") as src, open(temp, "wb") as dst:
            src.seek(_id3_length(src.read(10)))
            dst.write(tags.id3)
            shutil.copyfileobj(src, dst, 1024 * 1024)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def tag_wav(path: Path, tags: Tags) -> None:
    def chunk(name: bytes, data: bytes) -> bytes:
        return name + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)

    extra = b""
    if tags.info:
        extra += chunk(b"LIST", b"INFO" + b"".join(
            chunk(_INFO[k], v.encode("utf-8") + b"\0") for k, v in tags.info.items()))
    if tags.id3:
        extra += chunk(b"id3 ", tags.id3)
    size = path.stat().st_size
    if not extra or size + len(extra) >= 2**32:
        return
    with open(path, "r+b") as f:
        if f.read(4) != b"RIFF":
            return
        if size % 2:
            extra = b"\0" + extra
        f.seek(0, os.SEEK_END)
        f.write(extra)
        f.seek(4)
        f.write(struct.pack("<I", size + len(extra) - 8))
