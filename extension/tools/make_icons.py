"""Regenerates icons/icon{16,32,48,128}.png (solid blue rounded square with a white bookmark). Standard library only."""
import struct
import zlib
from pathlib import Path

BLUE = (29, 111, 209, 255)
WHITE = (255, 255, 255, 255)
CLEAR = (0, 0, 0, 0)


def pixel(x, y, n):
    u, v = (x + 0.5) / n, (y + 0.5) / n
    r = 0.18
    cx = min(max(u, r), 1 - r)
    cy = min(max(v, r), 1 - r)
    if (u - cx) ** 2 + (v - cy) ** 2 > r * r:
        return CLEAR
    # bookmark: x 0.3..0.7, y 0.2..0.8 with a notch cut into the bottom
    if 0.3 <= u <= 0.7 and 0.2 <= v <= 0.8:
        notch = 0.8 - abs(u - 0.5) * 1.0 - 0.12
        if v > notch:
            return BLUE
        return WHITE
    return BLUE


def png(n):
    raw = b"".join(b"\x00" + b"".join(bytes(pixel(x, y, n)) for x in range(n)) for y in range(n))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "icons"
    out.mkdir(exist_ok=True)
    for size in (16, 32, 48, 128):
        (out / f"icon{size}.png").write_bytes(png(size))
