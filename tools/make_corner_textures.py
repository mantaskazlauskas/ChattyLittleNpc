#!/usr/bin/env python3
"""Generate the two corner textures Widgets.CreateSkin draws rounded corners with.

Both are 128x128 white PNGs whose alpha carries the shape; the addon tints them
with vertex colours, so these two files cover every colour and opacity.

- RoundCorner.png: a quarter disc of radius 128 centred on the bottom-right
  pixel corner. Drawn tinted, it is a fill corner or (masked) a border arc.
- RoundCornerHole.png: opaque except a quarter disc of radius 64 (half the
  texture) around the same corner. Used as a mask, it cuts the inside out of a
  border arc. The radius is half the texture so its far edges stay opaque: the
  addon zooms it with texture coordinates past the edge, and CLAMP repeats the
  edge pixels there.

Run from the repo root: python tools/make_corner_textures.py
"""
import os
import struct
import zlib

SIZE = 128
SS = 4  # supersamples per axis, for anti-aliased edges
OUT = os.path.join('ChattyLittleNpc', 'Media')


def coverage(px, py, radius):
    """Share of pixel (px, py) inside the disc of `radius` around (SIZE, SIZE)."""
    inside = 0
    for sy in range(SS):
        for sx in range(SS):
            x = px + (sx + 0.5) / SS
            y = py + (sy + 0.5) / SS
            if (SIZE - x) ** 2 + (SIZE - y) ** 2 <= radius * radius:
                inside += 1
    return inside / (SS * SS)


def write_png(path, alpha_of):
    rows = bytearray()
    for py in range(SIZE):
        rows.append(0)  # filter: none
        for px in range(SIZE):
            rows += bytes((255, 255, 255, round(alpha_of(px, py) * 255)))

    def chunk(tag, data):
        body = tag + data
        return struct.pack('>I', len(data)) + body + struct.pack('>I', zlib.crc32(body) & 0xFFFFFFFF)

    png = b'\x89PNG\r\n\x1a\n'
    png += chunk(b'IHDR', struct.pack('>IIBBBBB', SIZE, SIZE, 8, 6, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(bytes(rows), 9))
    png += chunk(b'IEND', b'')
    with open(path, 'wb') as f:
        f.write(png)


def main():
    os.makedirs(OUT, exist_ok=True)
    write_png(os.path.join(OUT, 'RoundCorner.png'), lambda x, y: coverage(x, y, SIZE))
    write_png(os.path.join(OUT, 'RoundCornerHole.png'), lambda x, y: 1 - coverage(x, y, SIZE / 2))
    print('wrote', OUT)


if __name__ == '__main__':
    main()
