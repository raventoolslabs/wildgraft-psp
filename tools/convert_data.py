#!/usr/bin/env python3
"""convert_data.py — Convierte data/*.csv en assets/data/*.bin empaquetados.

Los .bin se mapean 1:1 sobre los structs de src/core/dataset.h (little-endian,
sin relleno interno). PSP (MIPS) y PC (x86) son little-endian -> mismos bytes.

Uso:  python3 tools/convert_data.py
"""
import csv
import re
import struct
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "assets" / "data"

# --- Orden canónico (DEBE coincidir con src/core/gametypes.h y la cabecera de tipos.csv) ---
TYPE_NAMES = [
    "Marino", "Aéreo", "Subterráneo", "Glaciar", "Desértico",
    "Pantano", "Depredador", "Coraza", "Veneno", "Sigilo",
    "Velocidad", "Coloso", "Enjambre", "Ingenio", "Sensorial",
]
TYPE_IDX = {n: i for i, n in enumerate(TYPE_NAMES)}
TIPO_NINGUNO = 255

ESTADO_ORDER = [
    "Envenenado", "Envenenado grave", "Paralizado", "Congelado", "Deshidratado",
    "Confundido", "Aturdido", "Sangrado", "Atrapado", "Asustado",
]
ESTADO_IDX = {n: i for i, n in enumerate(ESTADO_ORDER)}

CATEGORIA = {"Físico": 0, "Especial": 1, "Estado": 2}
PARTE = {"Cabeza": 0, "Torso": 1, "Patas": 2, "Cola": 3, "Extra": 4}
TAMANO = {"S": 0, "M": 1, "L": 2, "XL": 3}
LOCOMOCION = {
    "2 patas": 0, "4 patas": 1, "6 patas": 2, "8 patas": 3,
    "Aletas": 4, "Sin patas": 5, "Tentáculos": 6,
}
# EXTRA solo admite estos valores; el resto de rasgos va en `rasgo` (ver CLAUDE.md).
EXTRA_VALUES = ("Alas", "Pinzas", "—")

# Magias (iguales a src/core/dataset.h) y cabecera.
MAGIC_BESTIARIO = 0x31534257
MAGIC_ATAQUES = 0x31514257
MAGIC_ESTADOS = 0x31534557
MAGIC_TIPOS = 0x31505957
MAGIC_APRENDIZAJE = 0x31504157
MAGIC_LEVEL = 0x31564C57
MAGIC_TOWN = 0x314E5457
HEADER = struct.Struct("<IHHHHI")  # magic, version, count, record_size, res0, res1
VERSION = 1
VERSION_LEVEL = 4


def tipo_id(name):
    name = name.strip()
    if name in ("", "—", "-"):
        return TIPO_NINGUNO
    if name not in TYPE_IDX:
        sys.exit(f"ERROR: tipo desconocido '{name}'")
    return TYPE_IDX[name]


def fit(name, value, size):
    """Codifica a utf-8, null-terminado, dentro de `size` bytes. Error si no cabe."""
    b = value.strip().encode("utf-8")
    if len(b) > size - 1:
        sys.exit(f"ERROR: campo '{name}' no cabe ({len(b)}+1 > {size}): {value!r}")
    return b + b"\x00" * (size - len(b))


def write_blob(path, magic, record_size, records):
    body = b"".join(records)
    assert len(body) == record_size * len(records), "tamaño de registro inconsistente"
    hdr = HEADER.pack(magic, VERSION, len(records), record_size, 0, 0)
    path.write_bytes(hdr + body)
    print(f"  {path.name}: {len(records)} registros x {record_size} B = {len(hdr)+len(body)} B")


