#!/usr/bin/env python3
"""build_level.py — Texturas del nivel para el GU (T8 con swizzle + CLUT ABGR).

  data/niveles/<nivel>.png      -> assets/levels/<nivel>.raw
      CLUT (1024 B) + dos franjas verticales de 512x544 (ver src/psp/sprite.h)
  data/sprites/<quien>_<dir>_<frame>.png -> assets/sprites.raw
      CLUT normal + CLUT apagada (rivales vencidos) + atlas 256x256

Uso: python3 tools/build_level.py   (necesita ffmpeg para leer los PNG)
"""
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_model import swizzle  # noqa: E402
from modelado import cuantizar  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LEVELS = ["reserva_norte"]
MAP_W, MAP_H, STRIP_W = 960, 544, 512

# Deben coincidir con src/scene/app.h (WG_SPR_*).
ATLAS, CELL_W, CELL_H, FIG_H = 256, 40, 52, 50
WHO = ["gina", "brian"]
DIRS = ["up", "down", "left", "right"]


def read_png(path):
    """(ancho, alto, bytes RGBA)."""
    head = path.read_bytes()[16:24]
    w, h = struct.unpack(">II", head)
    data = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "rawvideo",
                           "-pix_fmt", "rgba", "-"], check=True, capture_output=True).stdout
    if len(data) != w * h * 4:
        sys.exit(f"ERROR: {path}: tamaño inesperado")
    return w, h, data


def clut(colors, first=()):
    entries = list(first) + [0xFF000000 | c[2] << 16 | c[1] << 8 | c[0] for c in colors]
    return struct.pack("<256I", *(entries + [0] * (256 - len(entries))))


def build_map(name):
    w, h, px = read_png(ROOT / "data/niveles" / f"{name}.png")
    if (w, h) != (MAP_W, MAP_H):
        sys.exit(f"ERROR: {name}.png mide {w}x{h}, esperaba {MAP_W}x{MAP_H}")
    colors, idx = cuantizar([tuple(px[i:i + 3]) for i in range(0, len(px), 4)])
    out = clut(colors)
    for x0 in (0, STRIP_W):
        strip = bytearray()
        for y in range(h):
            row = idx[y * w + x0:y * w + min(x0 + STRIP_W, w)]
            strip += bytes(row) + bytes(STRIP_W - len(row))
        out += swizzle(bytes(strip), STRIP_W, h)
    dest = ROOT / "assets/levels" / f"{name}.raw"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(out)
    print(f"  {dest.name}: {len(colors)} colores, {len(out)} B")


def fill_soles(w, h, px):
    """Pinta de blanco los huecos cerrados de los pies: el recorte del original
    se llevó las suelas blancas junto con el fondo."""
    clear = {i for i in range(w * h) if px[i * 4 + 3] < 128}
    stack = [i for i in clear if i % w in (0, w - 1) or i // w in (0, h - 1)]
    outside = set(stack)
    while stack:
        i = stack.pop()
        for j, ok in ((i - 1, i % w), (i + 1, (i + 1) % w), (i - w, i >= w), (i + w, i < w * (h - 1))):
            if ok and j in clear and j not in outside:
                outside.add(j)
                stack.append(j)
    out = bytearray(px)
    for i in clear - outside:
        if i // w >= h * 0.82:
            out[i * 4:i * 4 + 4] = bytes((228, 224, 224, 255))
    return w, h, bytes(out)


def shrink(w, h, px, height):
    """Reduce por áreas (color premultiplicado) a `height` filas; alfa binario."""
    k = h / height
    width = round(w / k)
    out = []
    for oy in range(height):
        for ox in range(width):
            acc, area = [0.0] * 4, 0.0
            y = int(oy * k)
            while y < min(h, (oy + 1) * k):
                fy = min(y + 1, (oy + 1) * k) - max(y, oy * k)
                x = int(ox * k)
                while x < min(w, (ox + 1) * k):
                    f = fy * (min(x + 1, (ox + 1) * k) - max(x, ox * k))
                    i = (y * w + x) * 4
                    a = px[i + 3] / 255 * f
                    for c in range(3):
                        acc[c] += px[i + c] * a
                    acc[3] += a
                    area += f
                    x += 1
                y += 1
            opaque = area > 0 and acc[3] / area >= 0.5
            out.append(tuple(int(acc[c] / acc[3] + 0.5) for c in range(3)) if opaque else None)
    return width, out


def build_sprites():
    atlas = [None] * (ATLAS * ATLAS)
    for c, who in enumerate(WHO):
        for r, d in enumerate(DIRS):
            for f in range(3):
                src = read_png(ROOT / "data/sprites" / f"{who}_{d}_{f}.png")
                w, img = shrink(*fill_soles(*src), FIG_H)
                if w > CELL_W:
                    sys.exit(f"ERROR: {who}_{d}_{f} no cabe en la celda ({w} px)")
                x0 = (c * 3 + f) * CELL_W + (CELL_W - w) // 2
                y0 = r * CELL_H + CELL_H - FIG_H
                for i, p in enumerate(img):
                    atlas[(y0 + i // w) * ATLAS + x0 + i % w] = p
    colors, idx = cuantizar([p for p in atlas if p], 255)
    it = iter(idx)
    data = bytes(next(it) + 1 if p else 0 for p in atlas)      # índice 0 = transparente
    gray = []
    for p in colors:
        lum = 0.3 * p[0] + 0.59 * p[1] + 0.11 * p[2]
        gray.append(tuple(int((lum + (v - lum) * 0.35) * 0.85) for v in p))
    dest = ROOT / "assets/sprites.raw"
    dest.write_bytes(clut(colors, (0,)) + clut(gray, (0,)) + swizzle(data, ATLAS, ATLAS))
    print(f"  {dest.name}: {len(colors)} colores, {dest.stat().st_size} B")
    return atlas


def preview(atlas, path):
    """Atlas ampliado x4 sobre verde, para revisarlo a ojo."""
    raw = b"".join(bytes(p or (120, 150, 90)) for p in atlas)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", f"{ATLAS}x{ATLAS}", "-i", "-", "-vf", "scale=iw*4:-1:flags=neighbor",
                    "-frames:v", "1", path], input=raw, check=True)


if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        sys.exit("AVISO: sin ffmpeg no se regeneran las texturas del nivel (se usan las del repo)"
                 if not (ROOT / "assets/sprites.raw").exists() else 0)
    for level in LEVELS:
        build_map(level)
    sheet = build_sprites()
    if len(sys.argv) > 2 and sys.argv[1] == "--ver":
        preview(sheet, sys.argv[2])
