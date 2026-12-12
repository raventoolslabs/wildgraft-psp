#!/usr/bin/env python3
"""draw_levels.py — Dibuja los mapas de Isla Coral a partir de sus rejillas.

  data/niveles/isla_coral.txt  -> data/niveles/isla_coral.png   (960x544)
  data/niveles/telar_coral.txt -> data/niveles/telar_coral.png  (480x288)
  modelos 1-5                  -> data/sprites/starters.png     (5 cápsulas de 88x52)

Uso: python3 tools/draw_levels.py   (necesita cc y ffmpeg: usa el visor de modelos)
Después, build_level.py convierte los PNG a texturas del GU.
"""
import math
import random
import struct
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEVELS = ROOT / "data/niveles"
S = 32

GRASS = ["#3c6b2c", "#4a8036", "#568f3f", "#64a04a"]
PATH = ["#86704a", "#96804f", "#a68d5c", "#b79f6c"]
SAND = ["#cdb27a", "#d9c08a", "#e4cf9c", "#eedcae"]
SEA = ["#2f6ca6", "#3a7ab4", "#4c90c4", "#6ab0d6"]
LEAF = ["#17402a", "#24603a", "#3a8444", "#56a450", "#7cc65e", "#96d870"]
WOOD = ["#4a2c18", "#6b4426", "#8a6238", "#a87c4a", "#c29a64"]
INK = "#20160f"


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) if isinstance(h, str) else h


def mix(a, b, t):
    a, b = rgb(a), rgb(b)
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


class Canvas:
    def __init__(self, w, h):
        self.w, self.h, self.px = w, h, [(0, 0, 0)] * (w * h)

    def set(self, x, y, c, a=1.0):
        x, y = int(x), int(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            i = y * self.w + x
            self.px[i] = rgb(c) if a >= 1 else mix(self.px[i], c, a)

    def rect(self, x, y, w, h, c, a=1.0):
        for yy in range(int(y), int(y + h)):
            for xx in range(int(x), int(x + w)):
                self.set(xx, yy, c, a)

    def frame(self, x, y, w, h, c):
        self.rect(x, y, w, 1, c); self.rect(x, y + h - 1, w, 1, c)
        self.rect(x, y, 1, h, c); self.rect(x + w - 1, y, 1, h, c)

    def line(self, x0, y0, x1, y1, c, t=1):
        n = int(max(abs(x1 - x0), abs(y1 - y0), 1))
        for i in range(n + 1):
            x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
            self.rect(round(x), round(y), t, t, c)

    def shape(self, x0, y0, x1, y1, inside, shade, ramp, ink=INK):
        """Rellena donde `inside`, con tono `shade` (0..1) tramado, y contorno."""
        hit = {(x, y) for y in range(int(y0), int(y1)) for x in range(int(x0), int(x1)) if inside(x, y)}
        for x, y in hit:
            self.set(x, y, tone(ramp, shade(x, y), x, y))
        if ink:
            for x, y in hit:
                if any((x + i, y + j) not in hit for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    self.set(x, y, ink)

    def save(self, path):
        raw = b"".join(b"\0" + bytes(v for p in self.px[y * self.w:(y + 1) * self.w] for v in p)
                       for y in range(self.h))
        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0))
                         + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
        print(f"  {path.name}: {self.w}x{self.h}")


def tone(ramp, v, x, y):
    """Escalón de la rampa con tramado en damero entre escalones."""
    v = min(max(v, 0), 0.999) * (len(ramp) - 1)
    i = int(v)
    f = v - i
    return ramp[min(i + (f > 0.66 or (f > 0.33 and (x + y) & 1)), len(ramp) - 1)]


_lattice = {}


def noise(x, y, scale, seed=0):
    gx, gy = x / scale, y / scale
    ix, iy = math.floor(gx), math.floor(gy)
    fx, fy = gx - ix, gy - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)

    def at(i, j):
        key = (i, j, seed)
        if key not in _lattice:
            _lattice[key] = random.Random(hash(key)).random()
        return _lattice[key]
    a = at(ix, iy) + (at(ix + 1, iy) - at(ix, iy)) * fx
    b = at(ix, iy + 1) + (at(ix + 1, iy + 1) - at(ix, iy + 1)) * fx
    return a + (b - a) * fy


def read_grid(name):
    rows = [l for l in (LEVELS / f"{name}.txt").read_text(encoding="utf-8").splitlines()
            if l and not l.startswith("#") and " " not in l]
    if len({len(r) for r in rows}) != 1:
        sys.exit(f"ERROR: {name}.txt tiene filas desiguales: {[len(r) for r in rows]}")
    return rows


def blocks(rows, symbol):
    """Rectángulos (x, y, ancho, alto) de casillas contiguas con `symbol` (la puerta cuenta)."""
    seen, out = set(), []
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c != symbol or (x, y) in seen:
                continue
            w = 1
            while x + w < len(row) and row[x + w] == symbol:
                w += 1
            h = 1
            while y + h < len(rows) and all(rows[y + h][x + i] in symbol + "D" for i in range(w)):
                h += 1
            seen |= {(x + i, y + j) for i in range(w) for j in range(h)}
            out.append((x, y, w, h))
    return out


# --------------------------------------------------------------- exterior --

