#!/usr/bin/env python3
"""draw_doctors.py — Los 10 doctores de El Telar (5 diseños x 2 variantes) y el personal de la reserva.

Cuerpo: la bata del Dr. Nakayama. Cara de frente: la de Gina o Brian. Cráneo, perfil y
pelo se dibujan aquí: los sprites de base llevan gorro y no tienen cabeza debajo.

  data/sprites/doctor<n>_<dir>_0.png, {taquillera,guia}_<dir>_0.png

Uso: python3 tools/draw_doctors.py   (después, build_level.py)
"""
import colorsys

from build_level import fill_soles, shrink
from draw_levels import mix
from draw_npcs import SPRITES, read, recolor, rgb, shade, write

LINE, NECK = (18, 16, 20), 21
CHESTNUT, BLOND = ("#4a2010", "#8a4a24", "#c47c44"), ("#7a5014", "#c8942c", "#f0cc6c")
BLACK, RED = ("#14101a", "#30283a", "#5a5068"), ("#5a1c10", "#a8401c", "#e0743c")
BROWN, GREY = ("#2a1810", "#553420", "#8a5c3c"), ("#5c6068", "#9aa0a8", "#d8dce0")
PALE, TAN, OLIVE, DARK = (("#b0704a", "#e8ae84", "#fcd4ac"), ("#9a5c38", "#d09060", "#ecb888"),
                          ("#8a5230", "#b87c50", "#d8a070"), ("#5a3420", "#8a5232", "#b07850"))
# Uno por doctor, en orden de combate: diseño, pelo, piel.
DOCTORS = [("ponytail", CHESTNUT, PALE), ("spiky", BLOND, PALE), ("bob", BLACK, OLIVE), ("crop", BLACK, DARK), ("bun", RED, PALE),
           ("ponytail", BLOND, TAN), ("bob", RED, PALE), ("spiky", BROWN, OLIVE), ("bun", GREY, DARK), ("crop", GREY, TAN)]
WOMEN = ("ponytail", "bob", "bun")


