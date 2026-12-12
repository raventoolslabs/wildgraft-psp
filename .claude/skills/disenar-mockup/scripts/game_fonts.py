#!/usr/bin/env python3
"""game_fonts.py — Las fuentes del juego, para los mockups.

  game_fonts.py build <carpeta>          WildGraftBig.ttf y WildGraftSmall.ttf
  game_fonts.py measure "TEXTO" [ancho]  píxeles de PSP que ocupa en cada tamaño

Las TTF calcan los píxeles y avances de src/psp/text.c: el em son las 16 filas de
la celda y la caja de línea empieza en la `y` que recibe wg_text_draw. A 2x:
font-size y line-height de 32px (64px para el tamaño doble).
Los iconos de botón (códigos 1-7) van en U+E001..U+E007 de la pequeña.
Solo biblioteca estándar.
"""
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PX = 64              # unidades por píxel
EM = 16 * PX
ICON_BASE = 0xE000


def load(name):
    """Celda de cada carácter como 16 listas de 16 booleanos."""
    raw = (ROOT / "assets" / name).read_bytes()
    return [[[raw[(((c >> 4) * 16 + y) * 256 + (c & 15) * 16 + x) * 4 + 3] for x in range(16)]
             for y in range(16)] for c in range(128)]


def big_widths():
    src = (ROOT / "src/psp/text.c").read_text(encoding="utf-8")
    body = re.search(r"s_fontwidth\[128\]\s*=\s*\{(.*?)\}", src, re.S).group(1)
    widths = [int(n) for n in re.findall(r"\d+", body)]
    if len(widths) != 128:
        sys.exit("ERROR: no se pudo leer s_fontwidth de src/psp/text.c")
    return widths


def small_widths(cells):
    widths = [max([x + 1 for row in cell for x, a in enumerate(row) if a], default=0) + 1 for cell in cells]
    widths[ord(" ")] = 4
    return widths


def text_width(widths, text):
    return sum(widths[ord(ch)] if ord(ch) < 128 else widths[0] for ch in text)


def outline(cell, shift, threshold, ascent):
    """Un rectángulo (horario) por tramo horizontal de píxeles encendidos."""
    rects = []
    for y, row in enumerate(cell):
        x = 0
        while x < 16:
            start = x
            while x < 16 and row[x] > threshold:
                x += 1
            if x > start:
                top, bottom = (ascent - y) * PX, (ascent - y - 1) * PX
                rects.append(((start - shift) * PX, bottom, (x - shift) * PX, top))
            x += 1
    return rects


def glyph_data(rects):
    if not rects:
        return b""
    box = (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects))
    points = [p for x0, y0, x1, y1 in rects for p in ((x0, y0), (x0, y1), (x1, y1), (x1, y0))]
    out = struct.pack(">hhhhh", len(rects), *box)
    out += struct.pack(f">{len(rects)}H", *(i * 4 + 3 for i in range(len(rects)))) + struct.pack(">H", 0)
    out += b"\x01" * len(points)
    for axis in (0, 1):
        prev = 0
        for p in points:
            out += struct.pack(">h", p[axis] - prev)
            prev = p[axis]
    return out + b"\0" * (-len(out) % 4)


