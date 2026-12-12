#!/usr/bin/env python3
"""draw_npcs.py — Vecinos de Isla Coral: los sprites de Gina y Brian con otra ropa.

Cambia los colores de cada fotograma quieto -> data/sprites/<quien>_<dir>_0.png
(el doctor Nakayama tiene sprites propios y no pasa por aquí).
"""
import colorsys
import struct
import subprocess
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPRITES = ROOT / "data/sprites"


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def read(path):
    w, h = struct.unpack(">II", path.read_bytes()[16:24])
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                         check=True, capture_output=True).stdout
    return w, h, [tuple(raw[i:i + 4]) for i in range(0, len(raw), 4)]


def write(path, w, h, px):
    raw = b"".join(b"\0" + b"".join(bytes(p) for p in px[y * w:(y + 1) * w]) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def shade(ramp, v):
    """Color de la rampa (oscuro, medio, claro) para v en 0..1."""
    v = min(max(v, 0), 1) * 2
    i = min(int(v), 1)
    a, b = rgb(ramp[i]), rgb(ramp[i + 1])
    return tuple(int(x + (y - x) * (v - i)) for x, y in zip(a, b))


# base, sombrero o pelo de arriba, chaqueta, coleta o franja roja, pantalón
NPCS = {
    "lia": ("gina", ("#14262c", "#23434c", "#3a6a74"), ("#0c3c4a", "#16708a", "#34a8c0"), ("#1c1416", "#3a2a2a", "#5a4440"), ("#0c3c4a", "#16708a", "#34a8c0")),
    "pescador": ("brian", ("#8a5a14", "#d89a24", "#f8d060"), ("#8a5a14", "#d89a24", "#f8d060"), ("#8a5a14", "#e0a83c", "#f8d060"), ("#22344a", "#3a587a", "#5a80a4")),
    "guarda": ("brian", ("#2c3a1c", "#54703a", "#80a05a"), ("#2c3a1c", "#54703a", "#80a05a"), ("#8a7a4a", "#c8b47a", "#e8d8a4"), ("#4a3c28", "#7a6646", "#a08a62")),
}


def recolor(w, h, px, hat, coat, red, pants):
    out = []
    for i, (r, g, b, a) in enumerate(px):
        if a < 128:
            out.append((0, 0, 0, 0)); continue
        y = i // w / h
        hue, sat, val = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        c = (r, g, b)
        if val < 0.13:
            c = (18, 16, 20)                                        # contorno
        elif y < 0.9 and (hue < 0.035 or hue > 0.93) and sat > 0.42 and not (0.3 < y < 0.46 and val > 0.75):
            c = shade(red, (val - 0.2) / 0.6)
        elif y < 0.29 and sat < 0.3 and val < 0.62:
            c = shade(hat, (val - 0.14) / 0.3)
        elif 0.44 < y < 0.74 and sat < 0.3 and val < 0.55:
            c = shade(coat, (val - 0.12) / 0.26)
        elif 0.7 <= y < 0.9 and val < 0.62 and sat < 0.6:
            c = shade(pants, (val - 0.12) / 0.4)
        out.append((*c, 255))
    return out


if __name__ == "__main__":
    for who, (base, hat, coat, red, pants) in NPCS.items():
        for d in ("up", "down", "left", "right"):
            w, h, px = read(SPRITES / f"{base}_{d}_0.png")
            write(SPRITES / f"{who}_{d}_0.png", w, h, recolor(w, h, px, hat, coat, red, pants))
    print("  data/sprites: " + ", ".join(NPCS))
