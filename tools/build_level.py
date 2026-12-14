#!/usr/bin/env python3
"""build_level.py — Texturas del nivel para el GU (T8 con swizzle + CLUT ABGR).

  data/niveles/<nivel>.png      -> assets/levels/<nivel>.raw
      CLUT (1024 B) + dos franjas verticales de 512x544 (ver src/psp/sprite.h)
  data/sprites/<quien>_<dir>_<frame>.png -> assets/sprites.raw
      CLUT normal + CLUT apagada (el no elegido) + atlas 256x256
  data/portraits/<quien>.png     -> assets/portraits.raw
      por personaje: CLUT normal + CLUT apagada + textura 256x256
  data/sprites/<vecino>_<dir>_0.png -> assets/npcs.raw      CLUT + atlas 256x256
  data/sprites/doctor<n>_<dir>_0.png -> assets/doctors.raw  CLUT + atlas 512x256
  data/sprites/starters.png      -> assets/starters.raw     CLUT + textura 512x64
  data/escenarios/<id>.png (+ <id>_delante.png) -> assets/scenery/<id>.raw
      CLUT + fondo 512x256, CLUT + capa delantera 256x64 (índice 0 transparente)

Uso: python3 tools/build_level.py   (necesita ffmpeg para leer los PNG)
"""
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_model import swizzle  # noqa: E402
from convert_data import DOCTOR_SPRITES, LEVELS, NPC_SPRITES, SCENERIES  # noqa: E402
from modelado import cuantizar  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAP_W, MAP_H, STRIP_W = 960, 544, 512
# Deben coincidir con WG_SCENERY_* de src/scene/app.h.
SCENERY_W, SCENERY_H, FRONT_W, FRONT_H, FRONT_ROWS = 512, 256, 256, 64, 40

# Deben coincidir con src/scene/app.h (WG_SPR_*).
ATLAS, CELL_W, CELL_H, FIG_H = 256, 40, 52, 50
WHO = ["gina", "brian"]
DIRS = ["up", "down", "left", "right"]

# Deben coincidir con WG_PORTRAIT_* de src/scene/app.h.
PORTRAIT_W, PORTRAIT_H, PORTRAIT_SRC = 168, 204, 20 / 3
EDGE_LEVELS = 15      # entradas de la paleta para el borde negro suavizado
# Huecos de fondo encerrados por la figura (píxel del original).
PORTRAIT_HOLES = {"gina": [(402, 480)], "brian": [(546, 570)]}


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
    if w > MAP_W or h > MAP_H:
        sys.exit(f"ERROR: {name}.png mide {w}x{h}, máximo {MAP_W}x{MAP_H}")
    colors, small = cuantizar([tuple(px[i:i + 3]) for i in range(0, len(px), 4)])
    # Los mapas menores se rellenan a la derecha y abajo: la cámara no llega ahí.
    idx = b"".join(bytes(small[y * w:(y + 1) * w]) + bytes(MAP_W - w) for y in range(h)) + bytes(MAP_W * (MAP_H - h))
    w, h = MAP_W, MAP_H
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