def write_ttf(path, family, glyphs, ascent):
    """`glyphs`: lista de (código Unicode o None, avance en px, rectángulos)."""
    glyf, loca, hmtx = b"", [0], b""
    for _, advance, rects in glyphs:
        glyf += glyph_data(rects)
        loca.append(len(glyf))
        hmtx += struct.pack(">Hh", advance * PX, min([r[0] for r in rects], default=0))
    n = len(glyphs)
    every = [r for g in glyphs for r in g[2]]
    box = (min(r[0] for r in every), min(r[1] for r in every), max(r[2] for r in every), max(r[3] for r in every))
    widest = max(g[1] for g in glyphs) * PX
    up, down = ascent * PX, (ascent - 16) * PX

    codes = sorted((code, i) for i, (code, _, _) in enumerate(glyphs) if code is not None)
    ends = [c for c, _ in codes] + [0xFFFF]
    deltas = [(i - c) & 0xFFFF for c, i in codes] + [1]
    segs = len(ends)
    power = segs.bit_length() - 1
    sub = struct.pack(">HHHH", segs * 2, 2 << power, power, segs * 2 - (2 << power))
    sub += struct.pack(f">{segs}H", *ends) + b"\0\0" + struct.pack(f">{segs}H", *ends)
    sub += struct.pack(f">{segs}H", *deltas) + b"\0\0" * segs
    cmap = struct.pack(">HHHHL", 0, 1, 3, 1, 12) + struct.pack(">HHH", 4, len(sub) + 6, 0) + sub

    records, strings = b"", b""
    names = [(1, family), (2, "Regular"), (4, family), (6, family.replace(" ", ""))]
    for name_id, value in names:
        data = value.encode("utf-16-be")
        records += struct.pack(">HHHHHH", 3, 1, 0x409, name_id, len(data), len(strings))
        strings += data
    first, last = codes[0][0], codes[-1][0]
    tables = {
        "OS/2": struct.pack(">HhHHHhhhhhhhhhhh10sLLLL4sHHHhhhHHLLhhHHH", 4, 8 * PX, 400, 5, 0,
                            *([0] * 10), 0, b"\0" * 10, 1, 0, 0, 0, b"WGFT", 0x40, first, last,
                            up, down, 0, up, -down, 1, 0, 5 * PX, 9 * PX, 0, 32, 0),
        "cmap": cmap,
        "glyf": glyf,
        "head": struct.pack(">LLLLHHQQhhhhHHhhh", 0x10000, 0x10000, 0, 0x5F0F3CF5, 3, EM, 0, 0,
                            *box, 0, 8, 2, 1, 0),
        "hhea": struct.pack(">LhhhHhhhhhh8xhH", 0x10000, up, down, 0, widest, box[0], 0, box[2], 1, 0, 0, 0, n),
        "hmtx": hmtx,
        "loca": struct.pack(f">{n + 1}L", *loca),
        "maxp": struct.pack(">LHHHHHHHHHHHHHH", 0x10000, n, max(len(g[2]) for g in glyphs) * 4,
                            max(len(g[2]) for g in glyphs), 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0),
        "name": struct.pack(">HHH", 0, len(names), 6 + len(records)) + records + strings,
        "post": struct.pack(">LLhhLLLLL", 0x30000, 0, 0, 0, 0, 0, 0, 0, 0),
    }

    def checksum(data):
        data += b"\0" * (-len(data) % 4)
        return sum(struct.unpack(f">{len(data) // 4}L", data)) & 0xFFFFFFFF

    power = len(tables).bit_length() - 1
    head = struct.pack(">LHHHH", 0x10000, len(tables), 16 << power, power, len(tables) * 16 - (16 << power))
    offset, body, directory, head_at = 12 + 16 * len(tables), b"", b"", 0
    for tag in sorted(tables):
        data = tables[tag]
        if tag == "head":
            head_at = offset + len(body)
        directory += tag.encode() + struct.pack(">LLL", checksum(data), offset + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    font = bytearray(head + directory + body)
    struct.pack_into(">L", font, head_at + 8, (0xB1B0AFBA - checksum(bytes(font))) & 0xFFFFFFFF)
    path.write_bytes(font)
    print(f"  {path}: {n} glifos, {len(font)} B")


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    cells, widths = load("font.raw"), big_widths()
    # La grande va centrada en su celda (text.c, draw_str) y lleva suavizado: se umbraliza.
    glyphs = [(None, widths[0], outline(cells[0], (16 - widths[0]) // 2, 100, 12))]
    glyphs += [(c, widths[c], outline(cells[c], (16 - widths[c]) // 2, 100, 12)) for c in range(32, 127)]
    write_ttf(folder / "WildGraftBig.ttf", "WildGraft Big", glyphs, 12)

    cells = load("font_small.raw")
    widths = small_widths(cells)
    glyphs = [(None, widths[0], outline(cells[0], 0, 0, 9))]
    glyphs += [(c, widths[c], outline(cells[c], 0, 0, 9)) for c in range(32, 127)]
    glyphs += [(ICON_BASE + c, widths[c], outline(cells[c], 0, 0, 9)) for c in range(1, 8)]
    write_ttf(folder / "WildGraftSmall.ttf", "WildGraft Small", glyphs, 9)


def measure(text, limit):
    if not text.isascii():
        print("AVISO: la fuente es ASCII; quita tildes, eñes y ¡¿")
    big, small = big_widths(), small_widths(load("font_small.raw"))
    for label, w in (("pequeña", text_width(small, text)), ("grande x1", text_width(big, text)),
                     ("grande x2", 2 * text_width(big, text))):
        fits = "" if limit is None else ("  cabe" if w <= limit else f"  SE SALE por {w - limit}")
        print(f"  {label:10} {w:4} px{fits}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "build":
        build(Path(args[1]))
    elif len(args) in (2, 3) and args[0] == "measure":
        measure(args[1], int(args[2]) if len(args) == 3 else None)
    else:
        sys.exit(__doc__)
