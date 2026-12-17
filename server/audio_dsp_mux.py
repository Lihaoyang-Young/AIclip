"""Bounded AAC-LC ADTS to M4A packaging for the private DSP pipeline."""
from __future__ import annotations

import array
import struct
import sys
from typing import Any, Callable


def _u32(*values: int) -> bytes:
    return struct.pack(">" + "I" * len(values), *values)


def _box(kind: bytes, data: bytes) -> bytes:
    return _u32(8 + len(data)) + kind + data


def _full(kind: bytes, data: bytes, flags: int = 0) -> bytes:
    return _box(kind, _u32(flags) + data)


def _descriptor(tag: int, data: bytes) -> bytes:
    if len(data) >= 128:
        raise ValueError("oversized AAC descriptor")
    return bytes((tag, len(data))) + data


_MATRIX = _u32(0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def _moov(sizes: array.array, samples: int, data_offset: int) -> bytes:
    count = len(sizes)
    media_samples = samples + 1024
    last_duration = media_samples - (count - 1) * 1024
    if not 1 <= last_duration <= 1024:
        raise ValueError("AAC encoder packet count/priming mismatch")
    mvhd = _full(b"mvhd", _u32(0, 0, 48000, samples, 0x10000)
                 + struct.pack(">H", 0x100) + b"\0" * 10 + _MATRIX + b"\0" * 24 + _u32(2))
    tkhd = _full(b"tkhd", _u32(0, 0, 1, 0, samples) + b"\0" * 8
                 + struct.pack(">hhhh", 0, 0, 0x100, 0) + _MATRIX + _u32(0, 0), 3)
    edts = _box(b"edts", _full(b"elst", _u32(1, samples, 1024) + struct.pack(">hh", 1, 0)))
    mdhd = _full(b"mdhd", _u32(0, 0, 48000, media_samples) + struct.pack(">HH", 0x55c4, 0))
    hdlr = _full(b"hdlr", _u32(0) + b"soun" + b"\0" * 12 + b"Audio\0")
    asc = b"\x11\x90"  # AAC LC, 48kHz, stereo.
    decoder = _descriptor(4, b"\x40\x15\x00\x00\x00" + _u32(192000, 192000)
                          + _descriptor(5, asc))
    esds = _full(b"esds", _descriptor(3, b"\x00\x01\x00" + decoder + _descriptor(6, b"\x02")))
    mp4a = _box(b"mp4a", b"\0" * 6 + struct.pack(">H", 1) + b"\0" * 8
                + struct.pack(">HHHHI", 2, 16, 0, 0, 48000 << 16) + esds)
    stsd = _full(b"stsd", _u32(1) + mp4a)
    entries = [(count - 1, 1024), (1, last_duration)] if last_duration != 1024 else [(count, 1024)]
    stts = _full(b"stts", _u32(len(entries)) + b"".join(_u32(*entry) for entry in entries))
    stsc = _full(b"stsc", _u32(1, 1, count, 1))
    big_endian_sizes = array.array("I", sizes)
    if sys.byteorder == "little":
        big_endian_sizes.byteswap()
    stsz = _full(b"stsz", _u32(0, count) + big_endian_sizes.tobytes())
    stco = _full(b"stco", _u32(1, data_offset))
    stbl = _box(b"stbl", stsd + stts + stsc + stsz + stco)
    dref = _full(b"dref", _u32(1) + _full(b"url ", b"", 1))
    minf = _box(b"minf", _full(b"smhd", b"\0" * 4) + _box(b"dinf", dref) + stbl)
    mdia = _box(b"mdia", mdhd + hdlr + minf)
    return _box(b"moov", mvhd + _box(b"trak", tkhd + edts + mdia))


def package_aac(stream: Any, handle: Any, samples: int,
                write: Callable[[Any, bytes], None]) -> None:
    """Drain a fixed AAC-LC ADTS stream into a seekable M4A."""
    write(handle, _box(b"ftyp", b"M4A " + _u32(0x200) + b"M4A isomiso2"))
    mdat_offset = handle.tell()
    write(handle, _u32(1) + b"mdat" + struct.pack(">Q", 16))
    data_offset = handle.tell()
    sizes = array.array("I")
    max_packets = (samples + 1023) // 1024 + 1
    while True:
        header = stream.read(7)
        if not header:
            break
        if len(header) != 7 or header[0] != 0xff or (header[1] & 0xf6) != 0xf0:
            raise ValueError("invalid ADTS packet header")
        if not (header[1] & 1):
            raise ValueError("unexpected ADTS CRC")
        profile = (header[2] >> 6) + 1
        rate_index = (header[2] >> 2) & 15
        channels = ((header[2] & 1) << 2) | (header[3] >> 6)
        length = ((header[3] & 3) << 11) | (header[4] << 3) | (header[5] >> 5)
        if profile != 2 or rate_index != 3 or channels != 2 or header[6] & 3 or length <= 7:
            raise ValueError("unexpected AAC codec configuration")
        if len(sizes) >= max_packets:
            raise ValueError("AAC packet count exceeds validated samples")
        payload = stream.read(length - 7)
        if len(payload) != length - 7:
            raise ValueError("truncated ADTS packet")
        write(handle, payload)
        sizes.append(len(payload))
    if not sizes:
        raise ValueError("empty AAC output")
    end = handle.tell()
    handle.seek(mdat_offset + 8)
    write(handle, struct.pack(">Q", end - mdat_offset))
    handle.seek(end)
    write(handle, _moov(sizes, samples, data_offset))