def draw_cells(people, frames, width=ATLAS):
    """Atlas con los personajes en columnas (por fotograma) y las direcciones en filas."""
    atlas = [None] * (width * ATLAS)
    for c, who in enumerate(people):
        for r, d in enumerate(DIRS):
            for f in range(frames):
                src = read_png(ROOT / "data/sprites" / f"{who}_{d}_{f}.png")
                w, img = shrink(*fill_soles(*src), FIG_H)
                if w > CELL_W:
                    sys.exit(f"ERROR: {who}_{d}_{f} no cabe en la celda ({w} px)")
                x0 = (c * frames + f) * CELL_W + (CELL_W - w) // 2
                y0 = r * CELL_H + CELL_H - FIG_H
                for i, p in enumerate(img):
                    atlas[(y0 + i // w) * width + x0 + i % w] = p
    return atlas


def build_people(name, people, width):
    atlas = draw_cells(people, 1, width)
    colors, idx = cuantizar([p for p in atlas if p], 255)
    it = iter(idx)
    data = bytes(next(it) + 1 if p else 0 for p in atlas)
    dest = ROOT / "assets" / name
    dest.write_bytes(clut(colors, (0,)) + swizzle(data, width, ATLAS))
    print(f"  {dest.name}: {len(colors)} colores, {dest.stat().st_size} B")


def build_starters():
    w, h, px = read_png(ROOT / "data/sprites/starters.png")
    colors, idx = cuantizar([tuple(px[i:i + 3]) for i in range(0, len(px), 4)])
    data = b"".join(bytes(idx[y * w:(y + 1) * w]) + bytes(512 - w) for y in range(h)) + bytes(512 * (64 - h))
    dest = ROOT / "assets/starters.raw"
    dest.write_bytes(clut(colors) + swizzle(data, 512, 64))
    print(f"  {dest.name}: {len(colors)} colores, {dest.stat().st_size} B")


def build_sprites():
    atlas = draw_cells(WHO, 3)
    colors, idx = cuantizar([p for p in atlas if p], 255)
    it = iter(idx)
    data = bytes(next(it) + 1 if p else 0 for p in atlas)      # índice 0 = transparente
    dest = ROOT / "assets/sprites.raw"
    dest.write_bytes(clut(colors, (0,)) + clut(faded(colors), (0,)) + swizzle(data, ATLAS, ATLAS))
    print(f"  {dest.name}: {len(colors)} colores, {dest.stat().st_size} B")
    return atlas


def cut_background(w, h, px, holes):
    """Máscara de la figura: todo lo claro conectado con el borde (o un hueco) es fondo."""
    light = [min(px[i:i + 3]) > 128 for i in range(0, len(px), 4)]
    mask = bytearray(b"\1" * (w * h))
    border = [x for x in range(w)] + [y * w + c for y in range(h) for c in (0, w - 1)]
    stack = [i for i in border if light[i]]
    for x, y in holes:
        if not light[y * w + x]:
            sys.exit(f"ERROR: el hueco ({x},{y}) del retrato no es fondo")
        stack.append(y * w + x)
    while stack:
        i = stack.pop()
        if not mask[i] or not light[i]:
            continue
        mask[i] = 0
        x = i % w
        if x:
            stack.append(i - 1)
        if x < w - 1:
            stack.append(i + 1)
        if i >= w:
            stack.append(i - w)
        if i < w * (h - 1):
            stack.append(i + w)
    return mask


def faded(colors):
    out = []
    for p in colors:
        lum = 0.3 * p[0] + 0.59 * p[1] + 0.11 * p[2]
        out.append(tuple(int((lum + (v - lum) * 0.35) * 0.85) for v in p))
    return out


def build_portraits():
    sheets, blob = [], b""
    for who in WHO:
        w, h, px = read_png(ROOT / "data/portraits" / f"{who}.png")
        mask = cut_background(w, h, px, PORTRAIT_HOLES[who])
        cols = [x for x in range(w) if any(mask[x::w])]
        left = (cols[0] + cols[-1]) / 2 - PORTRAIT_W * PORTRAIT_SRC / 2     # figura centrada
        tex = [None] * (ATLAS * ATLAS)
        for oy in range(PORTRAIT_H):
            for ox in range(PORTRAIT_W):
                acc, inside, total = [0, 0, 0], 0, 0
                for y in range(int(oy * PORTRAIT_SRC), int((oy + 1) * PORTRAIT_SRC)):
                    for x in range(int(left + ox * PORTRAIT_SRC), int(left + (ox + 1) * PORTRAIT_SRC)):
                        total += 1
                        i = y * w + x
                        if 0 <= x < w and y < h and mask[i]:
                            inside += 1
                            for c in range(3):
                                acc[c] += px[i * 4 + c]
                if inside == total:
                    tex[oy * ATLAS + ox] = tuple(v // total for v in acc)
                elif inside:
                    tex[oy * ATLAS + ox] = max(1, round(inside / total * EDGE_LEVELS))
        colors, idx = cuantizar([p for p in tex if isinstance(p, tuple)], 255 - EDGE_LEVELS)
        it = iter(idx)
        data = bytes(next(it) + 1 + EDGE_LEVELS if isinstance(p, tuple) else p or 0 for p in tex)
        # 0 = transparente; 1..EDGE_LEVELS = contorno negro semitransparente.
        edge = [(k * 255 // EDGE_LEVELS) << 24 for k in range(EDGE_LEVELS + 1)]
        blob += clut(colors, edge) + clut(faded(colors), edge) + swizzle(data, ATLAS, ATLAS)
        bg = (45, 38, 20)
        sheets.append([p if isinstance(p, tuple) else
                       tuple(int(c * (1 - (p or 0) / EDGE_LEVELS)) for c in bg) for p in tex])
    dest = ROOT / "assets/portraits.raw"
    dest.write_bytes(blob)
    print(f"  {dest.name}: {len(blob)} B")
    return sheets


def build_scenery(name):
    """Fondo del combate (ya en <= 256 colores) y su capa delantera, si la tiene."""
    w, h, px = read_png(ROOT / "data/escenarios" / f"{name}.png")
    if (w, h) != (480, SCENERY_H):
        sys.exit(f"ERROR: {name}.png mide {w}x{h}, debe medir 480x{SCENERY_H}")
    colors, idx = cuantizar([tuple(px[i:i + 3]) for i in range(0, len(px), 4)])
    data = b"".join(bytes(idx[y * w:(y + 1) * w]) + bytes(SCENERY_W - w) for y in range(h))
    out = clut(colors) + swizzle(data, SCENERY_W, SCENERY_H)
    front = ROOT / "data/escenarios" / f"{name}_delante.png"
    data, colors = bytes(FRONT_W * FRONT_H), []
    if front.exists():
        w, h, px = read_png(front)
        if (w, h) != (FRONT_W, FRONT_ROWS):
            sys.exit(f"ERROR: {front.name} mide {w}x{h}, debe medir {FRONT_W}x{FRONT_ROWS}")
        solid = [tuple(px[i:i + 3]) for i in range(0, len(px), 4) if px[i + 3] >= 128]
        colors, small = cuantizar(solid, 255)
        it = iter(small)
        idx = [next(it) + 1 if px[i * 4 + 3] >= 128 else 0 for i in range(w * h)]
        data = b"".join(bytes(idx[y * w:(y + 1) * w]) for y in range(h)) + bytes(FRONT_W * (FRONT_H - h))
    out += clut(colors, (0,)) + swizzle(data, FRONT_W, FRONT_H)
    dest = ROOT / "assets/scenery" / f"{name}.raw"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(out)
    print(f"  {dest.name}: {len(out)} B{'' if front.exists() else ' (sin capa delantera)'}")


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
    build_people("npcs.raw", NPC_SPRITES, ATLAS)
    build_people("doctors.raw", DOCTOR_SPRITES, 2 * ATLAS)
    build_starters()
    for name in SCENERIES:
        build_scenery(name)
    sheets = [build_sprites()] + build_portraits()
    if len(sys.argv) > 2 and sys.argv[1] == "--ver":       # <salida>_0.png, _1.png...
        for n, sheet in enumerate(sheets):
            preview(sheet, f"{sys.argv[2]}_{n}.png")
