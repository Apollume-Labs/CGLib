"""Reading the size of an image from its first bytes, without decoding it.

A small file can hold a huge picture. This check comes before OpenCV reserves memory for it.
"""

from __future__ import annotations

import struct

# JPEG segments that hold the picture size.
_JPEG_SIZE = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
_JPEG_WITHOUT_LENGTH = {0x01, *range(0xD0, 0xD9)}


def image_size(data: bytes) -> tuple[int, int]:
    """(width, height) written in a PNG, JPEG, BMP, TIFF or WebP file."""
    try:
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            size = struct.unpack_from(">II", data, 16)
        elif data.startswith(b"\xff\xd8"):
            size = _jpeg(data)
        elif data.startswith(b"BM"):
            size = _bmp(data)
        elif data.startswith((b"II*\x00", b"MM\x00*")):
            size = _tiff(data)
        elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            size = _webp(data)
        else:
            raise ValueError("this file type cannot be read, use PNG, JPEG, BMP, TIFF or WebP")
    except (struct.error, IndexError, KeyError) as problem:
        raise ValueError("this picture is damaged") from problem
    return int(size[0]), int(size[1])


def _jpeg(data: bytes) -> tuple[int, ...]:
    at = 2
    while True:
        if data[at] != 0xFF:
            raise IndexError
        marker = data[at + 1]
        if marker == 0xFF:  # padding
            at += 1
        elif marker in _JPEG_WITHOUT_LENGTH:
            at += 2
        elif marker in _JPEG_SIZE:
            return struct.unpack_from(">HH", data, at + 5)[::-1]
        else:
            at += 2 + struct.unpack_from(">H", data, at + 2)[0]


def _bmp(data: bytes) -> tuple[int, ...]:
    if struct.unpack_from("<I", data, 14)[0] == 12:  # the first version of the format
        return struct.unpack_from("<HH", data, 18)
    width, height = struct.unpack_from("<ii", data, 18)
    return abs(width), abs(height)  # a negative height means that the first row is on top


def _tiff(data: bytes) -> tuple[int, ...]:
    order = "<" if data.startswith(b"II") else ">"
    start = struct.unpack_from(order + "I", data, 4)[0]
    values = {}
    for index in range(struct.unpack_from(order + "H", data, start)[0]):
        entry = start + 2 + 12 * index
        tag, kind = struct.unpack_from(order + "HH", data, entry)
        if tag in values:  # OpenCV would use the first one, and this function the last one
            raise KeyError(tag)
        if tag in (256, 257):
            values[tag] = struct.unpack_from(order + ("H" if kind == 3 else "I"), data, entry + 8)[
                0
            ]
    return values[256], values[257]


def _webp(data: bytes) -> tuple[int, ...]:
    kind = data[12:16]
    if kind == b"VP8X":
        return (
            1 + int.from_bytes(data[24:27], "little"),
            1 + int.from_bytes(data[27:30], "little"),
        )
    if kind == b"VP8L":
        bits = struct.unpack_from("<I", data, 21)[0]
        return 1 + (bits & 0x3FFF), 1 + (bits >> 14 & 0x3FFF)
    width, height = struct.unpack_from("<HH", data, 26)
    return width & 0x3FFF, height & 0x3FFF
