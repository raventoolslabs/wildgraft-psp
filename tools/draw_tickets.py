#!/usr/bin/env python3
"""draw_tickets.py — Dibuja la entrada y la taquilla de la Reserva Norte a partir de su rejilla.

  data/niveles/{entrada,taquilla}_norte.txt -> data/niveles/{entrada,taquilla}_norte.png (480x288)

Uso: python3 tools/draw_tickets.py   (después, build_level.py)
"""
from draw_levels import GRASS, INK, LEAF, LEVELS, PATH, S, WOOD, Canvas, noise, read_grid, shadow, tone


def room(cv, wall, trim, side, line):
    """Suelo y paredes de un interior de 9 filas."""
    for y in range(cv.h):
        for x in range(cv.w):                               # suelo de tablas
            v = 0.55 + (noise(x, y, 18, 60) - 0.5) * 0.6
            c = tone(["#8a6238", "#9c7144", "#b08250", "#c0925e"], v + (0.14 if (y // 16) & 1 else 0), x, y)
            if y % 16 == 0: c = "#5e3f24"
            elif (x + (y // 16) * 53) % 96 == 0: c = "#6b4a2a"
            cv.set(x, y, c)
    for y in range(2 * S):
        for x in range(cv.w):
            cv.set(x, y, tone(wall, 0.9 - y / 90, x, y))
    cv.rect(0, 0, cv.w, 10, side); cv.rect(0, 10, cv.w, 1, INK)
    cv.rect(0, 50, cv.w, 12, trim); cv.rect(0, 50, cv.w, 1, INK); cv.rect(0, 63, cv.w, 1, INK)
    shadow(cv, 0, 64, cv.w, 6)
    for y in range(2 * S, cv.h):
        for x in list(range(0, 20)) + list(range(cv.w - 20, cv.w)):
            cv.set(x, y, side)
        cv.set(19, y, INK); cv.set(cv.w - 20, y, INK); cv.rect(17, y, 2, 1, line); cv.rect(cv.w - 19, y, 2, 1, line)
    cv.rect(0, 8 * S, cv.w, S, side); cv.rect(0, 8 * S, cv.w, 1, INK); cv.rect(0, 8 * S + 1, cv.w, 2, line)


def board(cv, x, y, w, h, ground):
    cv.rect(x, y, w, h, ground); cv.frame(x, y, w, h, INK); cv.frame(x + 1, y + 1, w - 2, h - 2, WOOD[4])


def window(cv, x0):
    """Ventana al bosque."""
    cv.rect(x0, 15, 46, 30, "#a8dcea")
    for k in range(5):
        cx = x0 + 4 + k * 10
        cv.shape(max(x0, cx - 8), 24, min(x0 + 46, cx + 9), 45, lambda a, b: abs(a - cx) < (b - 22) * 0.45, lambda a, b: 0.9 - (b - 24) / 24, LEAF, None)
    cv.rect(x0 + 22, 15, 2, 30, "#f4ead2"); cv.frame(x0 - 1, 14, 48, 32, INK); cv.frame(x0 - 3, 12, 52, 36, "#f4ead2"); cv.frame(x0 - 4, 11, 54, 38, INK)


def counter(cv, tx):
    """Mostrador en U de 5 casillas. Devuelve su esquina."""
    x, y, w = tx * S, 3 * S, 5 * S
    for sx in (x, x + w - 20):
        cv.rect(sx, 2 * S + 4, 20, S, WOOD[3]); cv.frame(sx, 2 * S + 4, 20, S, INK)
    shadow(cv, x + 2, y + 29, w, 5)
    cv.rect(x, y + 2, w, 28, WOOD[2]); cv.rect(x, y + 2, w, 10, WOOD[4]); cv.frame(x, y + 2, w, 28, INK); cv.rect(x, y + 12, w, 1, INK)
    for k in range(5):
        cv.frame(x + 5 + k * 31, y + 15, 26, 12, WOOD[0]); cv.rect(x + 6 + k * 31, y + 16, 24, 1, WOOD[3])
    return x, y


def bench(cv, tx):
    x, y = tx * S, 7 * S
    shadow(cv, x + 3, y + 24, 60, 5)
    cv.rect(x + 2, y + 6, 60, 12, WOOD[4]); cv.rect(x + 2, y + 11, 60, 1, WOOD[2]); cv.frame(x + 2, y + 6, 60, 12, INK)
    for lx in (x + 7, x + 52): cv.rect(lx, y + 18, 5, 7, WOOD[1]); cv.frame(lx, y + 18, 5, 8, INK)


def draw_tickets():
    rows = read_grid("taquilla_norte")
    cv = Canvas(len(rows[0]) * S, len(rows) * S)
    room(cv, ["#c8b88e", "#dccfa6", "#eee4c2"], WOOD[2], "#2c4a30", "#5a8a52")
    for x in range(0, cv.w, 32):
        cv.rect(x, 11, 1, 39, "#b8a67a")
    board(cv, 166, 13, 148, 24, "#2c4a30")         # rótulo con árboles
    for k in range(9):
        cx = 180 + k * 15
        cv.shape(cx - 6, 16, cx + 7, 31, lambda a, b: abs(a - cx) < (b - 15) * 0.42, lambda a, b: 1 - (b - 16) / 18, LEAF, None)
        cv.rect(cx - 1, 31, 2, 3, WOOD[3])
    for x0 in (34, 400): window(cv, x0)
    board(cv, 98, 14, 52, 32, "#f4ead2")           # mapa de la reserva
    cv.rect(102, 18, 44, 24, GRASS[2]); cv.rect(138, 18, 8, 24, "#3a7ab4"); cv.rect(112, 29, 16, 5, "#4c90c4")
    for a, b, w, h in ((104, 38, 30, 2), (132, 30, 2, 10), (106, 26, 28, 2), (106, 20, 2, 8), (106, 20, 24, 2)):
        cv.rect(a, b, w, h, "#e4cf9c")
    cv.rect(104, 19, 3, 3, "#d23a2a")
    board(cv, 330, 14, 52, 32, "#f4ead2")          # tarifas
    for k in range(4):
        cv.rect(335, 19 + k * 6, (26, 20, 28, 17)[k], 2, "#5c4a32"); cv.rect(370, 19 + k * 6, 7, 2, "#d8664a")
    x, y = counter(cv, 5)
    cv.rect(x + 14, y - 8, 22, 16, "#34464c"); cv.rect(x + 16, y - 6, 18, 10, "#0c2c34"); cv.frame(x + 13, y - 9, 24, 18, INK)     # caja
    for k in range(3): cv.rect(x + 18, y - 4 + k * 3, (12, 8, 14)[k], 1, "#c8f03c")
    for k in range(4):                                      # tacos de entradas
        cv.rect(x + 112 + k * 9, y + 3 - (k & 1), 7, 6, ("#ff9e45", "#5fd4c4", "#c8f03c", "#f4ead2")[k]); cv.frame(x + 111 + k * 9, y + 2 - (k & 1), 9, 8, INK)
    cv.rect(x + 72, y + 3, 16, 6, "#f4c84a"); cv.frame(x + 71, y + 2, 18, 8, INK)
    # Puerta a la reserva (este) y torno a la zona siguiente (oeste), fila 5
    ry = 5 * S
    for yy in range(ry, ry + S):
        for xx in range(cv.w - 20, cv.w): cv.set(xx, yy, tone(PATH, noise(xx, yy, 9, 5), xx, yy))
        for xx in range(0, 20): cv.set(xx, yy, tone(PATH, noise(xx, yy, 9, 6), xx, yy))
    for x0 in (0, cv.w - 20):
        cv.rect(x0, ry - 4, 20, 4, WOOD[3]); cv.frame(x0, ry - 5, 20, 5, INK); cv.rect(x0, ry + S, 20, 4, WOOD[3]); cv.frame(x0, ry + S, 20, 5, INK)
    cv.rect(14 * S - 24, ry + 5, 18, 22, "#4f7a3c"); cv.frame(14 * S - 24, ry + 5, 18, 22, INK); cv.frame(14 * S - 22, ry + 7, 14, 18, "#96c878")
    for k in range(3):                                      # barras del torno, cerradas
        cv.rect(2, ry + 5 + k * 9, 22, 4, "#bccfd0"); cv.frame(1, ry + 4 + k * 9, 24, 6, INK)
    cv.rect(22, ry - 6, 9, 42, "#5c7278"); cv.frame(21, ry - 7, 11, 44, INK); cv.rect(24, ry - 2, 5, 5, "#d23a2a")
    for tx in (2, 11): bench(cv, tx)
    cv.save(LEVELS / "taquilla_norte.png")


def draw_entrance():
    rows = read_grid("entrada_norte")
    cv = Canvas(len(rows[0]) * S, len(rows) * S)
    room(cv, ["#c8b88e", "#dccfa6", "#eee4c2"], WOOD[2], "#2c4a30", "#5a8a52")
    for x in range(0, cv.w, 32): cv.rect(x, 11, 1, 39, "#b8a67a")
    # Mapa grande de la reserva, con los mismos caminos que el nivel
    board(cv, 78, 13, 84, 36, "#f4ead2")
    cv.rect(82, 17, 76, 28, GRASS[2]); cv.rect(149, 17, 9, 28, "#3a7ab4"); cv.rect(101, 30, 18, 4, "#4c90c4")
    for a, b, c, e in ((86, 41, 60, 3), (143, 35, 3, 9), (88, 35, 58, 3), (88, 27, 3, 11), (88, 27, 58, 3), (143, 20, 3, 10), (84, 20, 62, 3)): cv.rect(a, b, c, e, "#e4cf9c")
    cv.rect(86, 42, 3, 3, "#d23a2a")
    for x0 in (34, 206):                                    # carteles de especies: huella y hoja
        board(cv, x0, 14, 34, 32, "#f4ead2")
    for a, b, w, h in ((46, 30, 10, 8), (43, 24, 4, 5), (48, 21, 4, 5), (54, 24, 4, 5)): cv.rect(a, b, w, h, "#5c4a32")
    cv.shape(212, 18, 236, 42, lambda a, b: abs((a - 224) + (b - 30) * .5) + abs(b - 30) * .45 < 9, lambda a, b: 1 - (b - 18) / 28, LEAF, "#17402a")
    cv.line(219, 39, 228, 21, LEAF[0])
    for x0 in (262, 414): window(cv, x0)
    # Puerta norte, abierta a la reserva
    x, y = 11 * S, 0
    cv.rect(x - 6, 8, 44, 57, WOOD[3]); cv.frame(x - 7, 7, 46, 58, INK); cv.rect(x - 5, 9, 42, 1, WOOD[4])
    cv.rect(x - 1, 19, 34, 45, INK)
    for yy in range(20, 64):
        for xx in range(x, x + S):
            if yy < 40: cv.set(xx, yy, tone(LEAF, 0.35 + noise(xx, yy, 6, 8) * .5, xx, yy))
            else: cv.set(xx, yy, tone(PATH, noise(xx, yy, 9, 5), xx, yy))
    for k in range(3):
        cx = x + 5 + k * 11
        cv.shape(x, 22, x + S, 43, lambda a, b: ((a - cx) / 7) ** 2 + ((b - 34) / 8) ** 2 < 1, lambda a, b: 1 - (b - 24) / 22, LEAF, "#17402a")
    for yy in range(38, 64):
        for xx in range(x + 8, x + 24): cv.set(xx, yy, tone(PATH, .3 + noise(xx, yy, 9, 5) * .7, xx, yy))
    cv.rect(x + 6, 10, 20, 7, "#2c4a30"); cv.frame(x + 5, 9, 22, 9, INK)
    cv.line(x + 12, 14, x + 16, 11, "#c8f03c"); cv.line(x + 16, 11, x + 20, 14, "#c8f03c")
    cv.rect(x + 5, 2 * S + 4, 22, 16, "#4f7a3c"); cv.frame(x + 5, 2 * S + 4, 22, 16, INK); cv.frame(x + 7, 2 * S + 6, 18, 12, "#96c878")
    x, y = counter(cv, 2)
    cv.rect(x + 25, y + 1, 18, 9, "#f4ead2"); cv.frame(x + 24, y, 20, 11, INK); cv.rect(x + 33, y + 1, 1, 9, "#b8a67a")     # libro de visitas
    for k in range(3): cv.rect(x + 27, y + 3 + k * 2, 5, 1, "#5c4a32"); cv.rect(x + 36, y + 3 + k * 2, 5, 1, "#5c4a32")
    for k in range(3):                                      # folletos
        cv.rect(x + 112 + k * 9, y + 3, 7, 7, ("#5ad6a0", "#f4c84a", "#5fd4c4")[k]); cv.frame(x + 111 + k * 9, y + 2, 9, 9, INK); cv.rect(x + 113 + k * 9, y + 5, 5, 1, "#f4ead2")
    cv.rect(x + 144, y + 4, 8, 4, "#f4c84a"); cv.rect(x + 146, y + 1, 4, 4, "#f4c84a"); cv.frame(x + 143, y + 4, 10, 5, INK)      # timbre
    # Puerta sur, al pueblo
    x = 7 * S
    for yy in range(8 * S, 9 * S):
        for xx in range(x, x + S): cv.set(xx, yy, tone(PATH, .3 + noise(xx, yy, 9, 6) * .7, xx, yy))
    cv.rect(x - 4, 8 * S, 4, S, WOOD[3]); cv.frame(x - 5, 8 * S, 6, S, INK); cv.rect(x + S, 8 * S, 4, S, WOOD[3]); cv.frame(x + S - 1, 8 * S, 6, S, INK)
    cv.rect(x + 3, 8 * S - 19, 26, 16, "#4f7a3c"); cv.frame(x + 3, 8 * S - 19, 26, 16, INK); cv.frame(x + 5, 8 * S - 17, 22, 12, "#96c878")
    for tx in (2, 11): bench(cv, tx)
    cv.save(LEVELS / "entrada_norte.png")


if __name__ == "__main__":
    draw_entrance()
    draw_tickets()
