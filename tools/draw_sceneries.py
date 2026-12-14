#!/usr/bin/env python3
"""draw_sceneries.py — Escenarios 2D del combate, pintados por código (480x256).

  -> <salida>/<id>.png          (por defecto data/escenarios/), ya en <= 256 colores
  -> <salida>/<id>_delante.png  capa delantera con transparencia (no la llevan todos)

Se pinta en color continuo (luz direccional, ruido fractal, perspectiva del
suelo, bruma y reflejos) y al final se reduce a la paleta de la textura T8 con
tramado por difusión de error: el PNG es exactamente lo que se verá en la PSP.

Composición común (píxeles de PSP):
  - la meseta del rival, centrada en (354, 120): ahí pisa;
  - la de tu bestia, en (112, 204), casi toda bajo el panel de ataques;
  - desde y=174 lo tapa el panel: se pinta igual, sin detalle propio;
  - la capa delantera (matas, juncos, nieve) se dibuja después de la bestia rival
    y le tapa la base de las patas, para que no parezca que flota.

Después, build_level.py los convierte a assets/scenery/<id>.raw.

Uso: python3 tools/draw_sceneries.py [ids...] [--out carpeta]   (~5 s con varios núcleos)
"""
import math
import random
import struct
import sys
import zlib
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from convert_data import SCENERIES  # noqa: E402
from modelado import cuantizar  # noqa: E402

W, H = 480, 256
RIVAL = (354, 120, 98, 14)       # centro x, fila de los pies, semiejes
PLAYER = (112, 204, 196, 40)
LIGHT = (-0.55, -0.62, 0.56)
# Capa delantera: se dibuja después de la bestia rival y le tapa la base de las patas.
FRONT = (224, 96, 256, 40)       # x, y, ancho, alto en pantalla     # luz desde arriba a la izquierda, algo de frente


# ------------------------------------------------------------------ ruido --

def _perm(seed):
    p = list(range(256))
    random.Random(seed).shuffle(p)
    return p + p


_P = _perm(7)
_V = [random.Random(11 + i).random() for i in range(256)]


def vnoise(x, y):
    xi, yi = math.floor(x), math.floor(y)
    fx, fy = x - xi, y - yi
    xi &= 255
    yi &= 255
    u, v = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = _V[_P[_P[xi] + yi]], _V[_P[_P[xi + 1] + yi]]
    c, d = _V[_P[_P[xi] + yi + 1]], _V[_P[_P[xi + 1] + yi + 1]]
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def fbm(x, y, octaves=4, seed=0):
    s, amp, f, tot = 0.0, 0.5, 1.0, 0.0
    for k in range(octaves):
        s += amp * vnoise(x * f + seed * 31.7 + k * 17.3, y * f + seed * 13.1 + k * 9.7)
        tot += amp
        amp *= 0.5
        f *= 2.03
    return s / tot


def ridged(x, y, octaves=4, seed=0):
    s, amp, f, tot = 0.0, 0.5, 1.0, 0.0
    for k in range(octaves):
        n = vnoise(x * f + seed * 31.7 + k * 17.3, y * f + seed * 13.1 + k * 9.7)
        s += amp * (1 - abs(2 * n - 1))
        tot += amp
        amp *= 0.5
        f *= 2.03
    return s / tot


# ------------------------------------------------------------------ color --

