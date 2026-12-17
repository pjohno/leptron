#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Write the PNG sources of the artwork fixtures (solid colours, optional
transparent border). The WebP source was converted from webp-source.png
with ImageMagick ('magick webp-source.png -define webp:lossless=true ic.webp')."""
import struct
import sys
import zlib
from pathlib import Path


def png(path, width, height, rgb, border=0):
    rows = b""
    for y in range(height):
        row = b"\x00"
        for x in range(width):
            inside = border <= x < width - border and border <= y < height - border
            row += bytes(rgb) + (b"\xff" if inside else b"\x00")
        rows += row
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


src = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("src"))
png(src / "png/res/mipmap-mdpi/ic.png", 48, 48, (0xd0, 0x20, 0x20))
png(src / "png/res/mipmap-xxxhdpi/ic.png", 192, 192, (0x20, 0x50, 0xd0), border=16)
png(src / "webp-source.png", 144, 144, (0x20, 0xa0, 0x40), border=24)
png(src / "adaptive/res/mipmap-xxxhdpi/ic.png", 192, 192, (0xd0, 0x20, 0x20))
png(src / "adaptive/res/drawable-xhdpi/banner.png", 320, 180, (0x20, 0xc0, 0xc0))