def small(w, h, px):
    """{(x, y): rgb} a 50 px de alto."""
    w2, img = shrink(*fill_soles(w, h, bytes(v for p in px for v in p)), 50)
    return {(i % w2, i // w2): p for i, p in enumerate(img) if p}


def tones(ramp):
    return [rgb(ramp[0]), mix(ramp[0], ramp[1], 0.55), rgb(ramp[1]), mix(ramp[1], ramp[2], 0.65)]


def lock(x, period, amp):
    return amp * (x % period) / (period - 1)


def outline(fig, seal=True):
    for x, y in list(fig):
        for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if (x + i, y + j) not in fig and y + j >= 0: fig.setdefault((x + i, y + j), LINE)
    return fig


def skull(cx, rx, top):
    return {(x, y) for y in range(top, 16) for x in range(-2, 26) if abs((x - cx) / rx) ** 2.3 + abs((min(y, 11) - 11) / (11.5 - top)) ** 2.2 <= 1}


def shine(x, y, cx, rx):
    return ((x - cx + 2.5) / (rx * 0.6)) ** 2 + ((y - 6.2) / 2.6) ** 2 < 1


def side(style, hair, face):
    """Cabeza de perfil mirando a la izquierda; la cara empieza en x = 1 y el cuello está en x = 10."""
    h, f = tones(hair), tones(face)
    cx, rx, top = 10.5, 9.6, 3 if style == "bun" else 2
    front = {14: 1, 15: 1, 16: 0, 17: 0, 18: 1, 19: 2, 20: 2, 21: 2, 22: 3, 23: 5}
    back = {14: 19, 15: 19, 16: 18, 17: 18, 18: 17, 19: 15, 20: 13, 21: 12, 22: 10, 23: 8}
    head = {p for p in skull(cx, rx, top) if p[1] < 14}
    head |= {(x, y) for y in front for x in range(front[y], back[y] + 1)}
    neck = {(x, y) for y in range(19, 26) for x in range(8, 14)}
    out = {p: f[1] for p in neck}
    for x, y in head: out[x, y] = f[1] if y >= 22 or x - y > -6 and y > 18 else f[3] if x < 8 and 13 < y < 20 else f[2]
    outline(out)
    for x, y in ((11, 14), (12, 14), (11, 15), (12, 15), (13, 15), (11, 16), (12, 16), (12, 17)): out[x, y] = f[2]      # oreja
    for x, y in ((11, 13), (12, 13), (13, 14), (14, 15), (14, 16), (13, 17), (12, 18), (12, 15), (12, 16)): out[x, y] = f[0]
    brow = h[0] if hair is not GREY else h[1]
    for x in range(2, 6): out[x, 12 if x > 3 or style in WOMEN else 13] = brow
    for y in (14, 15, 16, 17):                              # ojo
        out[3, y] = LINE if y == 14 else (44, 62, 84); out[4, y] = LINE if y == 14 else (238, 242, 244)
    out[2, 14] = LINE; out[5, 14] = LINE
    if style in WOMEN: out[5, 13] = LINE
    for x in (2, 3): out[x, 20] = f[0]

    def hairline(x):
        if style == "bob": return (11 + lock(x + 1, 3, 1.6)) if x < 7 else 22 - (x < 9) - (x > 17)
        if x >= 14: return {"spiky": 17 - (x > 17), "crop": 17 - (x > 17)}.get(style, 16)
        if x >= 11: return 12
        if x >= 9: return {"spiky": 16, "crop": 16}.get(style, 14.5 if style == "bun" else 17)
        return {"ponytail": 8 + max(0, x - 2) * 0.75, "bun": 7 + max(0, x - 1) * 0.6,
                "spiky": 8.4 + lock(x + 2, 4, 3.2), "crop": 7.5 + (x > 6) * 1.5}[style]
    mane = {(x, y) for x, y in skull(cx, rx, top) | head if y <= hairline(x)}
    if style == "bob": mane |= {(x, y) for y in range(11, 23) for x in range(9, 21 - (y > 20)) if y <= hairline(x)}
    if style == "spiky": mane |= {(x, y) for x0, y0 in ((4, 1), (8, 0), (12, 0), (16, 2), (19, 6)) for i in range(4) for y in range(y0 + i // 2, 8) for x in (x0 + i,) if x < 21}
    tint = {}
    for x, y in mane:
        t = 3 if shine(x, y, cx, rx) else 1 if x > 16 or (y > 14 and x > 12) or (x < 9 and hairline(x) - y < 1 and style != "crop") else 2
        if style == "bob" and x in (12, 16) and y > 9: t = 0
        if style == "crop" and t == 3 and (x + y) % 2: t = 2
        if style in ("ponytail", "bun") and abs((y - 5) - (x - 10) * 0.1) < 0.5 and x > 12: t = 1
        tint[x, y] = h[t]
    if style == "ponytail":                                 # nace en la nuca alta y cae
        width = [2, 3, 4, 4, 4, 4, 4, 3, 3, 3, 2, 2, 1]
        for k, w in enumerate(width):
            x0 = 20 + (1 if 0 < k < 8 else 0)
            for i in range(w): tint[x0 + i, 9 + k] = h[3 if i == 1 and 1 < k < 6 else 0 if i == w - 1 else 2 if k < 9 else 1]
        for y in (8, 9, 10): tint[19, y] = rgb("#c8f03c")
    if style == "bun":
        for y in range(0, 9):
            for x in range(13, 23):
                d = ((x - 18) / 3.7) ** 2 + ((y - 4) / 3.8) ** 2
                if d <= 1: tint[x, y] = h[3 if (x - 17) ** 2 + (y - 2.5) ** 2 < 2.5 else 0 if d > 0.72 and x < 18 else 2 if d < 0.7 else 1]
    for p in list(out):                                     # el contorno de la cara no corta el pelo
        if p in tint: del out[p]
    new = outline(dict(tint))
    for p, c in new.items():
        if p in tint or p not in out: out[p] = c
    for (x, y), c in tint.items():                          # sombra del pelo sobre la frente
        if x < 8 and (x, y + 1) in out and (x, y + 1) not in tint and out[x, y + 1] in (f[2], f[3]): out[x, y + 1] = f[1]
    if style == "bun":                                      # gafas
        for x, y in [(x, y) for x in range(1, 7) for y in (13, 18)] + [(x, y) for x in (1, 6) for y in range(13, 19)] + [(x, 14) for x in range(7, 11)]:
            out[x, y] = (58, 40, 70)
    return out, 10.5


def front(style, hair, face):
    """Cara de Gina o Brian con el cráneo y el pelo nuevos."""
    h, f = tones(hair), tones(face)
    woman = style in WOMEN
    raw = read(SPRITES / f"{'gina' if woman else 'brian'}_down_0.png")
    src = small(*raw)
    brim = 13 if woman else 14
    keep = {p: c for p, c in src.items() if brim < p[1] <= NECK + 3}
    xs = [x for x, y in keep if y in (17, 18)]
    x0, x1 = min(xs), max(xs); cx, rx = (x0 + x1) / 2, (x1 - x0) / 2 + 0.6
    top = 3 if style == "bun" else 2
    out = {}
    for (x, y), c in keep.items():
        hue, sat, val = colorsys.rgb_to_hsv(*(k / 255 for k in c))
        edge = abs(x - cx) > rx * 0.62
        if 0.01 < hue < 0.13 and 0.2 < sat < 0.78 and val > 0.55: c = shade(face, (val - 0.45) / 0.5)
        elif 0.17 < val < 0.6 and sat > 0.2 and (hue < 0.13 or hue > 0.9): c = h[1] if edge else shade(face, 0.1)
        out[x, y] = c
    if not woman:                                           # sin perilla
        for (x, y), c in list(out.items()):
            if y >= 22 and abs(x - cx) < 6 and max(c) < 150: out[x, y] = f[1]

    def hairline(x):
        if style in ("ponytail", "bun"):
            part = round(cx) + 3
            return min(13.5, 8 + (part - x) * 0.42 + lock(-x, 4, 1.2)) if x < part else 8 + (x - part) * 0.9
        if style == "bob": return 11.4 + lock(x, 4, 1.6)
        if style == "spiky": return 9 + lock(x + 1, 5, 3.2)
        return 9.4 + max(0, abs(x - cx) - rx + 4) * 1.2
    dome = {p for p in skull(cx, rx, top) if p[1] <= brim + 1}
    if style == "spiky": dome |= {(x + i, y) for k, x in enumerate(range(round(cx) - 7, round(cx) + 6, 4)) for i in range(3) for y in range((3, 1, 1, 2)[k] + (i == 2), 5)}
    for x, y in dome:
        if y > brim and (x, y) in out: continue
        wide = abs(x - cx) > rx * (0.76 if woman else 0.86)
        if y <= hairline(x) or wide:
            t = 3 if shine(x, y, cx, rx) else 1 if (x - cx) / rx > 0.62 or (style != "crop" and hairline(x) - y < 1 and y > 7) else 2
            if style == "crop" and t == 3 and (x + y) % 2: t = 2
            if style in ("ponytail", "bun") and x == round(cx) + 3 and y > top: t = 0
            out[x, y] = h[t]
        else:
            out[x, y] = f[1] if y - 1 <= hairline(x) else f[2]
    if style == "bun":
        for y in range(0, 5):
            for x in range(round(cx) - 4, round(cx) + 5):
                if ((x - cx) / 4) ** 2 + ((y - 3) / 3.2) ** 2 <= 1 and (y < top + 1 or (x, y) not in dome): out[x, y] = h[3 if y < 2 and x < cx else 2 if y < 3 else 0]
        for (x, y) in list(out):                            # recogido: sin mechones junto al cuello
            if y > 18 and abs(x - cx) > 7: del out[x, y]
        for lens in (round(cx - 7), round(cx + 2)):
            for x, y in [(lens + i, y) for i in range(6) for y in (15, 20)] + [(lens + i, y) for i in (0, 5) for y in range(15, 21)]:
                out[x, y] = (58, 40, 70)
        out[round(cx), 17] = out[round(cx) + 1, 17] = (58, 40, 70)
    for x, y in list(out):
        if y <= brim + 1 or (style == "bun" and y < 23):
            if out[x, y] != LINE and max(out[x, y]) > 24:
                for i, j in ((1, 0), (-1, 0), (0, -1)):
                    if y + j >= 0: out.setdefault((x + i, y + j), LINE)
    return out, cx


def rear(style, hair, face):
    h, f = tones(hair), tones(face)
    cx, rx, top = 10.5, 10, 3 if style == "bun" else 2
    out = {(x, y): f[1] for y in range(16, 26) for x in range(7, 15)}                   # nuca
    for x0 in (0, 20):                                                                   # orejas
        if style != "bob": out.update({(x0 + i, y): f[2] for i in (0, 1) for y in (15, 16, 17)})
    low = {"bob": 23, "ponytail": 18, "bun": 18}.get(style, 19)
    mane = skull(cx, rx, top) | {(x, y) for y in range(16, low + 1) for x in range(22) if abs(x - cx) <= (10 if style == "bob" else 9.6 - (y - 15) * 0.9)}
    if style == "spiky": mane |= {(x + i, y) for k, x in enumerate(range(4, 17, 4)) for i in range(3) for y in range((3, 1, 1, 2)[k] + (i == 2), 5)}
    for x, y in mane:
        if style == "bob" and y == low and x % 4 == 0: continue
        if style == "spiky" and y >= low - 1 and x % 3 == 0: continue
        t = 3 if shine(x, y, cx, rx) else 1 if x - cx > 6 or y > 14 else 2
        if style == "bob" and x in (4, 8, 13, 17) and y > 8: t = 0
        if style == "crop" and t == 3 and (x + y) % 2: t = 2
        out[x, y] = h[t]
    outline(out)
    if style == "ponytail":
        tail = {}
        for k, w in enumerate([3, 4, 5, 5, 5, 5, 5, 5, 5, 5, 4, 4, 4, 3, 3, 2, 1]):
            for i in range(w): tail[round(cx - w / 2) + i, 12 + k] = h[3 if 0 < i < 3 and 1 < k < 7 else 1 if i == w - 1 or k > 12 else 2]
        new = outline(dict(tail)); out.update(new)
        for x in range(9, 13): out[x, 11] = rgb("#c8f03c")
    if style == "bun":
        ball = {}
        for y in range(0, 10):
            for x in range(5, 17):
                d = ((x - cx) / 4.6) ** 2 + ((y - 5) / 4.3) ** 2
                if d <= 1: ball[x, y] = h[3 if (x - 9) ** 2 + (y - 3.5) ** 2 < 4 else 0 if d > 0.75 and y > 5 else 2]
        out.update(outline(dict(ball)))
    return out, cx


def flip(fig):
    m = max(x for x, y in fig)
    return {(m - x, y): c for (x, y), c in fig.items()}, m


def draw_doctors():
    for n, (style, hair, face) in enumerate(DOCTORS, 1):
        for dr in ("up", "down", "left", "right"):
            body = small(*read(SPRITES / f"nakayama_{'left' if dr == 'right' else dr}_0.png"))
            head, cx = {"up": rear, "down": front}.get(dr, side)(style, hair, face)
            collar = [x for x, y in body if y == 25]
            dx = round((min(collar) + max(collar)) / 2 - cx)
            out = {}
            for (x, y), c in body.items():                      # baja 3 px para dejar sitio a la barbilla
                if y < NECK or 43 <= y < 46: continue
                if y < 25 and (dr in ("left", "right") and not min(collar) <= x <= max(collar)): continue
                hue, sat, val = colorsys.rgb_to_hsv(*(k / 255 for k in c))
                if y < 24 and dr == "down" and 20 < max(c) < 130 and c[0] > c[2] + 12: c = rgb(face[1])
                elif 0.02 < hue < 0.12 and 0.25 < sat < 0.8 and val > 0.4: c = shade(face, (val - 0.35) / 0.65)
                out[x, y + 3 if y < 43 else y] = c
            coat = set(out)
            for (x, y), c in head.items():
                if y > 22 and (x + dx, y) in coat and not (style in ("ponytail", "bob") and dr != "down" and c != LINE and c in tones(hair)): continue
                out[x + dx, y] = c
            if dr == "right": out, _ = flip(out)
            a = min(x for x, y in out); w = max(x for x, y in out) - a + 1
            write(SPRITES / f"doctor{n}_{dr}_0.png", w, 50, [(*out[x + a, y], 255) if (x + a, y) in out else (0, 0, 0, 0) for y in range(50) for x in range(w)])


def draw_staff():
    """Mismo uniforme sobre las figuras de Gina y Brian."""
    for who, base, red in (("taquillera", "gina", ("#5a2a10", "#a0522a", "#d88a50")), ("guia", "brian", ("#3a2a1c", "#6a5038", "#987858"))):
        for dr in ("up", "down", "left", "right"):
            w, h, px = read(SPRITES / f"{base}_{dr}_0.png")
            write(SPRITES / f"{who}_{dr}_0.png", w, h, recolor(w, h, px, ("#5c3a14", "#a06a28", "#d89a4c"), ("#2c3a1c", "#54703a", "#80a05a"),
                  red, ("#4a3c28", "#7a6646", "#a08a62")))


if __name__ == "__main__":
    draw_doctors()
    draw_staff()