def read_csv(name):
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def conv_tipos():
    # Lee la matriz respetando el orden de su cabecera y valida que coincide.
    with open(DATA / "tipos.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    header = [c.strip() for c in rows[0][1:] if c.strip()]
    if header != TYPE_NAMES:
        sys.exit(f"ERROR: cabecera de tipos.csv no coincide con TYPE_NAMES\n{header}\n{TYPE_NAMES}")
    matrix = bytearray()
    body_rows = [r for r in rows[1:] if r and r[0].strip()]
    if len(body_rows) != len(TYPE_NAMES):
        sys.exit(f"ERROR: tipos.csv tiene {len(body_rows)} filas, esperaba {len(TYPE_NAMES)}")
    for i, r in enumerate(body_rows):
        if r[0].strip() != TYPE_NAMES[i]:
            sys.exit(f"ERROR: fila {i} de tipos.csv es '{r[0]}', esperaba '{TYPE_NAMES[i]}'")
        for v in r[1:1 + len(TYPE_NAMES)]:
            matrix.append(int(round(float(v) * 10)))  # 0.5->5, 1.0->10, 2.0->20
    hdr = HEADER.pack(MAGIC_TIPOS, VERSION, len(TYPE_NAMES), len(TYPE_NAMES), 0, 0)
    (OUT / "tipos.bin").write_bytes(hdr + bytes(matrix))
    print(f"  tipos.bin: matriz {len(TYPE_NAMES)}x{len(TYPE_NAMES)} = {len(matrix)} B")


def conv_bestiario():
    rec = struct.Struct("<H24sBBBBBBBBBB28s20s20s")  # 104 bytes
    out, ids = [], {}
    for r in read_csv("bestiario.csv"):
        cid = int(r["id"])
        if r["extra"].strip() not in EXTRA_VALUES:
            sys.exit(f"ERROR: animal {cid} '{r['animal']}': extra '{r['extra']}' "
                     f"no es uno de {EXTRA_VALUES}; el rasgo va en la columna 'rasgo'")
        ids[r["animal"].strip()] = cid
        out.append(rec.pack(
            cid,
            fit("animal", r["animal"], 24),
            tipo_id(r["tipo1"]), tipo_id(r["tipo2"]),
            TAMANO[r["tamano"].strip()],
            LOCOMOCION[r["locomocion"].strip()],
            1 if r["cola"].strip().lower() in ("sí", "si") else 0,
            int(r["vida"]), int(r["atq"]), int(r["def"]), int(r["vel"]), int(r["esp"]),
            fit("habilidad", r["habilidad"], 28),
            fit("extra", r["extra"], 20),
            fit("rasgo", r["rasgo"], 20),
        ))
    write_blob(OUT / "bestiario.bin", MAGIC_BESTIARIO, rec.size, out)
    return ids


ESTADO_NINGUNO = 255


def status_from_effect(efecto):
    """Estado alterado (id, prob %) que aplica un ataque según su texto `efecto`.
    Solo reconoce «N% Estado», «Estado» (con o sin paréntesis) y «Atrapa al rival…»;
    el resto de efectos no aplica estado (ESTADO_NINGUNO, 0)."""
    e = efecto.strip()
    if e.startswith("Atrapa al rival"):
        return ESTADO_IDX["Atrapado"], 100
    m = re.fullmatch(r"(?:(\d+)% )?([^(]+?)(?: \(.*\))?", e)
    if m and m.group(2) in ESTADO_IDX:
        return ESTADO_IDX[m.group(2)], int(m.group(1) or 100)
    return ESTADO_NINGUNO, 0


def conv_ataques():
    rec = struct.Struct("<H24sBBBBBBBBB57s")  # 92 bytes
    out, ids = [], {}
    for r in read_csv("ataques.csv"):
        aid = int(r["id"])
        ids[r["ataque"].strip()] = aid
        out.append(rec.pack(
            aid,
            fit("ataque", r["ataque"], 24),
            tipo_id(r["tipo"]), CATEGORIA[r["categoria"].strip()], PARTE[r["parte"].strip()],
            int(r["potencia"]),
            0 if r["precision"].strip() in ("", "—", "-") else int(r["precision"]),
            int(r["pp"]), int(r["nivel_min"]),
            *status_from_effect(r["efecto"]),
            fit("efecto", r["efecto"], 57),
        ))
    write_blob(OUT / "ataques.bin", MAGIC_ATAQUES, rec.size, out)
    return ids


def conv_estados():
    rec = struct.Struct("<BB22s40s96s")  # 160 bytes
    out = []
    for r in read_csv("estados.csv"):
        name = r["estado"].strip()
        if name not in ESTADO_IDX:
            sys.exit(f"ERROR: estado desconocido '{name}'")
        out.append(rec.pack(
            ESTADO_IDX[name], tipo_id(r["inmune"]),
            fit("estado", name, 22),
            fit("duracion", r["duracion"], 40),
            fit("efecto", r["efecto"], 96),
        ))
    write_blob(OUT / "estados.bin", MAGIC_ESTADOS, rec.size, out)


def conv_aprendizaje(animal_ids, ataque_ids):
    rec = struct.Struct("<HHBB")  # 6 bytes
    out, missing = [], 0
    for r in read_csv("aprendizaje.csv"):
        animal = r["animal"].strip()
        ataque = r["ataque"].strip()
        if animal not in animal_ids:
            sys.exit(f"ERROR: aprendizaje referencia animal inexistente '{animal}'")
        aid = ataque_ids.get(ataque, 0xFFFF)
        if aid == 0xFFFF:
            missing += 1
        out.append(rec.pack(animal_ids[animal], aid, int(r["nivel"]), 0))
    write_blob(OUT / "aprendizaje.bin", MAGIC_APRENDIZAJE, rec.size, out)
    if missing:
        print(f"  aviso: {missing} ataques de aprendizaje sin id en ataques.csv (-> 0xFFFF)")


def check_learnset_parts():
    """Error si un animal aprende un ataque de una parte que no tiene (Cola o Extra)."""
    animals = {r["animal"].strip(): r for r in read_csv("bestiario.csv")}
    parts = {r["ataque"].strip(): r["parte"].strip() for r in read_csv("ataques.csv")}
    errors = []
    for r in read_csv("aprendizaje.csv"):
        a = animals.get(r["animal"].strip())
        part = parts.get(r["ataque"].strip())
        if not a or not part:
            continue
        if part == "Cola" and a["cola"].strip().lower() not in ("sí", "si"):
            errors.append(f"{a['animal']} aprende '{r['ataque']}' (Cola) y no tiene cola")
        if part == "Extra" and a["extra"].strip() == "—":
            errors.append(f"{a['animal']} aprende '{r['ataque']}' (Extra) y no tiene extra")
    if errors:
        sys.exit("ERROR en aprendizaje.csv:\n  " + "\n  ".join(errors))


LEVELS = ["reserva_norte", "isla_coral", "telar_coral", "taquilla_norte", "entrada_norte"]
# Escenarios del combate, en el orden de SCENERY_* (src/core/level_map.h); los dibuja draw_sceneries.py.
SCENERIES = ["bosque", "sabana", "costa", "cumbres", "cueva", "glaciar", "desierto", "pantano"]
TOWN_MAPS = ["isla_coral", "telar_coral", "taquilla_norte", "entrada_norte"]    # orden de ZONE_* (src/core/town.h)
NPC_SPRITES = ["nakayama", "lia", "pescador", "guarda", "taquillera", "guia"]   # orden de NPC_* y de assets/npcs.raw
RIVAL = "rival"                                     # NPC_RIVAL: se dibuja con el otro protagonista
DOCTOR_SPRITES = [f"doctor{n}" for n in range(1, 11)]      # columnas de assets/doctors.raw
# Los que hablan sin ser personajes: TOWN_SPEAKER_*.
SPEAKERS = {"telar": 0xFF, "torno": 0xFE, "capsula": 0xFD}
# Diálogos que lanza el juego, en el orden de TOWN_DLG_*; el resto los citan los personajes.
TOWN_EVENTS = ["llegada", "salida", "bienvenida", "despedida", "reposo", "capsula", "despertar", "torno",
               "reto", "revancha", "vencido"]
DIALOG_W, DIALOG_LINES = 446, 2                     # hueco del texto en dialog_box_draw
DIRECTIONS = {"up": 0, "down": 1, "left": 2, "right": 3}
LEVEL_SYMBOLS = "TPWRBOMHDES.fg:s="
LEVEL_FLOOR = ".fg:s="


def read_level(name):
    """(datos de cabecera, filas de la rejilla) de data/niveles/<name>.txt."""
    info, rows = {}, []
    for line in (DATA / "niveles" / f"{name}.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        key, _, rest = line.partition(" ")
        if rest:
            info[key] = rest
        else:
            rows.append(line)
    w, h = len(rows[0]), len(rows)
    if any(len(r) != w for r in rows) or set("".join(rows)) - set(LEVEL_SYMBOLS):
        sys.exit(f"ERROR: rejilla de {name}.txt con filas desiguales o símbolos desconocidos")
    return info, rows


def conv_level(name):
    """Nivel: cabecera + LevelInfo + rejilla (a múltiplo de 4) + rivales en orden.
    Structs en src/core/level_map.h."""
    info, rows = read_level(name)
    w, h = len(rows[0]), len(rows)
    sx, sy, sdir = info["inicio"].split()
    sx, sy = int(sx), int(sy)
    if rows[sy][sx] not in LEVEL_FLOOR:
        sys.exit(f"ERROR: el inicio de {name} no está sobre suelo")

    rec = struct.Struct("<8B28s80s")  # 116 bytes
    num_animals = len(read_csv("bestiario.csv"))
    rivals, taken, required = [], {(sx, sy)}, 0
    has_rivals = (DATA / "niveles" / f"{name}_rivales.csv").exists()
    for i, r in enumerate(read_csv(f"niveles/{name}_rivales.csv") if has_rivals else []):
        x, y = int(r["x"]), int(r["y"])
        if int(r["orden"]) != i + 1:
            sys.exit(f"ERROR: {name}: rival {r['orden']} fuera de orden")
        if not (0 <= x < w and 0 <= y < h) or rows[y][x] not in LEVEL_FLOOR or (x, y) in taken:
            sys.exit(f"ERROR: {name}: rival {i + 1} en casilla no válida ({x},{y})")
        taken.add((x, y))
        low, high = int(r["animal_min"]), int(r["animal_max"])
        if not 1 <= low < high <= num_animals:
            sys.exit(f"ERROR: {name}: tramo de animales no válido en el rival {i + 1}: {low}-{high}")
        if text_lines(r["frase"]) > DIALOG_LINES:
            sys.exit(f"ERROR: {name}: la frase del rival {i + 1} no cabe en {DIALOG_LINES} líneas")
        if r["obligatorio"] not in ("si", "no"):
            sys.exit(f"ERROR: {name}: 'obligatorio' debe ser si o no en el rival {i + 1}")
        required |= (r["obligatorio"] == "si") << i
        rivals.append(rec.pack(x, y, DIRECTIONS[r["direccion"]], DOCTOR_SPRITES.index(r["sprite"]),
                               int(r["nivel"]), int(r["experiencia"]), low - 1, high - 1,
                               fit("nombre", r["nombre"], 28), fit("frase", r["frase"], 80)))
    if len(rivals) > 16:
        sys.exit(f"ERROR: {name}: máximo 16 rivales (máscara de vencidos)")
    grid = "".join(rows).encode("ascii")
    if info.get("escenario") not in SCENERIES:
        sys.exit(f"ERROR: {name}.txt: 'escenario' debe ser uno de {', '.join(SCENERIES)}")
    body = struct.pack("<BBBBBBH24s", w, h, sx, sy, DIRECTIONS[sdir], SCENERIES.index(info["escenario"]),
                       required, fit("nombre", info["nombre"], 24))
    body += grid + b"\0" * (-len(grid) % 4) + b"".join(rivals)
    hdr = HEADER.pack(MAGIC_LEVEL, VERSION_LEVEL, len(rivals), rec.size, 0, 0)
    (OUT / f"{name}.bin").write_bytes(hdr + body)
    print(f"  {name}.bin: {w}x{h}, {len(rivals)} rivales = {len(hdr) + len(body)} B")


def text_lines(text):
    """Líneas que ocupa `text` en la caja de diálogo con la fuente grande del juego."""
    table = re.search(r"s_fontwidth\[128\] = \{(.*?)\}", (ROOT / "src/psp/text.c").read_text(encoding="utf-8"), re.S)
    widths = [int(v) for v in re.findall(r"\d+", table.group(1))]
    plain = unicodedata.normalize("NFD", text.replace("¡", "").replace("¿", "")).encode("ascii", "ignore").decode()
    lines, used = 1, 0
    for word in plain.split(" "):
        w = sum(widths[ord(c)] for c in word)
        if used and used + widths[32] + w > DIALOG_W:
            lines, used = lines + 1, w
        else:
            used += w + (widths[32] if used else 0)
    return lines


def conv_town():
    """Personajes y diálogos del pueblo. Structs en src/core/town.h."""
    dialogs = {}
    for r in read_csv("dialogos.csv"):
        if text_lines(r["texto"]) > DIALOG_LINES:
            sys.exit(f"ERROR: dialogos.csv: no cabe en {DIALOG_LINES} líneas: {r['texto']!r}")
        dialogs.setdefault(r["dialogo"], []).append(r)
    order = TOWN_EVENTS + [d for d in dialogs if d not in TOWN_EVENTS]
    if missing := [d for d in TOWN_EVENTS if d not in dialogs]:
        sys.exit(f"ERROR: faltan en dialogos.csv: {', '.join(missing)}")

    npcs, index = [], {}
    for m, name in enumerate(TOWN_MAPS):
        _, rows = read_level(name)
        for r in read_csv(f"niveles/{name}_personajes.csv"):
            x, y, who = int(r["x"]), int(r["y"]), r["sprite"]
            if rows[y][x] not in LEVEL_FLOOR:
                sys.exit(f"ERROR: {name}: {who} no está sobre suelo ({x},{y})")
            for col in ("dialogo", "dialogo_fusion"):
                if r[col] not in order:
                    sys.exit(f"ERROR: {name}: {who} cita un diálogo que no existe: {r[col]}")
            index[who] = len(npcs)
            npcs.append(struct.pack("<8B24s", m, x, y, DIRECTIONS[r["direccion"]], (NPC_SPRITES + [RIVAL]).index(who),
                                    order.index(r["dialogo"]), order.index(r["dialogo_fusion"]), 0,
                                    fit("nombre", r["nombre"], 24)))
    index |= SPEAKERS
    table, lines = b"", []
    for name in order:
        table += struct.pack("<BB", len(lines), len(dialogs[name]))
        for r in dialogs[name]:
            if r["quien"] not in index:
                sys.exit(f"ERROR: dialogos.csv: no existe el personaje '{r['quien']}'")
            lines.append(struct.pack("<B3x108s", index[r["quien"]], fit("texto", r["texto"], 108)))
    table += b"\0" * (-len(table) % 4)
    hdr = HEADER.pack(MAGIC_TOWN, VERSION, len(npcs), 32, len(order), len(lines))
    (OUT / "town.bin").write_bytes(hdr + b"".join(npcs) + table + b"".join(lines))
    print(f"  town.bin: {len(npcs)} personajes, {len(order)} diálogos, {len(lines)} frases")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"Convirtiendo CSV -> {OUT.relative_to(ROOT)}")
    conv_tipos()
    animal_ids = conv_bestiario()
    ataque_ids = conv_ataques()
    conv_estados()
    conv_aprendizaje(animal_ids, ataque_ids)
    check_learnset_parts()
    for level in LEVELS:
        conv_level(level)
    conv_town()
    print("OK")


if __name__ == "__main__":
    main()