def hexc(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def mix(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k)


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def smooth(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3 - 2 * t)


def grad(stops, t):
    t = clamp(t)
    for i in range(len(stops) - 1):
        if stops[i][0] <= t <= stops[i + 1][0]:
            a, b = stops[i], stops[i + 1]
            return mix(a[1], b[1], (t - a[0]) / max(1e-6, b[0] - a[0]))
    return stops[-1][1]


class Img:
    def __init__(self, c=(0, 0, 0)):
        self.px = [c] * (W * H)

    def get(self, x, y):
        x, y = min(max(int(x), 0), W - 1), min(max(int(y), 0), H - 1)
        return self.px[y * W + x]

    def put(self, x, y, c, a=1.0):
        if 0 <= x < W and 0 <= y < H and a > 0:
            i = y * W + x
            self.px[i] = c if a >= 1 else mix(self.px[i], c, a)

    def glow(self, x, y, c, k):
        if 0 <= x < W and 0 <= y < H and k > 0:
            i = y * W + x
            p = self.px[i]
            self.px[i] = (p[0] + c[0] * k, p[1] + c[1] * k, p[2] + c[2] * k)


class Front:
    """Capa delantera con transparencia (None = hueco), en coordenadas de pantalla."""
    def __init__(self):
        self.px = [None] * (FRONT[2] * FRONT[3])

    def put(self, x, y, c, a=1.0):
        x, y = int(x) - FRONT[0], int(y) - FRONT[1]
        if 0 <= x < FRONT[2] and 0 <= y < FRONT[3] and a >= 0.5:
            self.px[y * FRONT[2] + x] = c


def front_tufts(fr, seed, dark, lit, n, h=(4, 9), lean=0.5, spot=None):
    """Matas delante de los pies: su base, justo por delante de la fila del rival."""
    cx, cy, rx, ry = spot or RIVAL
    rnd = random.Random(seed)
    for _ in range(n):
        x = cx + rnd.uniform(-rx * 0.95, rx * 0.95)
        base = cy + rnd.uniform(0, ry * 0.55)
        if math.hypot((x - cx) / rx, (base - cy) / ry) > 0.98:
            continue
        for k in range(rnd.randint(3, 7)):
            hh = rnd.uniform(*h)
            bend = rnd.uniform(-lean, lean)
            x0 = x + rnd.uniform(-2.5, 2.5)
            for j in range(int(hh)):
                t = j / hh
                fr.put(x0 + bend * j * t, base - j, mix(dark, lit, clamp(0.2 + t * 0.8 + rnd.uniform(-0.1, 0.1))))


def front_drift(fr, seed, dark, lit, depth=4.0, spot=None):
    """Nieve o arena suelta justo delante de los pies: un cordón bajo, de cresta
    irregular y del color del claro, que hunde un poco las patas."""
    cx, cy, rx, ry = spot or RIVAL
    for x in range(int(cx - rx * 0.85), int(cx + rx * 0.85)):
        u = (x - cx) / (rx * 0.85)
        taper = math.sqrt(max(0.0, 1 - u ** 4))
        top = cy - 1 - depth * taper * (0.55 + 0.7 * fbm(x / 6, 0, 3, seed))
        bottom = cy + 3
        for y in range(int(top), int(bottom)):
            t = (y - top) / max(1, bottom - top)
            c = mix(lit, dark, clamp(t * 0.5 + (vnoise(x * 0.9, y * 0.9 + seed) - 0.5) * 0.35))
            fr.put(x, y, c)


# ------------------------------------------------------------------ capas --

def sky(img, y1, stops, sun=None):
    """Degradado y, si hay sol (x, y, color, radio, fuerza), su halo."""
    for y in range(y1):
        base = grad(stops, y / max(1, y1 - 1))
        for x in range(W):
            c = base
            if sun:
                sx, sy, sc, r, k = sun
                d = math.hypot(x - sx, (y - sy) * 1.15) / r
                c = add(c, sc, k * (math.exp(-d * d * 4) + 0.35 * math.exp(-d)))
            img.put(x, y, c)


def clouds(img, y0, y1, cover, scale, seed, light, dark, alpha=1.0, flat=0.35):
    """Cúmulos de ruido fractal, iluminados por arriba; más aplastados abajo."""
    for y in range(y0, y1):
        t = (y - y0) / max(1, y1 - y0)
        sy = scale * flat * (1 - 0.55 * t)
        for x in range(W):
            n = fbm(x / scale, y / sy, 5, seed)
            d = smooth(cover, cover + 0.16, n)
            if d <= 0:
                continue
            up = fbm(x / scale, (y - 4) / sy, 5, seed)
            lit = clamp(0.55 + (n - up) * 7)
            img.put(x, y, mix(dark, light, lit), d * alpha)


def mountains(img, base, amp, scale, seed, dark, lit, haze, hz, snow=None, bottom=None,
              sharp=True, strata=0.0, x0=0, x1=W):
    """Cordillera: cresta de ruido, luz por la pendiente, barrancos que bajan por
    ella, nieve en lo alto y bruma. Solo entre x0 y x1, con los extremos caídos."""
    bottom = bottom or base + 4
    hf = ridged if sharp else fbm
    taper = lambda x: smooth(x0, x0 + 40, x) * smooth(x1, x1 - 40, x) if (x0 > 0 or x1 < W) else 1.0
    hs = [base - amp * hf(x / scale, 0.5, 5, seed) * taper(x) for x in range(-1, W + 1)]
    for x in range(max(0, x0), min(W, x1)):
        top = int(hs[x + 1])
        slope = hs[x + 2] - hs[x]
        face = clamp(0.5 - slope * 0.35)
        for y in range(max(top, 0), bottom):
            dy = y - top
            depth = dy / max(1, bottom - top)
            # Relieve 2D: normal por diferencias finitas y luz direccional.
            h0 = ridged(x / 15, y / 9, 5, seed + 3)
            nx = -(ridged((x + 1) / 15, y / 9, 5, seed + 3) - h0) * 9
            ny = -(ridged(x / 15, (y + 1) / 9, 5, seed + 3) - h0) * 9
            n = math.sqrt(nx * nx + ny * ny + 1)
            lam = clamp((nx * LIGHT[0] + ny * LIGHT[1] + LIGHT[2]) / n)
            l = clamp(lam * 0.75 + face * 0.35 - depth * 0.3 - 0.05)
            if strata:
                l = clamp(l + strata * (math.sin(y * 0.9 + fbm(x / 30, y / 10, 2, seed) * 6) * 0.5))
            c = mix(dark, lit, l)
            if snow and depth < snow[1] * (0.4 + 0.9 * fbm(x / 6, y / 4, 3, seed + 9)) and ny / n < 0.35:
                c = mix(mul(snow[0], 0.6), snow[0], clamp(lam * 1.2))
            img.put(x, y, mix(c, haze, clamp(hz + depth * 0.25)))


def perspective(img, hy, y0, y1, fn, cam=100.0):
    """Suelo en perspectiva: fn(x, y, X, Z) con X, Z en el mundo."""
    for y in range(max(y0, hy + 1), y1):
        z = cam / (y - hy)
        for x in range(W):
            img.put(x, y, fn(x, y, (x - W / 2) * z / cam, z))


def haze_of(c, haze, z, k):
    return mix(c, haze, clamp(1 - math.exp(-z * k)))


def patch(img, cx, cy, rx, ry, fn, seed, edge=0.22, rim=None):
    """Claro donde pisa una bestia: fn(x, y, u, v) da su color; borde irregular
    fundido con el suelo y, si `rim`, un canto oscuro por delante."""
    for y in range(int(cy - ry * 1.5), int(cy + ry * 1.6)):
        for x in range(int(cx - rx * 1.25), int(cx + rx * 1.25)):
            u, v = (x - cx) / rx, (y - cy) / ry
            wob = (fbm(x / 9, y / 5, 3, seed) - 0.5) * edge * 2
            r = math.hypot(u, v) + wob
            m = smooth(1.02, 0.8, r)
            if rim and v > 0.1:
                rr = math.hypot(u, (y - cy - 3) / ry) + wob
                k = smooth(1.02, 0.9, rr) * (1 - m)
                if k > 0:
                    img.put(x, y, rim, k * 0.6)
            if m > 0:
                img.put(x, y, fn(x, y, u, v), m)


def conifer(img, cx, base, h, w, dark, lit, haze, hz, seed):
    """Abeto: pisos dentados, luz por la izquierda y, bajo cada piso, sombra."""
    rnd = random.Random(seed)
    tiers = rnd.randint(6, 9)
    trunk_h = max(2, int(h * 0.1))
    bark = mix(hexc("#3a2a1e"), haze, hz)
    for y in range(base - trunk_h, base):
        for x in range(int(cx - max(1, w * 0.05)), int(cx + max(1, w * 0.05)) + 1):
            img.put(x, y, bark)
    top = base - h
    for y in range(int(top), base - trunk_h + 1):
        t = clamp((y - top) / max(1, h - trunk_h))
        ft = (t * tiers) % 1.0
        half = w * 0.5 * (0.08 + 0.92 * t ** 0.9) * (0.62 + 0.38 * ft)
        half *= 1 + (vnoise(y * 0.35, seed) - 0.5) * 0.3
        for x in range(int(cx - half) - 1, int(cx + half) + 2):
            u = (x - cx) / max(0.5, half)
            if abs(u) > 1:
                continue
            if abs(u) > 0.6 and vnoise(x * 0.9 + seed, y * 0.7) < (abs(u) - 0.6) * 2.4:
                continue
            l = clamp(0.5 - 0.42 * u + (ft - 0.45) * 0.7 + (vnoise(x * 0.9, y * 0.9 + seed) - 0.5) * 0.35)
            img.put(x, y, mix(mix(dark, lit, l), haze, hz))


def canopy(img, blobs, dark, lit, haze=None, hz=0.0, seed=0, tex=0.35):
    """Copa, mata o roca: unión de esferas con luz direccional y textura."""
    xs = [b[0] - b[2] for b in blobs] + [b[0] + b[2] for b in blobs]
    ys = [b[1] - b[2] for b in blobs] + [b[1] + b[2] for b in blobs]
    for y in range(max(0, int(min(ys)) - 1), min(H, int(max(ys)) + 2)):
        for x in range(max(0, int(min(xs)) - 1), min(W, int(max(xs)) + 2)):
            best = None
            for bx, by, r in blobs:
                dx, dy = x - bx, y - by
                rr = r * (0.85 + 0.3 * vnoise(x * 0.25 + seed, y * 0.25))
                z2 = rr * rr - dx * dx - dy * dy
                if z2 > 0:
                    z = math.sqrt(z2)
                    if best is None or z > best[0]:
                        best = (z, dx, dy, rr)
            if best is None:
                continue
            z, dx, dy, rr = best
            l = clamp((dx * LIGHT[0] + dy * LIGHT[1] + z * LIGHT[2]) / rr)
            l = clamp(l * (1 - tex) + fbm(x / 2.2, y / 2.2, 3, seed) * tex * 1.6 - tex * 0.3)
            c = mix(dark, lit, l)
            img.put(x, y, mix(c, haze, hz) if haze else c)


def trunk(img, x0, x1, y0, y1, dark, lit, seed, flare=0):
    """Tronco cilíndrico con corteza en vetas verticales y raíces abiertas abajo."""
    for y in range(y0, y1):
        f = smooth(y1 - 24, y1, y) * flare
        a, b = x0 - f, x1 + f
        for x in range(int(a), int(b) + 1):
            u = (x - a) / max(1, b - a)
            l = max(0.0, math.sin(u * math.pi)) ** 0.7 * (1 - u * 0.75)
            v = ridged(x / 2.5, y / 14, 3, seed)
            img.put(x, y, mix(dark, lit, clamp(l * 0.8 + (v - 0.5) * 0.6)))


def shafts(img, bands, color, k, y1):
    """Haces de luz inclinados, suaves y con algo de ruido."""
    for y in range(y1):
        fade = (1 - y / y1) ** 0.7
        for x in range(W):
            s = 0.0
            for x0, w, slope in bands:
                d = abs(x - (x0 + y * slope)) / w
                s += math.exp(-d * d * 3)
            if s > 0.02:
                img.glow(x, y, color, k * s * fade * (0.7 + 0.6 * fbm(x / 14, y / 40, 2, 4)))


def fog(img, y0, y1, color, k, seed, scale=60):
    for y in range(y0, y1):
        t = math.sin(math.pi * (y - y0) / max(1, y1 - y0))
        for x in range(W):
            img.put(x, y, color, k * t * smooth(0.3, 0.75, fbm(x / scale, y / 12, 4, seed)))


def reeds(img, x0, y0, n, seed, dark, lit, h=(10, 22)):
    rnd = random.Random(seed)
    for _ in range(n):
        x, hh = x0 + rnd.uniform(-10, 10), rnd.randint(*h)
        lean = rnd.uniform(-0.35, 0.35)
        for j in range(hh):
            t = j / hh
            img.put(int(x + lean * j * t), y0 - j, mix(dark, lit, clamp(0.3 + t * 0.6 + rnd.uniform(-0.1, 0.1))))


def grass_tufts(img, y0, y1, n, seed, dark, lit, h=(3, 8), avoid=None):
    rnd = random.Random(seed)
    for _ in range(n):
        x, y = rnd.randrange(W), rnd.randrange(y0, y1)
        if avoid and avoid(x, y):
            continue
        near = (y - y0) / max(1, y1 - y0)
        for k in range(rnd.randint(3, 6)):
            hh = rnd.randint(*h) * (0.5 + near)
            lean = rnd.uniform(-0.5, 0.5)
            for j in range(int(hh)):
                t = j / max(1, hh)
                img.put(int(x + k - 2 + lean * j), y - j, mix(dark, lit, t))


def outside(spot, k):
    """Para no pintar matas encima del claro de `spot`."""
    cx, cy, rx, ry = spot
    return lambda x, y: math.hypot((x - cx) / rx, (y - cy) / ry) < k


# ---------------------------------------------------------------- reducir --

def quantize(img):
    """Paleta de 256 por median cut y difusión de error (Floyd-Steinberg, serpentina)."""
    px = [tuple(int(clamp(c) * 255 + 0.5) for c in p) for p in img.px]
    reduced = [(r & 0xF8 | 4, g & 0xF8 | 4, b & 0xF8 | 4) for r, g, b in px]
    palette, _ = cuantizar(reduced)
    cache = {}

    def nearest(r, g, b):
        key = (int(r) >> 2, int(g) >> 2, int(b) >> 2)
        i = cache.get(key)
        if i is None:
            i = min(range(len(palette)), key=lambda k: (palette[k][0] - r) ** 2 * 3
                    + (palette[k][1] - g) ** 2 * 4 + (palette[k][2] - b) ** 2 * 2)
            cache[key] = i
        return i

    err = [[0.0, 0.0, 0.0] for _ in range(W * H)]
    out = [None] * (W * H)
    for y in range(H):
        d = 1 if y % 2 == 0 else -1
        for x in (range(W) if d > 0 else range(W - 1, -1, -1)):
            i = y * W + x
            c = [clamp(px[i][k] + err[i][k], 0, 255) for k in range(3)]
            p = palette[nearest(*c)]
            out[i] = p
            e = [(c[k] - p[k]) * 0.85 for k in range(3)]
            for dx, dy, f in ((d, 0, 7), (-d, 1, 3), (0, 1, 5), (d, 1, 1)):
                xx, yy = x + dx, y + dy
                if 0 <= xx < W and yy < H:
                    q = err[yy * W + xx]
                    for k in range(3):
                        q[k] += e[k] * f / 16
    return out


def save_front(path, fr):
    """PNG RGBA de la capa delantera (alfa 0/255), ya en <= 255 colores."""
    w, h = FRONT[2], FRONT[3]
    cols = [tuple(int(clamp(c) * 255 + 0.5) for c in p) for p in fr.px if p is not None]
    palette, idx = cuantizar(cols, 255) if cols else ([], [])
    it = iter(idx)
    rgba = [(*palette[next(it)], 255) if p is not None else (0, 0, 0, 0) for p in fr.px]
    raw = b"".join(b"\0" + bytes(v for p in rgba[y * w:(y + 1) * w] for v in p) for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def save_png(path, px):
    raw = b"".join(b"\0" + bytes(v for p in px[y * W:(y + 1) * W] for v in p) for y in range(H))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ------------------------------------------------------------ escenarios --

def bosque():
    img = Img()
    HY = 88
    haze = hexc("#c9dccb")
    sky(img, 104, [(0, hexc("#7fa9bf")), (0.7, hexc("#bcd5cc")), (1, haze)],
        sun=(300, -30, hexc("#fff1c4"), 160, 0.25))
    # Bosque lejano en tres planos, cada vez menos brumoso.
    for base, hmin, hmax, step, hz, seed in ((94, 18, 30, 7, 0.72, 1), (100, 28, 44, 10, 0.5, 2),
                                             (106, 40, 64, 16, 0.3, 3)):
        rnd = random.Random(seed)
        x = -10
        while x < W + 10:
            h = rnd.uniform(hmin, hmax)
            conifer(img, x, base + rnd.randint(-2, 2), h, h * 0.42, hexc("#16301f"), hexc("#4f7a4a"),
                    haze, hz, seed * 100 + int(x))
            x += rnd.uniform(step * 0.6, step * 1.2)
        fog(img, base - 26, base + 6, haze, 0.35, seed + 10)

    def floor(x, y, X, Z):
        patches = fbm(X * 0.35, Z * 0.35, 4, 21)
        moss = mix(hexc("#2f4f22"), hexc("#5f8a3a"), clamp(patches * 1.3 - 0.1))
        litter = mix(hexc("#4a3a24"), hexc("#7a6040"), fbm(X * 1.3, Z * 1.3, 3, 22))
        c = mix(moss, litter, smooth(0.55, 0.7, fbm(X * 0.18, Z * 0.18, 3, 23)))
        near = clamp(1.4 / Z)
        blades = vnoise(x * 0.8, y * 0.22) - 0.5
        c = mul(c, 1 + blades * 0.45 * near + (fbm(X * 3, Z * 3, 2, 24) - 0.5) * 0.3 * clamp(1 - Z / 25))
        return haze_of(c, haze, Z, 0.05)
    perspective(img, HY, 100, H, floor)
    shafts(img, [(160, 10, 0.5), (205, 6, 0.5), (300, 14, 0.5), (360, 7, 0.5)], hexc("#fff2c0"), 0.16, 176)

    def dirt(x, y, u, v):
        c = mix(hexc("#5e4a30"), hexc("#94784c"), clamp(fbm(x / 4, y / 2, 4, 31) * 1.3 - 0.15 - v * 0.15))
        return mix(c, hexc("#55703a"), smooth(0.4, 1.0, math.hypot(u, v)) * 0.6)
    patch(img, *RIVAL, dirt, 41)
    patch(img, *PLAYER, dirt, 42)
    grass_tufts(img, 104, 174, 160, 43, hexc("#2c4a1e"), hexc("#8fb85a"), avoid=outside(RIVAL, 0.8))
    # Matorral al pie del bosque.
    for cx, cy, r in ((236, 106, 8), (252, 104, 10), (268, 107, 7), (452, 108, 9), (190, 112, 7)):
        canopy(img, [(cx, cy, r), (cx - r * 0.7, cy + 2, r * 0.7), (cx + r * 0.7, cy + 1, r * 0.75)],
               hexc("#1c3418"), hexc("#6e9a48"), seed=cx)
    # Troncos y copas del primer plano, a contraluz.
    trunk(img, -8, 26, 0, H, hexc("#1e140e"), hexc("#7a5a3c"), 51, flare=10)
    trunk(img, 452, 492, 0, H, hexc("#1e140e"), hexc("#7a5a3c"), 52, flare=10)
    trunk(img, 40, 48, 0, 112, hexc("#24180f"), hexc("#6a4c30"), 53, flare=3)
    canopy(img, [(0, 0, 40), (34, -10, 34), (60, -16, 26), (-10, 30, 24)], hexc("#0f2414"), hexc("#4f7a3a"), seed=61)
    canopy(img, [(480, 2, 42), (446, -12, 32), (420, -20, 26)], hexc("#0f2414"), hexc("#4f7a3a"), seed=62)
    return img


def sabana():
    img = Img()
    HY = 98
    haze = hexc("#f0d8b0")
    sky(img, 112, [(0, hexc("#6f9cc8")), (0.6, hexc("#d8d0b8")), (1, haze)],
        sun=(400, 64, hexc("#fff0c0"), 70, 0.5))
    clouds(img, 20, 70, 0.6, 90, 3, hexc("#fff4e0"), hexc("#c8b8b0"), 0.6, flat=0.18)
    mountains(img, 100, 14, 110, 4, hexc("#8a7a80"), hexc("#b8a8a8"), haze, 0.55, sharp=False, bottom=102)
    mountains(img, 102, 8, 60, 5, hexc("#7a6a58"), hexc("#a8946c"), haze, 0.35, sharp=False, bottom=104)

    def grass(x, y, X, Z):
        dry = fbm(X * 0.25, Z * 0.25, 4, 11)
        c = mix(hexc("#9a7a3c"), hexc("#e0c070"), clamp(dry * 1.3 - 0.1))
        c = mix(c, hexc("#7a7a3a"), smooth(0.6, 0.75, fbm(X * 0.12, Z * 0.12, 3, 12)) * 0.5)
        near = clamp(1.5 / Z)
        c = mul(c, 1 + (vnoise(x * 0.9, y * 0.18) - 0.5) * 0.55 * near + (fbm(X * 2, Z * 2, 2, 13) - 0.5) * 0.2)
        return haze_of(c, haze, Z, 0.06)
    perspective(img, HY, 102, H, grass)
    # Acacias: tronco que se abre en ramas y copa plana en sombrilla.
    for cx, base, s, hz in ((60, 104, 0.55, 0.5), (430, 103, 0.4, 0.6), (196, 106, 1.0, 0.15)):
        bark = mix(hexc("#3a2a1a"), haze, hz)
        h = 44 * s
        for j in range(int(h)):
            t = j / h
            for b, d in ((0, 0), (1, -1), (2, 1)):
                if t < 0.45 and b:
                    continue
                xx = cx + d * (t - 0.45) * 26 * s * (b > 0) + math.sin(t * 3) * 2 * s
                for k in range(max(1, int(3 * s * (1 - t * 0.6)))):
                    img.put(int(xx + k), base - j, bark)
        top = base - h
        blobs = [(cx + dx * s, top + dy * s, r * s) for dx, dy, r in
                 ((-22, 2, 12), (-8, -2, 14), (8, -3, 14), (22, 1, 12), (0, 3, 12), (-30, 5, 8), (30, 5, 8))]
        canopy(img, blobs, mix(hexc("#2e3a18"), haze, hz), mix(hexc("#8a9a48"), haze, hz), seed=cx)

    def earth(x, y, u, v):
        c = mix(hexc("#7a5636"), hexc("#b08658"), clamp(fbm(x / 4, y / 2, 4, 31) * 1.3 - 0.15 - v * 0.2))
        return mix(c, hexc("#b09858"), smooth(0.4, 1.0, math.hypot(u, v)) * 0.5)
    patch(img, *RIVAL, earth, 41)
    patch(img, *PLAYER, earth, 42)
    grass_tufts(img, 104, 174, 220, 44, hexc("#7a5a28"), hexc("#f4dc90"), h=(4, 11), avoid=outside(RIVAL, 0.85))
    return img


def costa():
    img = Img()
    HY = 90
    haze = hexc("#cfe6f0")
    sky_stops = [(0, hexc("#3f86d0")), (0.75, hexc("#9cc8ea")), (1, haze)]
    sky(img, HY + 1, sky_stops, sun=(120, -20, hexc("#fffbe8"), 140, 0.2))
    clouds(img, 6, 80, 0.52, 70, 7, hexc("#ffffff"), hexc("#a8bcd4"), 1.0, flat=0.3)
    # Cabo lejano a la izquierda: acantilado con vegetación.
    mountains(img, 91, 30, 60, 8, hexc("#3e5040"), hexc("#8aa07a"), haze, 0.45, sharp=False, bottom=91,
              x0=-60, x1=200)
    # Mar: color por distancia, oleaje en el mundo y reflejo del cielo.
    shore = 116
    for y in range(HY + 1, shore + 8):
        z = 100 / (y - HY)
        for x in range(W):
            X = (x - W / 2) * z / 100
            wv = fbm(X * 0.5, z * 2.2, 4, 31)
            deep = mix(hexc("#1d4e7e"), hexc("#2f8aa6"), clamp(1.2 - z / 12))
            ry = min(HY, int(2 * HY - y + (wv - 0.5) * 18))
            refl = img.get(x + (wv - 0.5) * 6, ry)
            c = mix(deep, refl, clamp(0.25 + 0.4 * (1 - 1 / (1 + z * 0.1))))
            c = mul(c, 0.85 + wv * 0.35)
            if wv > 0.66 and vnoise(x * 0.5, y * 1.7) > 0.55:
                c = mix(c, hexc("#e8f6fa"), 0.6)
            img.put(x, y, c)

    def sand(x, y, X, Z):
        c = mix(hexc("#c8a874"), hexc("#ecd6a6"), clamp(fbm(X * 0.6, Z * 0.6, 4, 41) * 1.2))
        wet = smooth(126, 112, y + (fbm(x / 20, 0, 3, 42) - 0.5) * 10)
        c = mix(c, hexc("#9c8258"), wet * 0.6)
        ripple = math.sin(Z * 9 + fbm(X * 0.4, Z * 0.4, 3, 43) * 8)
        c = mul(c, 1 + ripple * 0.05 * clamp(2 / Z) + (vnoise(x * 1.3, y * 1.3) - 0.5) * 0.12)
        return haze_of(c, haze, Z, 0.03)
    for y in range(shore - 8, H):
        z = 100 / (y - HY)
        for x in range(W):
            edge = shore + (fbm(x / 26, 0, 4, 44) - 0.5) * 14
            if y >= edge:
                img.put(x, y, sand(x, y, (x - W / 2) * z / 100, z))
            elif y >= edge - 3:
                img.put(x, y, hexc("#f4fbfc"), 0.8 - (edge - y) * 0.2)
    for cx, cy, r in ((20, 122, 16), (40, 126, 10), (462, 116, 12)):
        canopy(img, [(cx, cy, r), (cx + r * 0.6, cy + 3, r * 0.7)], hexc("#2a2a30"), hexc("#9a98a0"), seed=cx, tex=0.5)

    def packed(x, y, u, v):
        return mix(hexc("#b49460"), hexc("#dcc08c"), clamp(fbm(x / 4, y / 2, 4, 51) * 1.3 - 0.1 - v * 0.2))
    patch(img, *RIVAL, packed, 41)
    patch(img, *PLAYER, packed, 42)
    return img


def cumbres():
    img = Img()
    haze = hexc("#cfe0f4")
    sky(img, H, [(0, hexc("#1f4f9c")), (0.42, hexc("#6f9ed8")), (0.6, haze), (1, haze)],
        sun=(420, 30, hexc("#fff8e0"), 60, 0.55))
    mountains(img, 112, 74, 55, 41, hexc("#4c5c7c"), hexc("#b8c8e0"), haze, 0.5,
              snow=(hexc("#f6f9ff"), 0.4), bottom=130)
    mountains(img, 124, 52, 40, 42, hexc("#3c4a66"), hexc("#a0b0cc"), haze, 0.25,
              snow=(hexc("#ffffff"), 0.3), bottom=136)
    # Mar de nubes en perspectiva, iluminado por arriba.
    HY = 104
    for y in range(114, H):
        z = 100 / (y - HY)
        for x in range(W):
            X = (x - W / 2) * z / 100
            n = fbm(X * 0.18, z * 0.5, 5, 43)
            up = fbm(X * 0.18, (z + 0.6) * 0.5, 5, 43)
            c = mix(hexc("#8ea4c8"), hexc("#ffffff"), clamp(0.6 + (n - up) * 4))
            img.put(x, y, mix(c, haze, clamp(1.2 - z / 3)), smooth(114, 130, y))
    clouds(img, 120, 150, 0.45, 50, 44, hexc("#ffffff"), hexc("#9ab0d0"), 0.9, flat=0.4)
    rock_d, rock_l = hexc("#2e2a30"), hexc("#a49a94")

    def crag(cx, top, rx, depth, seed):
        for y in range(top - 2, top + depth):
            t = (y - top) / depth
            half = rx * (1 - 0.6 * max(t, 0) ** 1.4) + (fbm(y / 6, 0, 3, seed) - 0.5) * 14
            for x in range(int(cx - half), int(cx + half)):
                u = (x - cx) / half
                l = clamp(0.62 - 0.4 * u - t * 0.3 + (ridged(x / 5, y / 14, 3, seed) - 0.5) * 0.7)
                mist = smooth(0.45, 1.0, t + (fbm(x / 12, y / 6, 3, seed + 1) - 0.5) * 0.5)
                img.put(x, y, mix(mix(rock_d, rock_l, l), hexc("#dfe8f6"), mist), 1 - smooth(0.85, 1.0, mist))
    crag(RIVAL[0], RIVAL[1], RIVAL[2] + 4, 64, 45)
    crag(PLAYER[0], PLAYER[1] - 26, PLAYER[2], 90, 46)

    def ledge(x, y, u, v):
        c = mix(hexc("#6a6460"), hexc("#b4aca2"), clamp(fbm(x / 3, y / 2, 4, 47) * 1.2 - v * 0.2))
        return mix(c, hexc("#6a7a4a"), smooth(0.55, 0.7, fbm(x / 8, y / 4, 3, 48)) * 0.7)
    patch(img, *RIVAL, ledge, 41, edge=0.12, rim=hexc("#1e1c20"))
    patch(img, *PLAYER, ledge, 42, edge=0.12, rim=hexc("#1e1c20"))
    return img


def cueva():
    img = Img()
    HY = 90
    lights = [(58, 104, hexc("#40e0d0"), 70), (442, 100, hexc("#8a70ff"), 80), (214, 98, hexc("#40e0d0"), 40),
              (250, 70, hexc("#6080b0"), 140)]

    def lit_by(x, y, c, k=1.0):
        for lx, ly, lc, r in lights:
            d = math.hypot(x - lx, (y - ly) * 1.3) / r
            c = add(c, mul(lc, k * 0.55 * math.exp(-d * d * 2.2)))
        return c
    # Pared y galería del fondo.
    for y in range(H):
        for x in range(W):
            n = ridged(x / 22, y / 16, 5, 61)
            img.put(x, y, lit_by(x, y, mix(hexc("#0c0a10"), hexc("#3a3040"), n * 0.9)))
    for y in range(40, 112):
        for x in range(120, 400):
            u, v = (x - 254) / 128, (y - 98) / 50
            r = math.hypot(u, v) + (fbm(x / 14, y / 10, 4, 62) - 0.5) * 0.4
            if r < 1:
                deep = mix(hexc("#2a3a52"), hexc("#0e121c"), clamp(max(r, 0) ** 0.6))
                img.put(x, y, mix(img.get(x, y), deep, smooth(1.0, 0.75, r)))

    def floor(x, y, X, Z):
        n = ridged(X * 0.7, Z * 0.9, 4, 63)
        c = mix(hexc("#16121a"), hexc("#4e4456"), n * 0.8 + fbm(X * 3, Z * 3, 2, 64) * 0.2)
        if fbm(X * 0.3, Z * 0.5, 3, 65) > 0.64:      # charcos que reflejan
            c = mix(c, img.get(x, 2 * HY - y + 24), 0.5)
        return lit_by(x, y, c, 1.2)
    perspective(img, HY, 104, H, floor)
    # Estalactitas y estalagmitas.
    rnd = random.Random(66)
    for _ in range(30):
        x, l, w = rnd.randrange(W), rnd.randint(10, 42), rnd.uniform(3, 8)
        for j in range(l):
            half = w * (1 - j / l) ** 1.2
            for xx in range(int(x - half), int(x + half) + 1):
                u = (xx - x) / max(1, half)
                c = mix(hexc("#14101a"), hexc("#5a4e60"), clamp(0.55 - 0.45 * u + (vnoise(xx, j * 0.3) - 0.5) * 0.3))
                img.put(xx, j, lit_by(xx, j, c))
    for x, base, l, w in ((150, 108, 14, 5), (170, 110, 9, 4), (470, 112, 20, 7), (290, 104, 8, 4)):
        for j in range(l):
            half = w * (1 - j / l)
            for xx in range(int(x - half), int(x + half) + 1):
                u = (xx - x) / max(1, half)
                img.put(xx, base - j, lit_by(xx, base - j, mix(hexc("#14101a"), hexc("#5a4e60"), clamp(0.55 - 0.45 * u))))
    # Racimos de cristales que dan la luz: prismas inclinados, cara izquierda iluminada.
    def crystal(cx, base, h, w, ang, cc):
        dx = math.sin(ang)
        for j in range(int(h)):
            t = j / h
            half = w * (1 - max(0, t - 0.7) / 0.3) if t > 0.7 else w
            mid = cx + dx * j
            for xx in range(int(mid - half), int(mid + half) + 1):
                u = (xx - mid) / max(0.5, half)
                l = 0.85 if u < -0.2 else 0.45 if u < 0.3 else 0.25
                if abs(u + 0.2) < 0.12:
                    l = 1.0
                img.put(xx, int(base - j), mix(mul(cc, 0.35), hexc("#f4ffff"), clamp(l * (0.6 + 0.4 * t))))
    rnd = random.Random(68)
    for cx, base, size, col in ((58, 114, 1.0, "#40e0d0"), (442, 110, 1.2, "#8a70ff"), (214, 104, 0.5, "#40e0d0")):
        cc = hexc(col)
        for _ in range(7):
            crystal(cx + rnd.uniform(-10, 10) * size, base + rnd.uniform(-1, 2), rnd.uniform(8, 24) * size,
                    rnd.uniform(1.5, 3.2) * size, rnd.uniform(-0.5, 0.5), cc)

    def ledge(x, y, u, v):
        c = mix(hexc("#2a2430"), hexc("#6a5e70"), clamp(fbm(x / 3, y / 2, 4, 67) * 1.2 - v * 0.25))
        return lit_by(x, y, c, 0.8)
    patch(img, *RIVAL, ledge, 41, edge=0.15)
    patch(img, *PLAYER, ledge, 42, edge=0.15)
    return img


def glaciar():
    img = Img()
    HY = 96
    haze = hexc("#e2ecf4")
    sky(img, HY + 2, [(0, hexc("#7c9cc0")), (0.7, hexc("#c8d8e8")), (1, haze)],
        sun=(140, 10, hexc("#ffffff"), 90, 0.25))
    clouds(img, 4, 60, 0.55, 110, 71, hexc("#f4f8fc"), hexc("#aab8cc"), 0.7, flat=0.15)
    mountains(img, 84, 46, 60, 72, hexc("#5a6c88"), hexc("#dce6f2"), haze, 0.45,
              snow=(hexc("#ffffff"), 0.7), bottom=100)
    # Frente del glaciar: seracs azules con grietas verticales.
    for x in range(W):
        top = 78 + int(16 * ridged(x / 26, 0.5, 4, 73)) + int(6 * vnoise(x / 5, 2))
        for y in range(top, 106):
            t = (y - top) / max(1, 106 - top)
            crack = ridged(x / 3.5, y / 30, 3, 74)
            c = mix(hexc("#5a9ac8"), hexc("#eaf6ff"), clamp(0.9 - t * 0.6 - crack * 0.5 - (x % 23 < 2) * 0.2))
            if y < top + 3:
                c = hexc("#ffffff")
            img.put(x, y, mix(c, haze, 0.25))

    def snow(x, y, X, Z):
        n = fbm(X * 0.3, Z * 0.8, 4, 75)
        sast = math.sin(X * 1.5 + Z * 4 + fbm(X * 0.3, Z * 0.3, 3, 76) * 6)
        c = mix(hexc("#a8c0dc"), hexc("#ffffff"), clamp(0.55 + n * 0.5 + sast * 0.08 * clamp(2 / Z)))
        if fbm(X * 0.15, Z * 0.4, 3, 77) > 0.66:
            c = mix(c, hexc("#8ab8dc"), 0.45)
        c = mul(c, 1 + (vnoise(x * 1.5, y * 1.5) - 0.5) * 0.06)
        return haze_of(c, haze, Z, 0.03)
    perspective(img, HY, 106, H, snow)

    def packed(x, y, u, v):
        return mix(hexc("#c4d4e6"), hexc("#f2f6fb"), clamp(fbm(x / 6, y / 3, 4, 78) * 0.7 + 0.4 - v * 0.2))
    patch(img, *RIVAL, packed, 41)
    patch(img, *PLAYER, packed, 42)
    return img


def desierto():
    img = Img()
    HY = 100
    haze = hexc("#f2cfa0")
    sky(img, HY + 2, [(0, hexc("#5f86bc")), (0.55, hexc("#d8b896")), (1, haze)],
        sun=(390, 58, hexc("#fff0c8"), 60, 0.55))
    mountains(img, 100, 34, 90, 81, hexc("#8a4a34"), hexc("#d08a5c"), haze, 0.45, sharp=False,
              bottom=104, strata=0.25)

    def dunes(x, y, X, Z):
        h = fbm(X * 0.12, Z * 0.35, 4, 82)
        hx = fbm((X + 0.4) * 0.12, Z * 0.35, 4, 82)
        l = clamp(0.62 + (hx - h) * 27)
        c = mix(hexc("#a8643a"), hexc("#f6d098"), l)
        ripple = math.sin(X * 6 + Z * 3 + fbm(X * 0.5, Z * 0.5, 3, 83) * 10)
        c = mul(c, 1 + ripple * 0.06 * clamp(2.5 / Z) + (vnoise(x * 1.4, y * 1.4) - 0.5) * 0.06)
        return haze_of(c, haze, Z, 0.05)
    perspective(img, HY, 103, H, dunes)

    def pan(x, y, u, v):
        c = mix(hexc("#b07a4c"), hexc("#e4b884"), clamp(fbm(x / 4, y / 2, 4, 84) * 1.2 - v * 0.2))
        return mul(c, 0.78 if ridged(x / 6, y / 3, 3, 85) > 0.88 else 1.0)
    patch(img, *RIVAL, pan, 41)
    patch(img, *PLAYER, pan, 42)
    for cx, cy, r in ((190, 112, 5), (204, 113, 3), (470, 118, 7), (24, 130, 9)):
        canopy(img, [(cx, cy, r)], hexc("#4a2a1c"), hexc("#c08a60"), seed=cx, tex=0.4)
    return img


def pantano():
    img = Img()
    HY = 100
    haze = hexc("#b8c4ac")
    sky(img, HY + 1, [(0, hexc("#7c8c80")), (0.7, hexc("#aab6a0")), (1, haze)],
        sun=(250, 20, hexc("#f4f0d8"), 160, 0.2))
    clouds(img, 0, 70, 0.45, 120, 91, hexc("#c4ccb8"), hexc("#7a8678"), 0.6, flat=0.2)

    def branch(x, y, ang, length, width, col, rnd, depth):
        steps = int(length)
        for k in range(steps):
            t = k / max(1, steps)
            ang += rnd.uniform(-0.12, 0.12)
            x, y = x + math.cos(ang), y - math.sin(ang)
            w = width * (1 - t * 0.6)
            for m in range(-int(w / 2), int(w / 2) + 1):
                img.put(int(x + m), int(y), mix(col, (0, 0, 0), 0.25 * (m > 0)))
            if depth < 2 and k > steps * 0.35 and rnd.random() < 0.07:
                branch(x, y, ang + rnd.choice((-1, 1)) * rnd.uniform(0.5, 1.0), length * 0.5,
                       max(1, w * 0.6), col, rnd, depth + 1)
            if depth >= 1 and rnd.random() < 0.18:       # musgo colgante
                for d in range(rnd.randint(3, 10)):
                    img.put(int(x), int(y + d), mix(col, hexc("#7a8a58"), 0.45), 0.8 - d * 0.06)
        return x, y

    def bare_tree(cx, base, h, col, seed):
        rnd = random.Random(seed)
        branch(cx, base, math.pi / 2 + rnd.uniform(-0.12, 0.12), h, max(2, h / 14), col, rnd, 0)
        for _ in range(3):
            branch(cx, base - rnd.uniform(0.45, 0.8) * h, math.pi / 2 + rnd.choice((-1, 1)) * rnd.uniform(0.6, 1.1),
                   h * rnd.uniform(0.3, 0.45), max(1, h / 22), col, rnd, 1)
    rnd = random.Random(92)
    for layer, hz in ((0, 0.65), (1, 0.4)):
        for _ in range(7):
            bare_tree(rnd.randrange(W), HY + 2 + layer * 4, rnd.uniform(40, 80) * (1 + layer * 0.3),
                      mix(hexc("#1e2418"), haze, hz), rnd.randrange(999))
        fog(img, HY - 30, HY + 8, haze, 0.55, 93 + layer, scale=50)

    def water(x, y, X, Z):
        wv = fbm(X * 0.6, Z * 3, 3, 94)
        refl = img.get(x + (wv - 0.5) * 3, min(HY, int(2 * HY - y + (wv - 0.5) * 6)))
        c = mix(hexc("#1c2a20"), refl, clamp(0.55 - 0.2 / Z))
        weed = fbm(X * 1.4, Z * 2.6, 4, 95)
        if weed > 0.6:
            c = mix(c, mix(hexc("#3e5a22"), hexc("#8aa048"), fbm(X * 6, Z * 6, 2, 96)),
                    smooth(0.6, 0.66, weed) * (0.8 if (x + y) & 1 else 1.0))
        return c
    perspective(img, HY, 102, H, water)
    for _ in range(18):
        x, y = rnd.randrange(W), rnd.randrange(126, 174)
        r = 3 + (y - 120) / 14
        for yy in range(int(y - r * 0.35), int(y + r * 0.35) + 1):
            for xx in range(int(x - r), int(x + r) + 1):
                u, v = (xx - x) / r, (yy - y) / (r * 0.35)
                if u * u + v * v < 1 and not (u > 0.1 and abs(v) < 0.15):
                    img.put(xx, yy, mix(hexc("#3a6a2a"), hexc("#8ab45a"), clamp(0.6 - u * 0.3 - v * 0.3)))
    fog(img, 104, 140, hexc("#c8d0bc"), 0.3, 97, scale=80)

    def mud(x, y, u, v):
        c = mix(hexc("#3a3424"), hexc("#7a6c44"), clamp(fbm(x / 4, y / 2, 4, 98) * 1.3 - v * 0.25))
        return mix(c, hexc("#5a6a34"), smooth(0.55, 1.0, math.hypot(u, v)) * 0.7)
    patch(img, *RIVAL, mud, 41)
    patch(img, *PLAYER, mud, 42)
    for x0 in (RIVAL[0] - RIVAL[2] + 8, RIVAL[0] + RIVAL[2] - 8, 196, 300):
        reeds(img, x0, RIVAL[1] + 6, 12, x0, hexc("#2e3a1a"), hexc("#a49a58"), h=(10, 26))
    return img


def front_of(name):
    fr = Front()
    if name == "bosque":
        front_tufts(fr, 101, hexc("#2c4a1e"), hexc("#9cc466"), 60, h=(4, 9))
    elif name == "sabana":
        front_tufts(fr, 102, hexc("#7a5a28"), hexc("#f4dc90"), 70, h=(5, 12), lean=0.7)
    elif name == "cumbres":
        front_tufts(fr, 103, hexc("#3a4a2a"), hexc("#a4b46a"), 22, h=(3, 6))
    elif name == "glaciar":
        front_drift(fr, 104, hexc("#c8d8ea"), hexc("#f2f6fb"), depth=6)
        front_tufts(fr, 108, hexc("#c4d4e4"), hexc("#ffffff"), 14, h=(2, 4), lean=0.2)
    elif name == "desierto":
        front_drift(fr, 105, hexc("#b07a4c"), hexc("#f0c890"), depth=2.5)
        front_tufts(fr, 106, hexc("#5a4a2a"), hexc("#a89a60"), 8, h=(3, 6), lean=0.9)
    elif name == "pantano":
        front_tufts(fr, 107, hexc("#2e3a1a"), hexc("#8a9a50"), 50, h=(4, 10))
    else:
        return None
    return fr


DRAW = {"bosque": bosque, "sabana": sabana, "costa": costa, "cumbres": cumbres,
        "cueva": cueva, "glaciar": glaciar, "desierto": desierto, "pantano": pantano}


def render(job):
    name, out = job
    save_png(out / f"{name}.png", quantize(DRAW[name]()))
    fr = front_of(name)
    if fr:
        save_front(out / f"{name}_delante.png", fr)
    return name


def main():
    args = sys.argv[1:]
    out = ROOT / "data/escenarios"
    if "--out" in args:
        i = args.index("--out")
        out = Path(args[i + 1])
        del args[i:i + 2]
    out.mkdir(parents=True, exist_ok=True)
    with Pool() as pool:
        for name in pool.imap_unordered(render, [(n, out) for n in (args or SCENERIES)]):
            print(f"  {name}.png")


if __name__ == "__main__":
    main()