def ground(cv, rows, lanes):
    """Suelo según la rejilla; `lanes` son los tramos de camino (x0, y0, x1, y1) hasta cada puerta."""
    W, H = len(rows[0]), len(rows)
    kind = {"W": "sea", "s": "sand", "P": "sand", "R": "sand", ":": "path", "E": "path", "=": "sea"}

    def tile(x, y):
        if any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in lanes):
            return "path"
        tx, ty = min(max(int(x // S), 0), W - 1), min(max(int(y // S), 0), H - 1)
        c = rows[ty][tx]
        if c == "P" and rows[ty][tx - 1] == ".":
            return "grass"
        if c == "=" and ty == 13:
            return "sand"
        if c in "O" and ty >= 12:
            return "sand"
        return kind.get(c, "grass")

    mat = []
    for y in range(cv.h):
        for x in range(cv.w):
            jx = (noise(x, y, 7, 1) - 0.5) * 11 + (noise(x, y, 23, 2) - 0.5) * 16
            jy = (noise(x, y, 7, 3) - 0.5) * 11 + (noise(x, y, 23, 4) - 0.5) * 16
            mat.append(tile(x + jx, y + jy))

    seen = set()                                            # sin islotes ni charcos sueltos
    for start in range(len(mat)):
        if start in seen: continue
        wet, group, stack = mat[start] == "sea", [], [start]
        seen.add(start)
        while stack:
            i = stack.pop(); group.append(i)
            for j in (i - 1 if i % cv.w else i, i + 1 if (i + 1) % cv.w else i, i - cv.w, i + cv.w):
                if 0 <= j < len(mat) and j not in seen and (mat[j] == "sea") == wet:
                    seen.add(j); stack.append(j)
        if len(group) < 400:
            for i in group: mat[i] = "sand" if wet else "sea"

    INF = 99
    dist = [0 if m != "sea" else INF for m in mat]          # distancia a la orilla, por el agua
    shore = [0 if m == "sea" else INF for m in mat]         # y por la arena
    for d in (dist, shore):
        for y in range(cv.h):
            for x in range(cv.w):
                i = y * cv.w + x
                if x: d[i] = min(d[i], d[i - 1] + 1)
                if y: d[i] = min(d[i], d[i - cv.w] + 1)
        for y in range(cv.h - 1, -1, -1):
            for x in range(cv.w - 1, -1, -1):
                i = y * cv.w + x
                if x < cv.w - 1: d[i] = min(d[i], d[i + 1] + 1)
                if y < cv.h - 1: d[i] = min(d[i], d[i + cv.w] + 1)

    for y in range(cv.h):
        for x in range(cv.w):
            i = y * cv.w + x
            v = noise(x, y, 34, 5) * 0.7 + noise(x, y, 11, 6) * 0.3
            m = mat[i]
            if m == "grass":
                c = tone(GRASS, v, x, y)
            elif m == "path":
                c = tone(PATH, v, x, y)
            elif m == "sand":
                c = tone(SAND, v, x, y)
                if shore[i] <= 5:
                    c = "#b89a66" if shore[i] > 2 or (x + y) & 1 else "#a88a5a"
            else:
                d = dist[i] + (noise(x, y, 9, 7) - 0.5) * 5
                c = "#f2fbfa" if d < 2.5 else "#a8dcea" if d < 6 else tone(SEA, max(0.0, 1 - d / 42) * 0.9 + v * 0.12, x, y)
            cv.set(x, y, c)

    rnd = random.Random(4)
    for _ in range(2600):                                   # detalle del suelo
        x, y = rnd.randrange(cv.w - 4), rnd.randrange(2, cv.h - 2)
        m = mat[y * cv.w + x]
        if m == "grass":
            if rnd.random() < 0.55:
                cv.set(x, y, GRASS[0]); cv.set(x + 1, y - 1, GRASS[3]); cv.set(x + 2, y, GRASS[0])
        elif m == "path" and rnd.random() < 0.3:
            cv.rect(x, y, 2, 1, "#d6c294"); cv.set(x + 1, y + 1, PATH[0])
        elif m == "sand" and rnd.random() < 0.3 and shore[y * cv.w + x] > 7:
            cv.set(x, y, "#b89a66"); cv.set(x + 1, y, "#f8ecc8")
        elif m == "sea" and dist[y * cv.w + x] > 12 and rnd.random() < 0.5:
            n = rnd.randrange(3, 8)
            cv.rect(x, y, n, 1, "#8cc8e2"); cv.rect(x + 1, y + 1, max(1, n - 3), 1, SEA[0])
    for y in range(1, cv.h):                                # flecos de hierba sobre el camino
        for x in range(cv.w):
            if mat[y * cv.w + x] != "grass" and mat[(y - 1) * cv.w + x] == "grass" and mat[y * cv.w + x] != "sea":
                for k in range(rnd.randrange(0, 4)):
                    cv.set(x, y + k, GRASS[1 if k else 2])


def shadow(cv, x, y, w, h):
    for yy in range(int(y), int(y + h)):
        for xx in range(int(x), int(x + w)):
            cv.set(xx, yy, "#1a1420", 0.34)


def tree(cv, tx, ty, rnd):
    cx, by = tx * S + 16 + rnd.randrange(-1, 2), ty * S + 33 + rnd.randrange(-1, 2)
    for x in range(-17, 18):
        for y in range(-3, 6):
            if (x / 17) ** 2 + (y / 5) ** 2 < 1:
                cv.set(cx + x, by + y, "#101c10", 0.35)
    cv.rect(cx - 4, by - 7, 8, 7, WOOD[1]); cv.rect(cx - 4, by - 7, 2, 7, WOOD[0]); cv.rect(cx + 1, by - 6, 2, 5, WOOD[2])
    cv.rect(cx - 6, by - 2, 3, 2, WOOD[0]); cv.rect(cx + 4, by - 2, 3, 2, WOOD[0])
    blobs = ((0, -28, 14, 11), (0, -17, 18, 12))
    seed = rnd.randrange(1000)

    def inside(x, y):
        return any(((x - cx - bx) / rx) ** 2 + ((y - by - yy) / ry) ** 2 < 1 + (noise(x, y, 4, seed) - 0.5) * 0.3
                   for bx, yy, rx, ry in blobs)

    def shade(x, y):
        yy = y - by
        top = -39 if yy < -21 else -25
        v = 1.05 - (yy - top) / 21 * 0.95 - abs(x - cx + 4) / 60
        return v + (noise(x, y, 3, seed + 1) - 0.5) * 0.35
    cv.shape(cx - 22, by - 44, cx + 22, by - 2, inside, shade, LEAF, "#10301e")


def palm(cv, tx, ty):
    cx, by = tx * S + 16, ty * S + 29
    for x in range(-15, 16):
        for y in range(-4, 5):
            if (x / 15) ** 2 + (y / 4) ** 2 < 1:
                cv.set(cx + x, by + y, "#1a1420", 0.3)
    for i in range(34):
        x = cx - 3 + round(math.sin(i / 34 * 1.5) * 6)
        c = WOOD[2] if i % 4 else WOOD[1]
        cv.rect(x, by - i, 6, 1, c); cv.set(x, by - i, INK); cv.set(x + 5, by - i, INK); cv.set(x + 2, by - i, WOOD[3])
    hx, hy = cx + 6, by - 34
    for order, (ang, length) in enumerate(((-0.1, 21), (3.2, 22), (-0.7, 20), (3.85, 21), (0.45, 19), (2.7, 19), (-1.5, 15))):
        dx, dy = math.cos(ang), math.sin(ang)
        prev = None
        for pas in (0, 1):
            for i in range(length):
                t = i / length
                x, y = hx + dx * i, hy + dy * i * 0.8 + t * t * 15
                half = 4 * math.sin(math.pi * min(1, t * 0.85 + 0.15)) + 1
                for k in range(-int(half) - (pas == 0), int(half) + 1 + (pas == 0)):
                    if pas == 0:
                        cv.set(x, y + k, "#10301e")
                    elif not (i % 4 == 3 and k > 0):
                        cv.set(x, y + k, LEAF[4] if k < -1 else LEAF[3] if k < 1 else LEAF[2])
    for ox, oy in ((-3, 2), (2, 3)):
        cv.rect(hx + ox, hy + oy, 4, 4, INK); cv.rect(hx + ox + 1, hy + oy + 1, 2, 2, WOOD[3])


def house_door(tx, tw, variant):
    """Eje de la puerta, en píxeles: no siempre cae en el centro de una casilla."""
    x, w = tx * S + 2, tw * S - 4
    return x + (34, w // 2, w - 34)[variant]


def door_lane(rows, b, variant):
    """Tramo desde la puerta de la casa `b` hasta el primer camino que tiene debajo."""
    cx, y = house_door(b[0], b[2], variant), b[1] + b[3]
    road = next(r for r in range(y, len(rows)) if rows[r][cx // S] == ":")
    return cx - 16, y * S - 8, cx + 16, (road + 1) * S


def house(cv, tx, ty, tw, th, roof, shutter, variant):
    """Casa de pescadores: teja curva, alero con canecillos, porche a dos aguas y zócalo de piedra."""
    x, y, w, h = tx * S + 2, ty * S - 14, tw * S - 4, th * S + 12
    seed = tx * 31 + ty
    rnd = random.Random(seed)
    base, eave = y + h, y + 62
    cx = house_door(tx, tw, variant)                        # eje del porche
    dark = mix(roof, "#2a1420", 0.62)
    ramp = [dark, mix(roof, "#3a1c22", 0.38), mix(roof, "#50281e", 0.14), mix(roof, "#ffe2b0", 0.16), mix(roof, "#fff0d0", 0.42)]
    plaster = ["#9c866c", "#bca688", "#d8c6a4", "#ebdcbe", "#f6ecd6"]
    stone = ["#4e4a48", "#6e6a64", "#8e897f", "#aea899"]
    timber = ["#2e1c12", "#4a2e1c", "#6a4528", "#86603a"]

    for yy in range(base - 4, base + 9):                    # sombra en el suelo
        for xx in range(x + 8, x + w + 9):
            if (xx - x - w / 2 - 4) ** 2 / (w / 2 + 4) ** 2 + (yy - base) ** 2 / 81 < 1.15:
                cv.set(xx, yy, "#141a14", 0.38)

    def wall(x0, x1, y0, y1, light):
        for yy in range(y0, y1):
            for xx in range(x0, x1):
                v = light - (xx - x0) / (x1 - x0) * 0.22 - max(0, yy - y1 + 22) / 70
                v += (noise(xx, yy, 13, seed) - 0.5) * 0.32 + (noise(xx, yy, 3, seed + 1) - 0.5) * 0.12
                if noise(xx * 2.2, yy * 0.35, 8, seed + 2) > 0.72: v -= 0.13        # churretes de lluvia
                cv.set(xx, yy, tone(plaster, v, xx, yy))

    def masonry(x0, x1, y0, y1):
        cv.rect(x0, y0, x1 - x0, y1 - y0, stone[0])
        yy, odd = y0, 0
        while yy < y1:
            xx = x0 - odd * 4
            while xx < x1:
                n = rnd.randrange(6, 11)
                v = rnd.uniform(0.35, 0.9)
                for j in range(min(4, y1 - yy)):
                    for i in range(n - 1):
                        if x0 <= xx + i < x1:
                            cv.set(xx + i, yy + j, tone(stone, v + (0.18 if j == 0 else -0.14 if j == 3 else 0), xx + i, yy + j))
                xx += n
            yy += 5
            odd ^= 1

    def tiles(x0, x1, yy, row, light):
        """Una hilada de teja curva de 7 px de ancho y 6 de alto."""
        for xx in range(int(x0), int(x1)):
            u = (xx - x + (row & 1) * 3) % 7
            t = random.Random((xx - x + (row & 1) * 3) // 7 * 977 + row * 131 + seed).uniform(-0.16, 0.16)
            bump = (0.30, 0.16, 0.06, -0.02, -0.14, -0.3, -0.5)[u]
            for k in range(6):
                v = light + bump + t - (0.0, 0.0, 0.03, 0.06, 0.1, 0.3)[k] - (0.16 if k == 0 else 0)
                c = tone(ramp, v, xx, yy + k)
                if noise(xx, yy + k, 9, seed + 5) > 0.79: c = mix(c, "#5c7a34", 0.45)  # musgo
                cv.set(xx, yy + k, c)
            if 1 <= u <= 4: cv.set(xx, yy + 6, ramp[0])

    wall(x + 6, x + w - 6, eave - 4, base, 0.95)
    masonry(x + 6, x + w - 6, base - 12, base)
    for side, n in ((x + 6, 1), (x + w - 6, -1)):           # sillares de esquina
        for k, yy in enumerate(range(eave + 8, base - 12, 6)):
            ln = 9 if k & 1 else 6
            x0 = side if n > 0 else side - ln
            cv.rect(x0, yy, ln, 5, stone[2 if n < 0 else 3]); cv.rect(x0, yy + 4, ln, 1, stone[1]); cv.rect(x0, yy, ln, 1, "#c4beae" if n > 0 else stone[3])
    cv.rect(x + 5, eave, 1, base - eave, timber[0]); cv.rect(x + w - 6, eave, 1, base - eave, timber[0]); cv.rect(x + 5, base, w - 10, 1, "#241c18")

    ch = x + w - 36 if variant != 2 else x + 24             # chimenea de piedra
    masonry(ch, ch + 14, y - 8, y + 18)
    for yy in range(y - 8, y + 18):
        cv.rect(ch + 10, yy, 4, 1, "#1c1418", 0.3)
    cv.frame(ch - 1, y - 9, 16, 28, timber[0]); cv.rect(ch - 2, y - 11, 18, 4, stone[3]); cv.frame(ch - 3, y - 12, 20, 6, timber[0])
    cv.rect(ch + 3, y - 15, 8, 4, "#a85a3c"); cv.frame(ch + 2, y - 16, 10, 5, timber[0]); cv.rect(ch + 4, y - 15, 6, 1, "#1c1214")

    for row in range(9):                                    # faldón principal
        yy = y + 6 + row * 6
        inset = max(0, 15 - row * 2)
        tiles(x + inset - 1, x + w - inset + 1, yy, row, 0.82 - row * 0.032)
        cv.rect(x + inset - 2, yy, 1, 6, dark); cv.rect(x + w - inset + 1, yy, 1, 6, dark)
        cv.rect(x + w - inset - 5, yy, 6, 6, "#1c1020", 0.18)
    for k in range(x + 13, x + w - 13, 7):                  # cumbrera
        n = min(7, x + w - 13 - k)
        cv.rect(k, y + 1, n, 6, ramp[2]); cv.rect(k, y + 1, n, 2, ramp[4]); cv.rect(k + n - 1, y + 1, 1, 6, ramp[0]); cv.rect(k, y + 6, n, 1, ramp[0])
    cv.rect(x + 12, y, w - 24, 1, dark)
    cv.rect(x - 2, eave - 1, w + 4, 2, timber[2]); cv.rect(x - 2, eave + 1, w + 4, 1, timber[0])
    for k in range(x + 9, x + w - 9, 9):                    # canecillos
        cv.rect(k, eave + 2, 3, 3, timber[1]); cv.set(k, eave + 2, timber[3])
    for k in range(9):                                      # sombra del alero
        cv.rect(x + 6, eave + 2 + k, w - 12, 1, "#2a1a28", 0.5 - k * 0.05)

    def casement(wx, wy):                                   # ventana con hueco, visillo y contraventanas
        cv.rect(wx - 2, wy - 4, 20, 3, timber[2]); cv.rect(wx - 2, wy - 4, 20, 1, timber[3]); cv.rect(wx - 2, wy - 1, 20, 1, timber[0])
        for yy in range(wy, wy + 18):
            for xx in range(wx, wx + 16):
                v = 0.75 - (yy - wy) / 26 - (xx - wx) / 60
                cv.set(xx, yy, tone(["#142430", "#1f3c4c", "#3a6476", "#7fb2bc"], v, xx, yy))
        for k in range(10):                                 # visillos
            cv.rect(wx + 1, wy + 1 + k, max(1, 5 - k // 2), 1, "#e8dcc4"); cv.rect(wx + 15 - max(1, 5 - k // 2), wy + 1 + k, max(1, 5 - k // 2), 1, "#d4c6ac")
        cv.line(wx + 4, wy + 15, wx + 7, wy + 11, "#a8d4d8"); cv.line(wx + 11, wy + 15, wx + 13, wy + 12, "#a8d4d8")
        cv.rect(wx + 7, wy, 2, 18, "#f0e6d0"); cv.rect(wx, wy + 9, 16, 1, "#f0e6d0"); cv.rect(wx + 8, wy, 1, 18, "#b8a88c")
        cv.frame(wx - 1, wy - 1, 18, 20, timber[1]); cv.rect(wx, wy, 16, 2, "#0c1418", 0.5)
        lo, hi = mix(shutter, "#181420", 0.45), mix(shutter, "#fff0d8", 0.25)
        for sx in (wx - 9, wx + 17):
            cv.rect(sx, wy - 1, 8, 20, shutter); cv.frame(sx, wy - 1, 8, 20, lo); cv.rect(sx + 1, wy, 1, 18, hi)
            for k in range(2, 17, 3):
                cv.rect(sx + 2, wy + k, 4, 1, lo); cv.rect(sx + 2, wy + k - 1, 4, 1, hi)
            cv.rect(sx + 1, wy + 19, 8, 1, "#3a2a24", 0.4)
        cv.rect(wx - 2, wy + 19, 20, 5, timber[2]); cv.rect(wx - 2, wy + 19, 20, 1, timber[3]); cv.frame(wx - 3, wy + 19, 22, 6, timber[0])
        for k in range(26):                                 # geranios
            fx, fy = wx - 2 + rnd.randrange(19), wy + 19 - rnd.randrange(5)
            cv.set(fx, fy, rnd.choice((LEAF[1], LEAF[2], LEAF[3])))
        for k in range(8):
            cv.rect(wx - 1 + rnd.randrange(17), wy + 14 + rnd.randrange(4), 2, 1, rnd.choice((("#e8505a", "#f88a8a"), ("#f4c84a", "#fff0a0"), ("#f4f0ea", "#e8a0c0"))[variant]))
        cv.rect(wx - 1, wy + 25, 18, 2, "#3a2a24", 0.35)

    slots = ([x + w - 40], [x + 18, x + w - 34], [x + 24])[variant]
    for wx in slots:
        casement(wx, eave + 15)

    # Porche: tejadillo a dos aguas sobre la puerta
    apex = eave - 20
    door_y = base - 36
    wall(cx - 17, cx + 17, apex + 24, base, 1.0)
    for k in range(6, 25):                                  # hastial, bajo los faldones
        wall(cx - min(k - 5, 17), cx + min(k - 5, 17), apex + k, apex + k + 1, 1.0)
    masonry(cx - 17, cx + 17, base - 8, base)
    cv.rect(cx - 18, apex + 22, 1, base - apex - 22, timber[0]); cv.rect(cx + 17, apex + 22, 1, base - apex - 22, timber[0])
    cv.rect(cx + 18, eave + 2, 5, base - eave - 2, "#2a1a28", 0.3)
    for k in range(25):                                     # faldones del porche, en punta
        yy = apex + k
        for s in (-1, 1):
            for t in range(7):
                xx = cx + s * (k - t) if s > 0 else cx - 1 - (k - t)
                if k - t >= 0:
                    cv.set(xx, yy, tone(ramp, (0.9 if s < 0 else 0.55) - t * 0.05 - (0.3 if k % 5 == 4 else 0), xx, yy))
            cv.set(cx + s * k - (s < 0), yy - 1, dark)
            if k > 6: cv.set(cx + s * (k - 7) - (s < 0), yy, timber[0])
    cv.rect(cx - 25, apex + 25, 8, 2, timber[1]); cv.rect(cx + 17, apex + 25, 8, 2, timber[1])
    cv.shape(cx - 5, apex + 13, cx + 5, apex + 23, lambda a, b: (a - cx + 0.5) ** 2 + (b - apex - 18) ** 2 < 17,
             lambda a, b: 0.9 - (a + b - cx - apex - 12) / 14, ["#142430", "#2c5264", "#7fb2bc"], timber[1])
    cv.rect(cx - 17, apex + 26, 34, 3, timber[2]); cv.rect(cx - 17, apex + 26, 34, 1, timber[3]); cv.rect(cx - 17, apex + 29, 34, 2, "#2a1a28", 0.4)
    door = [mix(shutter, "#140c18", 0.55), mix(shutter, "#1c1420", 0.25), shutter, mix(shutter, "#fff0d8", 0.3)]
    cv.rect(cx - 12, door_y - 3, 24, 37, timber[1]); cv.frame(cx - 13, door_y - 4, 26, 38, timber[0]); cv.rect(cx - 12, door_y - 3, 24, 1, timber[3])
    for yy in range(door_y, base - 2):
        for xx in range(cx - 9, cx + 9):
            plank = (xx - cx + 9) % 6
            v = 0.72 - (yy - door_y) / 80 + (noise(xx * 3, yy * 0.5, 5, seed + 9) - 0.5) * 0.35
            cv.set(xx, yy, door[0] if plank == 5 else tone(door, v + (0.2 if plank == 0 else 0), xx, yy))
    cv.rect(cx - 9, door_y, 18, 3, "#100a10", 0.45)
    for yy in (door_y + 6, base - 10):                      # herrajes
        cv.rect(cx - 9, yy, 11, 2, "#2c2a30"); cv.rect(cx - 9, yy, 11, 1, "#5c5a62")
    cv.rect(cx + 5, door_y + 17, 2, 3, "#f0c84a"); cv.set(cx + 6, door_y + 19, "#8a5a14")
    cv.rect(cx - 15, base - 2, 30, 3, stone[3]); cv.rect(cx - 15, base - 2, 30, 1, "#cec8b8"); cv.rect(cx - 17, base + 1, 34, 3, stone[2]); cv.rect(cx - 17, base + 1, 34, 1, stone[3]); cv.rect(cx - 17, base + 4, 34, 1, stone[0])

    far = x + w - 20 if cx < x + w // 2 else x + 20         # aparejos en el lado libre
    if variant == 0:                                        # red colgada con corchos
        nx, ny = cx + 23, eave + 12
        for j in range(24):
            for i in range(14):
                if (i + j) % 4 == 0 or (i - j) % 4 == 0:
                    if j < 24 - abs(i - 7) // 2: cv.set(nx + i, ny + j, "#4c6a5c")
        for i in range(0, 14, 4): cv.rect(nx + i, ny - 1, 3, 2, "#e8863a")
    elif variant == 2:                                      # remos apoyados
        for k in (0, 6):
            cv.line(cx - 25 - k, base - 2, cx - 21 - k, eave + 14, timber[3], 2); cv.line(cx - 23 - k, base - 2, cx - 19 - k, eave + 14, timber[1])
            cv.rect(cx - 23 - k, eave + 8, 5, 12, "#d8c49a"); cv.frame(cx - 24 - k, eave + 7, 7, 14, timber[0])
    bx = far - (6 if far > x + w // 2 else 7)
    if variant != 1:                                        # barril
        cv.shape(bx, base - 13, bx + 15, base + 5, lambda a, b: abs(a - bx - 7) < 6.5 - abs(b - base + 4) ** 2 / 60,
                 lambda a, b: 0.95 - (a - bx) / 15, timber[1:] + ["#a88050"], timber[0])
        for yy in (base - 10, base): cv.rect(bx + 2, yy, 11, 1, "#5c5a62")
    for k in range(70 if variant == 1 else 34):             # matas al pie de la pared
        gx = x + 4 + rnd.randrange(w - 8)
        if abs(gx - cx) > 19:
            gh = rnd.randrange(2, 7)
            cv.rect(gx, base + 2 - gh, 1, gh, rnd.choice(LEAF[1:4])); cv.set(gx + 1, base + 1 - gh // 2, LEAF[3])


def emblem(cv, cx, base, height):
    """Logo del Telar (logo_telar.png) reducido por áreas, con contorno y halo, apoyado en `base`."""
    path = ROOT / "data/logo_telar.png"
    w, _ = struct.unpack(">II", path.read_bytes()[16:24])
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    lit = lambda x, y: max(raw[(y * w + x) * 3:(y * w + x) * 3 + 3]) > 150
    ys = [y for y in range(len(raw) // 3 // w) if any(lit(x, y) for x in range(0, w, 2))]
    xs = [x for x in range(w) if any(lit(x, y) for y in range(ys[0], ys[-1], 2))]
    k = (ys[-1] - ys[0] + 1) / height
    width = round((xs[-1] - xs[0] + 1) / k)
    x0, y0, dots = cx - width // 2, base - height, {}
    for oy in range(height):
        for ox in range(width):
            area = [(x, y) for y in range(int(ys[0] + oy * k), int(ys[0] + (oy + 1) * k)) for x in range(int(xs[0] + ox * k), int(xs[0] + (ox + 1) * k))]
            on = [raw[(y * w + x) * 3:(y * w + x) * 3 + 3] for x, y in area if lit(x, y)]
            if len(on) > len(area) * 0.42:
                dots[ox, oy] = tuple(sum(p[i] for p in on) // len(on) for i in range(3))
    for oy in range(-9, height + 9):
        for ox in range(-9, width + 9):
            d = min(math.hypot(ox - a, oy - b) for a, b in dots)
            if 0 < d < 8:
                cv.set(x0 + ox, y0 + oy, "#3ab0ff" if ox < width / 2 else "#ff9a30", 0.42 * (1 - d / 8))
    for ox, oy in dots:
        for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (ox + i, oy + j) not in dots: cv.set(x0 + ox + i, y0 + oy + j, "#0c1420")
    for (ox, oy), c in dots.items():
        cv.set(x0 + ox, y0 + oy, c)


def loom(cv, tx, ty, tw, th, door_tx):
    """El edificio del Telar: estación científica con cúpula de vidrio y hebras de Éter."""
    x, y, w, h = tx * S, ty * S, tw * S, th * S
    cx = door_tx * S + 16
    steel = ["#5c7278", "#8ea6aa", "#bccfd0", "#e0ecea", "#f6fbfa"]
    glass = ["#12454e", "#1f6a72", "#3a9c9c", "#5fd4c4", "#b0f2e6"]
    shadow(cv, x + 8, y + h - 2, w - 6, 8)

    def dome(px, py):
        return ((px - cx) / 50) ** 2 + ((py - (y + 44)) / 58) ** 2 < 1 and py < y + 46
    cv.shape(cx - 52, y - 16, cx + 53, y + 48, dome,
             lambda px, py: 0.95 - (px - cx + 40) / 70 - (py - y + 14) / 110, ["#081420", "#0c2430", "#143c48", "#2a7078", "#6fd0c8"], INK)
    for k in (-38, 38):                                     # nervios de la cúpula
        for yy in range(y - 14, y + 46):
            t = 1 - ((yy - (y + 44)) / 58) ** 2
            if t > 0.02:
                cv.rect(cx + k * math.sqrt(t), yy, 2, 1, "#dcecea")
    emblem(cv, cx, y + 40, 42)
    for side in (x + 2, x + w - 74):                        # alas laterales
        cv.rect(side, y + 40, 72, h - 41, steel[2])
        for yy in range(y + 40, y + h - 1):
            for xx in range(side, side + 72):
                cv.set(xx, yy, tone(steel, 0.92 - (yy - y - 40) / 150 + (noise(xx, yy, 10, 12) - 0.5) * 0.12, xx, yy))
        cv.rect(side - 2, y + 34, 76, 9, "#24545c"); cv.rect(side - 2, y + 35, 76, 2, "#3f8c90")
        cv.frame(side - 2, y + 34, 76, 9, INK); cv.frame(side, y + 42, 72, h - 43, INK)
        shadow(cv, side + 1, y + 43, 70, 4)
        for k in range(2):
            wx = side + 9 + k * 30
            cv.rect(wx, y + 56, 24, 32, glass[1]); cv.rect(wx + 1, y + 57, 22, 12, glass[3]); cv.rect(wx + 1, y + 69, 22, 8, glass[2])
            cv.line(wx + 4, y + 84, wx + 15, y + 60, glass[4], 2)
            cv.frame(wx - 1, y + 55, 26, 34, INK); cv.rect(wx - 2, y + 89, 28, 2, steel[4]); cv.rect(wx - 2, y + 91, 28, 1, INK)
        cv.rect(side + 1, y + h - 16, 70, 4, "#c8f03c"); cv.rect(side + 1, y + h - 12, 70, 1, "#7a9a20")
        cv.rect(side + 1, y + h - 8, 70, 7, "#4c6066")
    bx, bw = cx - 40, 80                                    # cuerpo central
    for yy in range(y + 44, y + h):
        for xx in range(bx, bx + bw):
            cv.set(xx, yy, tone(steel, 1 - (yy - y - 44) / 170, xx, yy))
    cv.frame(bx, y + 44, bw, h - 44, INK)
    cv.rect(bx - 4, y + 42, bw + 8, 7, "#c8f03c"); cv.rect(bx - 4, y + 46, bw + 8, 3, "#8eb020"); cv.frame(bx - 4, y + 42, bw + 8, 7, INK)
    cv.rect(cx - 33, y + 54, 66, 15, glass[1]); cv.rect(cx - 33, y + 54, 66, 6, glass[3]); cv.rect(cx - 33, y + 60, 66, 3, glass[2])
    for k in range(-33, 34, 11):                            # montante acristalado sobre la puerta
        cv.rect(cx + k, y + 54, 1, 15, "#24545c")
    cv.frame(cx - 34, y + 53, 68, 17, INK)
    dy = y + h - 46                                         # puerta de vidrio
    cv.rect(cx - 17, dy - 4, 34, 50, "#24545c"); cv.frame(cx - 18, dy - 5, 36, 51, INK)
    cv.rect(cx - 13, dy, 26, 46, glass[1])
    for yy in range(dy, dy + 46):
        for xx in range(cx - 13, cx + 13):
            cv.set(xx, yy, tone(glass, 0.75 - (yy - dy) / 90 - (xx - cx + 13) / 90, xx, yy))
    cv.rect(cx - 1, dy, 2, 46, "#dcecea"); cv.frame(cx - 13, dy, 26, 46, INK)
    cv.rect(cx - 5, dy + 22, 2, 8, "#f4ead2"); cv.rect(cx + 3, dy + 22, 2, 8, "#f4ead2")
    cv.rect(cx - 19, y + h - 3, 38, 4, "#8ea6aa"); cv.rect(cx - 19, y + h, 38, 1, INK)
    for side in (-28, 26):                                  # faroles de Éter
        cv.rect(cx + side - 2, y + 88, 7, 10, "#fff0a0"); cv.rect(cx + side - 1, y + 90, 5, 6, "#f4c84a")
        cv.frame(cx + side - 3, y + 87, 9, 12, INK)
    ax = x + w - 26                                         # antena y tanque
    cv.rect(ax, y - 8, 2, 44, "#4c6066"); cv.line(ax - 8, y + 6, ax + 9, y + 6, "#4c6066"); cv.line(ax - 5, y, ax + 6, y, "#4c6066")
    cv.rect(ax - 1, y - 12, 4, 4, "#ff6a5a"); cv.frame(ax - 2, y - 13, 6, 6, INK)
    cv.shape(x + 12, y + 12, x + 45, y + 36, lambda px, py: abs(px - x - 28) < 15 and py > y + 12 + abs(px - x - 28) ** 2 / 45,
             lambda px, py: 0.95 - (px - x - 14) / 34, ["#8a5a14", "#c08a24", "#f0c04a", "#fff0a0"], INK)


def dock(cv, rows):
    for ty, row in enumerate(rows):
        for tx, c in enumerate(row):
            if c != "=":
                continue
            x, y = tx * S, ty * S
            left, right = row[tx - 1] != "=", row[tx + 1] != "="
            for k in range(0, S, 8):
                for yy in range(8):
                    for xx in range(S):
                        v = 0.75 + (noise(x + xx, (y + k) * 3, 9, 20) - 0.5) * 0.7 - (0.2 if yy > 5 else 0)
                        cv.set(x + xx, y + k + yy, tone(WOOD[1:], v, x + xx, y + yy))
                cv.rect(x, y + k + 7, S, 1, WOOD[0])
                cv.set(x + (4 if left else 27), y + k + 3, INK)
            if left: cv.rect(x, y, 3, S, WOOD[1]); cv.rect(x, y, 1, S, INK)
            if right: cv.rect(x + S - 3, y, 3, S, WOOD[1]); cv.rect(x + S - 1, y, 1, S, INK)
    for ty in (14, 16):
        for x in (14 * S - 4, 16 * S - 4):
            cv.rect(x, ty * S - 6, 8, 20, WOOD[2]); cv.rect(x + 1, ty * S - 6, 2, 20, WOOD[3])
            cv.rect(x, ty * S - 7, 8, 3, WOOD[4]); cv.frame(x - 1, ty * S - 8, 10, 22, INK)
            cv.rect(x, ty * S + 2, 8, 3, "#e8dcc0")


def boat(cv, x, y, color, flip=False):
    """Barca de bajura: casco de tracas con arrufo, cubierta a la vista, caseta y aparejo. 116 px de eslora."""
    L = 116
    X = lambda px: x + (L - 1 - px if flip else px)
    P = lambda px, py, c, a=1.0: cv.set(X(int(round(px))), y + int(round(py)), c, a)

    def R(px, py, w, h, c, a=1.0):
        for j in range(int(h)):
            for i in range(int(w)):
                P(px + i, py + j, c, a)

    def LN(x0, y0, x1, y1, c, t=1):
        n = int(max(abs(x1 - x0), abs(y1 - y0), 1))
        for i in range(n + 1):
            for k in range(t):
                P(x0 + (x1 - x0) * i / n + (k if abs(y1 - y0) > abs(x1 - x0) else 0), y0 + (y1 - y0) * i / n + (0 if abs(y1 - y0) > abs(x1 - x0) else k), c)

    ink = "#1c1620"
    hull = [mix(color, "#140e20", 0.68), mix(color, "#1a1226", 0.42), mix(color, "#20142a", 0.15), color, mix(color, "#fff4dc", 0.35)]
    white = ["#8c98a0", "#b8c2c4", "#dce2de", "#f4f4ea"]
    deck = ["#5c3e26", "#7c5838", "#9c764c", "#b89468", "#d0b088"]
    # Proa a la derecha. Regala cercana, regala lejana y línea de flotación por columna.
    sheer = lambda t: 36 - 5 * max(0, 0.35 - t) / 0.35 - 20 * max(0, (t - 0.42) / 0.58) ** 1.9
    beam = lambda t: 13 * max(0, 1 - max(0, (t - 0.5) / 0.48) ** 2.2) ** 0.6 * (0.86 + 0.14 * min(1, t * 6))
    water = lambda t: 58 - 4 * max(0, (t - 0.6) / 0.4) ** 2 - 2 * max(0, 0.1 - t) / 0.1
    last = lambda py: L - 1 - max(0, py - 16) * 0.36       # roda lanzada
    first = lambda py: 2 + max(0, py - 32) * 0.16          # espejo de popa

    for px in range(-4, L + 4):                             # reflejo y sombra en el agua
        t = min(max(px / L, 0), 1)
        for k in range(20):
            wob = math.sin((px + k * 5) / 6) * 1.8 + math.sin(k * 1.7) * 3
            if 5 + k * 0.7 < px + wob < L - 14 - k * 0.8 and (k < 5 or (k + px // 9) % 4):
                P(px, water(t) + k, mix(hull[1], "#1c4a7c", 0.45 + k / 50), 0.72 - k * 0.028)

    for px in range(L):
        t = px / (L - 1)
        near, wl = sheer(t), water(t)
        far = near - beam(t)
        for py in range(int(far), int(near) + 1):           # cubierta
            if first(py) <= px <= last(py):
                v = 0.72 - t * 0.12 + (noise(px * 0.5, py * 4, 6, 21) - 0.5) * 0.3 - (0.28 if int(near - py) % 3 == 2 else 0)
                P(px, py, tone(deck, v, px, py))
        for py in range(int(near), int(wl) + 1):            # casco
            if first(py) <= px <= last(py):
                d = (py - near) / max(1, wl - near)
                light = 0.86 - d * 0.55 - 0.30 * max(0, (t - 0.7) / 0.3) ** 1.4 - (0.22 if t < 0.05 else 0)
                light += (noise(px, py * 2, 10, 22) - 0.5) * 0.16
                if d < 0.17: c = tone(white, light + 0.12, px, py)
                elif d > 0.84: c = tone(["#3c1418", "#6a2420", "#943428"], light + 0.35, px, py)
                elif d > 0.79: c = tone(white, light + 0.1, px, py)
                else:
                    strake = ((d - 0.17) / 0.62 * 4) % 1
                    c = tone(hull, light - (0.3 if strake > 0.78 else -0.12 if strake < 0.22 else 0), px, py)
                    if noise(px * 1.6, py * 0.5, 7, 23) > 0.8 and d > 0.45: c = mix(c, "#7a4a2c", 0.35)   # óxido
                P(px, py, c)
        if first(near) <= px <= last(near):                 # regala
            P(px, near - 1, "#d8b484"); P(px, near, "#a87c4c"); P(px, near + 1, ink, 0.6)
        if first(far) <= px <= last(far):
            P(px, far - 1, ink); P(px, far, "#c8a070"); P(px, far + 1, "#4a3020", 0.7)
    for py in range(14, 58):                                # cantos de proa y popa
        t = last(py) / (L - 1)
        if sheer(t) - 1 <= py <= water(t): P(last(py) + 1, py, ink); P(last(py), py, mix(hull[0], "#d8b484", 0.35))
        if sheer(0) - beam(0) <= py <= water(0): P(first(py) - 1, py, ink)

    # Tambor de red y cajas en popa
    R(9, 20, 15, 9, "#33584e"); R(9, 20, 15, 2, "#5c8c7a"); R(8, 19, 2, 12, "#5c6a70"); R(24, 19, 2, 12, "#5c6a70")
    for i in range(0, 15, 3): LN(9 + i, 21, 11 + i, 28, "#1e3a34")
    for i in (0, 6, 11): R(10 + i, 18, 3, 3, "#f08a3a"); P(10 + i, 18, "#ffc890")
    for k, c in ((0, "#4a86b4"), (1, "#4a86b4")):
        R(29, 25 - k * 5, 12, 5, c); R(29, 25 - k * 5, 12, 1, "#8cc0de"); R(29, 29 - k * 5, 12, 1, ink); R(28, 25 - k * 5, 1, 5, ink); R(41, 25 - k * 5, 1, 5, ink)
    for i in range(5): R(30 + i * 2, 19, 2, 2, ("#c8d8dc", "#9cb4bc")[i & 1])

    # Caseta: cara lateral con ventanas, cara de proa en sombra y techo visible
    R(47, 4, 25, 28, white[2]); R(72, 5, 6, 25, white[0])
    for py in range(4, 32):
        for px in range(47, 72): P(px, py, tone(white, 0.95 - (py - 4) / 50 - (px - 47) / 90 + (noise(px, py, 6, 24) - 0.5) * 0.15, px, py))
    for px in range(47, 72, 5): R(px, 18, 1, 13, "#a4aeb0", 0.6)
    R(47, 27, 31, 3, color); R(47, 29, 31, 1, hull[1])
    for px in (50, 60):
        R(px, 7, 8, 9, "#16303c"); R(px, 7, 8, 3, "#5c98a8"); LN(px + 2, 14, px + 5, 9, "#b0dce0"); 
        for a, b, c, d in ((px - 1, 6, 10, 1), (px - 1, 16, 10, 1), (px - 1, 6, 1, 11), (px + 8, 6, 1, 11)): R(a, b, c, d, "#3c3a40")
    R(73, 8, 4, 8, "#12262e"); P(74, 9, "#5c98a8"); P(74, 10, "#5c98a8")
    for a, b, c, d in ((46, 4, 1, 28), (78, 4, 1, 27), (72, 4, 1, 27), (47, 31, 31, 1)): R(a, b, c, d, ink if a != 72 else "#7c888c")
    R(44, -2, 37, 6, color); R(45, -2, 35, 2, hull[4]); R(44, 2, 37, 2, hull[1]); R(43, -2, 1, 6, ink); R(81, -2, 1, 6, ink); R(44, -3, 37, 1, ink); R(44, 4, 37, 1, ink)
    R(47, 5, 31, 2, "#1c1620", 0.35)
    R(64, -8, 8, 5, "#e8e4d8"); R(64, -8, 8, 1, "#ffffff"); R(63, -8, 1, 5, ink); R(72, -8, 1, 5, ink); R(64, -9, 8, 1, ink)
    cvx = 40                                                # salvavidas en el costado
    for a in range(60):
        an = a / 60 * 2 * math.pi
        for r in (3, 4): P(52 + math.cos(an) * r + 2, 22 + math.sin(an) * r, "#f4f0ea" if int(a / 7.5) & 1 else "#e8583c")

    # Palo, pluma y jarcia
    for py in range(-26, 27): R(43, py, 3, 1, "#8a6238"); P(43, py, "#c29a64"); P(46, py, ink); P(42, py, ink)
    R(42, -27, 5, 1, ink); R(43, -30, 3, 3, "#f4d86a"); R(38, -19, 13, 1, "#4a2c18")
    LN(43, 2, 13, -14, "#8a6238", 2); LN(43, 4, 13, -12, ink)
    LN(43, -25, 14, -15, "#cfc4aa"); LN(45, -25, 110, 13, "#cfc4aa"); LN(43, -25, 4, 27, "#8c8474"); LN(13, -13, 15, 19, "#8c8474")
    for i, c in enumerate(("#e8583c", "#f4c84a", "#5fd4c4", "#f4f0ea", "#e8583c", "#f4c84a")):
        px = 53 + i * 9; py = -25 + (px - 45) * 38 / 65
        R(px, py + 1, 4, 2, c); R(px + 1, py + 3, 2, 2, c)
    LN(84, 17, 106, 8, "#b8c2c4")                           # barandilla de proa
    for px in (86, 95, 104): LN(px, 17 - (px - 84) * 9 / 22, px, sheer(px / 115), "#b8c2c4")
    for px in (20, 42, 66):                                 # defensas
        LN(px + 2, sheer(px / 115), px + 2, 41, "#e8dcc0")
        R(px, 41, 5, 8, "#e8863a"); R(px, 41, 2, 7, "#ffb868"); R(px - 1, 41, 1, 8, ink); R(px + 5, 41, 1, 8, ink); R(px, 49, 5, 1, ink); R(px, 40, 5, 1, ink)
    R(98, 24, 3, 4, ink); P(99, 28, "#5c5a62"); LN(99, 28, 97, 33, "#5c5a62")       # ancla
    LN(95, 32, 100, 34, "#3c3a40", 2)
    for px in range(2, L - 10):                             # espuma
        t = px / (L - 1)
        n = noise(px, 3, 5, 26)
        P(px, water(t) + 1, "#f2fbfa" if n > 0.4 else "#a8dcea"); P(px, water(t) + 2, "#a8dcea", 0.9 if n > 0.3 else 0.3)
        if n > 0.62: P(px, water(t), "#f2fbfa"); P(px, water(t) + 3, "#a8dcea", 0.6)


def mooring(cv, x0, y0, x1, y1):
    """Cabo que cuelga entre la barca y el muelle."""
    for i in range(101):
        t = i / 100
        x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t + 9 * math.sin(math.pi * t)
        cv.set(x, y, "#e8dcc0"); cv.set(x, y + 1, "#6b5a40")


def fountain(cv, tx, ty):
    """Plaza: estanque con la estatua de la Bestia de Sutura, 2x2 casillas."""
    cx, cy = tx * S + 32, ty * S + 40
    stone = ["#5e6468", "#868c8c", "#acb0aa", "#ced0c6"]
    cv.shape(cx - 31, cy - 18, cx + 32, cy + 24, lambda x, y: ((x - cx) / 30) ** 2 + ((y - cy) / 20) ** 2 < 1,
             lambda x, y: 0.9 - (y - cy + 18) / 50, stone)
    cv.shape(cx - 26, cy - 15, cx + 27, cy + 15, lambda x, y: ((x - cx) / 24) ** 2 + ((y - cy + 2) / 13) ** 2 < 1,
             lambda x, y: 0.4 + noise(x, y, 5, 30) * 0.6, SEA)
    cv.rect(cx - 7, cy - 14, 14, 14, stone[2]); cv.rect(cx - 7, cy - 14, 4, 14, stone[3]); cv.frame(cx - 8, cy - 15, 16, 16, INK)
    cv.shape(cx - 14, cy - 42, cx + 15, cy - 12,
             lambda x, y: ((x - cx) / 8) ** 2 + ((y - cy + 22) / 9) ** 2 < 1 or ((x - cx + 4) / 6) ** 2 + ((y - cy + 34) / 6) ** 2 < 1
             or (2 < x - cx < 13 and abs(y - cy + 28 + (x - cx) * 0.9) < 4),
             lambda x, y: 0.95 - (x - cx + 10) / 34, ["#3e5a56", "#5c807a", "#84a89c", "#b4d0c0"])
    for s in (-1, 1):
        for k in range(8):
            cv.rect(cx + s * (8 + k), cy - 10 + k * k // 6, 2, 2, "#d4f2f6")


def crates(cv, tx, ty):
    x, y = tx * S + 3, ty * S + 6
    shadow(cv, x + 3, y + 22, 27, 4)
    cv.rect(x, y, 24, 23, WOOD[3]); cv.frame(x, y, 24, 23, INK)
    for k in (6, 12, 18):
        cv.rect(x + 1, y + k, 22, 1, WOOD[1])
    cv.frame(x + 1, y + 1, 22, 21, WOOD[4]); cv.line(x + 3, y + 3, x + 19, y + 18, WOOD[1], 2)
    for k, c in enumerate(("#7ab0c8", "#b8d8e0", "#7ab0c8")):
        cv.rect(x + 3 + k * 7, y - 4, 6, 5, c); cv.frame(x + 2 + k * 7, y - 5, 8, 6, INK)


def sign(cv, tx, ty):
    x, y = tx * S + 2, ty * S + 2
    shadow(cv, x + 6, y + 26, 20, 4)
    cv.rect(x + 12, y + 12, 4, 17, WOOD[1]); cv.frame(x + 11, y + 12, 6, 18, INK)
    cv.rect(x, y, 28, 15, WOOD[3]); cv.frame(x, y, 28, 15, INK); cv.rect(x + 1, y + 1, 26, 1, WOOD[4])
    cv.rect(x + 12, y + 3, 3, 9, "#f4ead2"); cv.line(x + 9, y + 6, x + 13, y + 2, "#f4ead2", 1); cv.line(x + 17, y + 6, x + 13, y + 2, "#f4ead2", 1)


def rocks(cv, tx, ty):
    for ox, oy, r in ((11, 19, 10), (22, 22, 8)):
        cx, cy = tx * S + ox, ty * S + oy
        cv.shape(cx - 12, cy - 11, cx + 13, cy + 9, lambda x, y: ((x - cx) / r) ** 2 + ((y - cy) / (r * .75)) ** 2 < 1 + (noise(x, y, 4, 40) - .5) * .4,
                 lambda x, y: 0.95 - (y - cy + 7) / 18, ["#56585c", "#7c7e80", "#a4a6a4", "#cacac4"])


def flowers(cv, tx, ty, rnd):
    for _ in range(9):
        x, y = tx * S + rnd.randrange(3, 28), ty * S + rnd.randrange(4, 28)
        c = rnd.choice(("#f4f0ea", "#f8d04a", "#f08a9a", "#b8a0ee"))
        cv.rect(x - 1, y, 3, 1, c); cv.rect(x, y - 1, 1, 3, c); cv.set(x, y, "#e89a2a"); cv.set(x, y + 2, GRASS[0])


def draw_town():
    rows = read_grid("isla_coral")
    cv = Canvas(len(rows[0]) * S, len(rows) * S)
    rnd = random.Random(7)
    houses = [b for b in blocks(rows, "B") if b[2] == 4]
    ground(cv, rows, [door_lane(rows, b, n % 3) for n, b in enumerate(houses)])
    dock(cv, rows)
    boat(cv, 17 * S + 14, 14 * S + 16, "#c8503a", flip=True)
    boat(cv, 8 * S + 22, 14 * S + 24, "#3a76a8")
    mooring(cv, 17 * S + 18, 14 * S + 32, 16 * S + 3, 14 * S + 4)
    mooring(cv, 12 * S + 6, 14 * S + 39, 14 * S - 3, 14 * S + 4)
    roofs = [("#d8664a", "#3a8a8c"), ("#4a86b4", "#c8783a"), None, ("#e0a83c", "#4a7aa8"), ("#5a9c74", "#b4523e")]
    top = {}
    for ty, row in enumerate(rows):
        for tx, c in enumerate(row):
            if c == "f":
                flowers(cv, tx, ty, rnd)
    colors = [r for r in roofs if r]
    for n, b in enumerate(houses):
        top.setdefault(b[1], []).append(lambda b=b, n=n: house(cv, *b, *colors[n], n % 3))
    for b in blocks(rows, "B"):
        if b[2] == 7:
            top.setdefault(b[1], []).append(lambda b=b: loom(cv, *b, next(r.index("D") for r in rows if "D" in r)))
    for ty, row in enumerate(rows):
        for tx, c in enumerate(row):
            if c == "T": tree(cv, tx, ty, rnd)
            if c == "P": palm(cv, tx, ty)
            if c == "R": rocks(cv, tx, ty)
            if c == "O" and ty == 2: sign(cv, tx, ty)
            if c == "O" and ty in (11, 12) and rows[ty - 1][tx] != "O": crates(cv, tx, ty)
        for draw in top.get(ty, []):
            draw()
    for b in blocks(rows, "O"):
        if b[2] == 2:
            fountain(cv, b[0], b[1])
    cv.save(LEVELS / "isla_coral.png")


# --------------------------------------------------------------- interior --

def animals():
    """Render de los 5 iniciales con el visor, recortado y reducido para su cápsula."""
    out = ROOT / "build" / "capsulas.png"
    n, cell = 5, 300
    subprocess.run([str(ROOT / "tools/visor.sh"), "-o", str(out), "-g", str(cell), "-c", str(n)]
                   + [f"{i}@-0.9" for i in range(1, 6)], check=True, stdout=subprocess.DEVNULL)
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    w = n * cell
    h = len(raw) // 3 // w
    get = lambda x, y: raw[(y * w + x) * 3:(y * w + x) * 3 + 3]
    bg = get(1, 1)
    figures = []
    for k in range(n):
        solid = [(x, y) for y in range(h) for x in range(k * cell, (k + 1) * cell)
                 if max(abs(a - b) for a, b in zip(get(x, y), bg)) > 10]
        x0, x1 = min(p[0] for p in solid), max(p[0] for p in solid) + 1
        y0, y1 = min(p[1] for p in solid), max(p[1] for p in solid) + 1
        scale = max((x1 - x0) / 24, (y1 - y0) / 26)
        fig, mask = {}, set(solid)
        for oy in range(int((y1 - y0) / scale)):
            for ox in range(int((x1 - x0) / scale)):
                acc = [get(x, y) for y in range(int(y0 + oy * scale), int(y0 + (oy + 1) * scale))
                       for x in range(int(x0 + ox * scale), int(x0 + (ox + 1) * scale)) if (x, y) in mask]
                if len(acc) > scale * scale * 0.4:
                    fig[ox, oy] = tuple(min(255, int(sum(p[i] for p in acc) / len(acc) * 1.35 + 14)) for i in range(3))
        figures.append((int((x1 - x0) / scale), int((y1 - y0) / scale), fig))
    return figures


def capsule(cv, tx, ty, figure, color):
    cx, by = tx * S + 16, ty * S + 28
    shadow(cv, cx - 13, by - 1, 30, 5)
    def glass(x, y):
        return abs(x - cx) < 15 and by - 48 + max(0, (abs(x - cx) - 4)) ** 2 / 14 < y < by - 6
    cv.shape(cx - 16, by - 52, cx + 17, by - 5, glass,
             lambda x, y: 0.28 + (y - by + 50) / 90 + (0.22 if x - cx < -9 else 0), ["#0c2c34", "#154a52", "#22707a", "#3f9c9c", "#7fd8cc"])
    w, h, px = figure
    for (x, y), c in px.items():
        cv.set(cx - w // 2 + x, by - 10 - h + y, c)
    cv.rect(cx - 11, by - 38, 2, 26, "#b0f2e6", 0.6); cv.rect(cx - 8, by - 42, 1, 10, "#b0f2e6", 0.5)
    for ox, oy in ((8, -18), (9, -27), (6, -35)):
        cv.set(cx + ox, by + oy, "#d8fff6")
    for yy, hh in ((by - 53, 7), (by - 8, 9)):
        cv.rect(cx - 15, yy, 31, hh, "#8ea6aa"); cv.rect(cx - 15, yy, 31, 2, "#e0ecea"); cv.frame(cx - 16, yy - 1, 33, hh + 1, INK)
    cv.rect(cx - 6, by - 5, 13, 3, color)


def machine(cv, tx, ty):
    """El Telar: bastidor en arco con hebras de Éter sobre una plataforma, 3x2 casillas."""
    x, y, w, h = tx * S, ty * S, 3 * S, 2 * S
    cx = x + w // 2
    steel = ["#34464c", "#5c7278", "#8ea6aa", "#bccfd0", "#eef6f4"]
    shadow(cv, x + 2, y + h - 3, w + 2, 7)
    cv.shape(x, y + 36, x + w, y + h, lambda px, py: ((px - cx) / 47) ** 2 + ((py - y - 50) / 13) ** 2 < 1 or (abs(px - cx) < 47 and y + 50 < py < y + 57 and True),
             lambda px, py: 0.85 - (py - y - 36) / 40, steel)
    cv.shape(x, y + 34, x + w, y + h, lambda px, py: ((px - cx) / 36) ** 2 + ((py - y - 47) / 8) ** 2 < 1,
             lambda px, py: 0.5 + noise(px, py, 5, 50) * 0.5, ["#0c2c34", "#154a52", "#22707a"])
    for i in range(150):
        a = i / 150 * math.pi * 2
        cv.set(cx + math.cos(a) * 32, y + 47 + math.sin(a) * 6, "#f4c84a")

    def arch(px, py):
        r = ((px - cx) / 44) ** 2 + ((py - y - 20) / 44) ** 2
        r2 = ((px - cx) / 33) ** 2 + ((py - y - 20) / 33) ** 2
        return (r < 1 and r2 > 1 and py <= y + 20) or (33 <= abs(px - cx) < 44 and y + 20 < py < y + 50)
    cv.shape(x, y - 28, x + w, y + 52, arch, lambda px, py: 0.95 - (px - cx + 44) / 130 - (py - y + 24) / 260, steel)
    for k in range(-30, 31, 5):                             # hebras verticales
        top = y + 20 - math.sqrt(max(0, 1 - (k / 33) ** 2)) * 33
        for yy in range(int(top) + 1, y + 46):
            v = math.sin(yy / 5 + k) * 0.5 + 0.5
            cv.set(cx + k, yy, mix("#a87818", "#fff0a0", v), 0.9)
    for i in range(260):                                    # doble hélice que se teje
        t = i / 260
        for s in (0, math.pi):
            px, py = cx + math.sin(t * 9 + s) * 14, y - 6 + t * 50
            cv.rect(px, py, 3, 2, "#4fd8e8" if s == 0 else "#ff9e45")
        if i % 22 == 11:
            a, b = cx + math.sin(t * 9) * 14, cx - math.sin(t * 9) * 14
            cv.line(min(a, b), y - 6 + t * 50, max(a, b), y - 6 + t * 50, "#fff4dc")
    for s in (-1, 1):
        cv.rect(cx + s * 39 - 4, y + 6, 8, 12, "#c8f03c"); cv.frame(cx + s * 39 - 5, y + 5, 10, 14, INK)
    cv.rect(cx - 8, y - 29, 16, 9, "#c8f03c"); cv.frame(cx - 9, y - 30, 18, 11, INK)
    cv.rect(cx - 13, y + 54, 26, 9, "#071012"); cv.frame(cx - 14, y + 53, 28, 11, INK)
    for k in range(5):
        cv.rect(cx - 10 + k * 5, y + 57, 2, 3, "#c8f03c" if k < 3 else "#5fd4c4")


def desk(cv, x, y, w, h):
    shadow(cv, x + 3, y + h - 1, w, 4)
    cv.rect(x, y + 6, w, h - 6, WOOD[2]); cv.rect(x, y + 6, w, h // 2 - 4, WOOD[4]); cv.frame(x, y + 6, w, h - 6, INK)
    cv.rect(x, y + 4 + h // 2, w, 1, INK)


def healer(cv, tx, ty):
    """Cápsula de curación tumbada, 2x2 casillas, sin salirse de ellas."""
    x, y = tx * S, ty * S
    steel = ["#34464c", "#5c7278", "#8ea6aa", "#bccfd0", "#eef6f4"]
    shadow(cv, x - 2, y + 55, 64, 7)
    cv.shape(x - 6, y + 28, x + 60, y + 60, lambda a, b: True, lambda a, b: 0.95 - (b - y - 28) / 44, steel)
    def glass(a, b):
        return ((a - x - 27) / 30) ** 2 + ((b - y - 28) / 23) ** 2 < 1 and b < y + 36
    cv.shape(x - 6, y + 2, x + 60, y + 37, glass, lambda a, b: 0.2 + (y + 36 - b) / 60 + (0.2 if a < x + 12 else 0),
             ["#0f3a30", "#17624a", "#2a8c62", "#5cc08a", "#b6f2c8"])
    for k in range(5):                                      # burbujas
        a, b = x + 14 + k * 7, y + 28 - (k * 7) % 16
        cv.rect(a, b, 2, 2, "#d8fff0")
    cv.rect(x + 10, y + 12, 3, 12, "#e8fff4", 0.7)
    cv.rect(x + 21, y + 13, 12, 4, "#ffffff"); cv.rect(x + 25, y + 9, 4, 12, "#ffffff")     # cruz
    cv.rect(x - 5, y + 36, 64, 2, "#c8f03c")
    cv.rect(x + 1, y + 42, 26, 12, "#071012"); cv.frame(x, y + 41, 28, 14, INK)
    pulse = (0, 0, 0, -3, 4, -1, 0, 0, 0, 0, -3, 4, -1, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    for k, v in enumerate(pulse):
        cv.rect(x + 3 + k, y + 48 + v, 1, 2, "#5ad6a0")
    for k, c in enumerate(("#c8f03c", "#5fd4c4", "#ff9e45")):
        cv.rect(x + 34 + k * 8, y + 45, 5, 5, c); cv.frame(x + 33 + k * 8, y + 44, 7, 7, INK)


def draw_lab():
    rows = read_grid("telar_coral")
    cv = Canvas(len(rows[0]) * S, len(rows) * S)
    for y in range(cv.h):                                   # suelo de losetas
        for x in range(cv.w):
            ix, iy = x % S, y % S
            v = 0.55 + (noise(x, y, 20, 60) - 0.5) * 0.5 + (0.12 if (x // S + y // S) & 1 else 0)
            c = tone(["#5c7a7c", "#6e8e8e", "#82a2a0", "#96b4b0"], v, x, y)
            if ix == 0 or iy == 0: c = "#4c686c"
            elif ix == 1 or iy == 1: c = "#a2bebA"
            cv.set(x, y, c)
    for y in range(2 * S):                                  # pared del fondo
        for x in range(cv.w):
            c = tone(["#b8cac8", "#d0dedb", "#e4eeea"], 0.9 - y / 90, x, y)
            cv.set(x, y, c)
    cv.rect(0, 0, cv.w, 10, "#24545c"); cv.rect(0, 10, cv.w, 1, INK)
    cv.rect(0, 49, cv.w, 3, "#c8f03c"); cv.rect(0, 52, cv.w, 12, "#5c7278"); cv.rect(0, 63, cv.w, 1, INK); cv.rect(0, 52, cv.w, 1, "#34464c")
    for x in range(0, cv.w, 48):
        cv.rect(x, 11, 1, 38, "#a0b4b2")
    shadow(cv, 0, 64, cv.w, 6)
    for x in (34, 402):                                     # ventanas al mar
        cv.rect(x, 16, 44, 28, SEA[1]); cv.rect(x, 16, 44, 14, "#a8dcea"); cv.rect(x + 6, 21, 14, 3, "#f2fbfa"); cv.rect(x + 24, 25, 12, 2, "#f2fbfa")
        cv.rect(x, 30, 44, 1, "#d4f2f6"); cv.rect(x + 21, 16, 2, 28, "#f4ead2"); cv.frame(x - 1, 15, 46, 30, INK); cv.frame(x - 3, 13, 50, 34, "#f4ead2"); cv.frame(x - 4, 12, 52, 36, INK)
    for y in range(2 * S, cv.h):                            # paredes laterales
        for x in list(range(0, 20)) + list(range(cv.w - 20, cv.w)):
            cv.set(x, y, "#24545c")
        cv.set(19, y, INK); cv.set(cv.w - 20, y, INK); cv.rect(17, y, 2, 1, "#3f8c90"); cv.rect(cv.w - 19, y, 2, 1, "#3f8c90")
    cv.rect(0, 8 * S, cv.w, S, "#24545c"); cv.rect(0, 8 * S, cv.w, 1, INK); cv.rect(0, 8 * S + 1, cv.w, 2, "#3f8c90")
    dx = rows[8].index("D") * S                             # salida con felpudo
    cv.rect(dx - 2, 8 * S, 36, S, "#b0f2e6"); cv.rect(dx, 8 * S, 32, S, "#f4f8e8"); cv.frame(dx - 3, 8 * S, 38, S, INK)
    cv.rect(dx + 2, 7 * S + 12, 28, 18, "#a04a3a"); cv.frame(dx + 2, 7 * S + 12, 28, 18, INK); cv.frame(dx + 4, 7 * S + 14, 24, 14, "#e0a070")
    caps = [x for x, c in enumerate(rows[2]) if c == "M"]
    for x in caps:
        sx = x * S + 16
        cv.line(sx, 3 * S - 2, sx, 3 * S + 12, "#2c4448", 3)
    cv.rect(caps[0] * S + 16, 3 * S + 11, (caps[-1] - caps[0]) * S + 3, 3, "#2c4448"); cv.rect(caps[0] * S + 16, 3 * S + 11, (caps[-1] - caps[0]) * S, 1, "#f4c84a")
    for tx, fig, color in zip(caps, animals(), ("#e0a83c", "#9fd8ee", "#7cc65e", "#4a90e0", "#b08a5a")):
        capsule(cv, tx, 2, fig, color)
    machine(cv, rows[4].index("MMM"), 4)
    desk(cv, 22, 4 * S, 72, 30)                             # mesa de trabajo
    cv.rect(30, 4 * S - 10, 28, 20, "#34464c"); cv.rect(32, 4 * S - 8, 24, 15, "#0c2c34"); cv.frame(29, 4 * S - 11, 30, 22, INK)
    for k in range(5):
        cv.rect(34, 4 * S - 6 + k * 3, (16, 9, 19, 12, 6)[k], 1, ("#c8f03c", "#5fd4c4")[k & 1])
    cv.rect(66, 4 * S + 4, 10, 8, "#f4ead2"); cv.frame(65, 4 * S + 3, 12, 10, INK); cv.rect(80, 4 * S - 1, 5, 11, "#5fd4c4"); cv.frame(79, 4 * S - 2, 7, 13, INK)
    desk(cv, 22, 5 * S, 34, 30)
    for k, c in enumerate(("#d8664a", "#4a86b4", "#e0a83c", "#5a9c74")):
        cv.rect(27 + k * 6, 5 * S - 4, 5, 14, c); cv.frame(26 + k * 6, 5 * S - 5, 7, 16, INK)
    x, y = 12 * S + 2, 4 * S - 34                           # estantería de muestras
    cv.rect(x, y, 56, 52, WOOD[1]); cv.frame(x, y, 56, 52, INK); shadow(cv, x + 2, y + 52, 56, 4)
    for r in range(3):
        cv.rect(x + 2, y + 3 + r * 16, 52, 13, "#2a1a10"); cv.rect(x + 2, y + 16 + r * 16, 52, 2, WOOD[3])
        for k in range(6):
            c = ("#5fd4c4", "#f4c84a", "#ff9e45", "#c8f03c", "#4fd8e8", "#f08a9a")[(k + r * 2) % 6]
            cv.rect(x + 5 + k * 8, y + 7 + r * 16, 5, 9, c); cv.rect(x + 5 + k * 8, y + 5 + r * 16, 5, 2, "#f4ead2"); cv.rect(x + 6 + k * 8, y + 8 + r * 16, 1, 6, "#ffffff", 0.6)
    for px, py in ((13, 5),):                               # planta
        x, y = px * S + 2, py * S + 4
        shadow(cv, x + 2, y + 26, 24, 4)
        cv.rect(x + 5, y + 12, 16, 16, "#b4624a"); cv.frame(x + 4, y + 11, 18, 18, INK); cv.rect(x + 4, y + 11, 18, 4, "#d08264"); cv.frame(x + 4, y + 11, 18, 5, INK)
        cv.shape(x - 4, y - 24, x + 30, y + 13, lambda a, b: b > y - 16 and any(((a - x - ox) / 8) ** 2 + ((b - y - oy) / 10) ** 2 < 1 for ox, oy in ((6, 0), (19, 0), (13, -10))),
                 lambda a, b: 0.95 - (b - y + 20) / 36, LEAF, "#10301e")
    healer(cv, rows[6].index("H"), 6)
    cv.save(LEVELS / "telar_coral.png")


def draw_starters():
    """Los 5 animales iniciales, para las cápsulas de la pantalla del Telar."""
    out = ROOT / "build" / "starters.png"
    out.parent.mkdir(exist_ok=True)
    subprocess.run([str(ROOT / "tools/visor.sh"), "-z", "1.25", "-r", "-0.7", "-g", "96", "-c", "5", "-o", str(out),
                    "1", "2", "3", "4", "5"], check=True, stdout=subprocess.DEVNULL)
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(out), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    cv = Canvas(5 * 88, 52)
    bg = raw[:3]
    for k in range(5):
        for y in range(52):
            for x in range(88):
                i = ((y + 15) * 480 + k * 96 + 4 + x) * 3
                solid = max(abs(raw[i + c] - bg[c]) for c in range(3)) >= 3
                cv.set(k * 88 + x, y, tuple(raw[i:i + 3]) if solid else rgb("#0b0905"))
    cv.save(ROOT / "data/sprites/starters.png")


if __name__ == "__main__":
    draw_town()
    draw_lab()
    draw_starters()
