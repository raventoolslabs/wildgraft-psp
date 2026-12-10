#!/usr/bin/env python3
"""perfil.py — Mide las piezas SDF de una bestia (coordenadas de autor) para
casar juntas sin escalón y colocar ojos sobre la superficie, SIN escribir
scripts propios.

Uso (desde la raíz del repo):
  perfil.py <id> --junta
      Comprueba las juntas torso-cabeza (en ANCLA_CABEZA) y torso-cola (en
      ANCLA_COLA): compara las secciones de ambas piezas en el plano de la junta
      y a ±0,05. Fiable para piezas que continúan el cuerpo (peces, cetáceos,
      excavadores); con cuellos que suben, "sobresale" puede ser normal.
      Hazlo ANTES de mirar el visor: cuesta 0,1 s y ahorra vueltas.
  perfil.py <id> [pieza ...] [--eje x|y] [--en a,b,...]
      Secciones de las piezas (por defecto torso y cabeza) a lo largo del eje:
      x para cuerpos horizontales, y para cuerpos verticales (pingüino).
      --en: posiciones concretas del eje (si no, 12 repartidas).
  perfil.py <id> --ojo x,y
      Profundidad Z de la superficie de la cabeza en (x, y): ahí va el ojo +Z
      (medio hundido = esa z menos ~0,3·r).

Las medidas: en eje x, "bajo..alto" es Y y "lado" es el semiancho Z; en eje y,
"atrás..delante" es X y "lado" el semiancho Z.
"""
import csv
import sys
from pathlib import Path

# el repo es el directorio actual si lo parece (copias del proyecto); si no, el de la skill
raiz = Path.cwd() if (Path.cwd() / "tools" / "build_model.py").exists() else Path(__file__).resolve().parents[4]
sys.path.insert(0, str(raiz / "tools"))
import build_model as bm        # noqa: E402
import modelado as M            # noqa: E402


def borde(formas, origen, direccion, lim=3.0, paso=0.002):
    """Distancia desde `origen` (dentro) hasta la superficie a lo largo de
    `direccion`. Pasos acotados + bisección: la unión suave hace que el SDF no
    sea exacto y avanzar |d| de golpe se pasaría de la superficie."""
    if M.sdf(formas, origen) > 0:
        return None
    t, paso_actual = 0.0, paso
    while t < lim:
        d = M.sdf(formas, M.add(origen, M.mul(direccion, t)))
        if d > 0:
            a, b = max(0.0, t - paso_actual), t
            for _ in range(30):
                m = (a + b) / 2
                if M.sdf(formas, M.add(origen, M.mul(direccion, m))) > 0:
                    b = m
                else:
                    a = m
            return (a + b) / 2
        paso_actual = max(paso, min(-d * 0.5, 0.02))
        t += paso_actual
    return None


def caja(formas, n=22):
    """Extensión REAL de las formas (las cajas de cada forma son holgadas):
    muestreo del SDF en una rejilla dentro de la caja holgada."""
    lo = [min(f.caja()[0][k] for f in formas) for k in range(3)]
    hi = [max(f.caja()[1][k] for f in formas) for k in range(3)]
    dentro = []
    for i in range(n + 1):
        for j in range(n + 1):
            for k in range(n + 1):
                p = (lo[0] + (hi[0] - lo[0]) * i / n, lo[1] + (hi[1] - lo[1]) * j / n,
                     lo[2] + (hi[2] - lo[2]) * k / n)
                if M.sdf(formas, p) < 0:
                    dentro.append(p)
    if not dentro:
        return lo, hi
    m = [(hi[k] - lo[k]) / n for k in range(3)]
    return ([min(p[k] for p in dentro) - m[k] for k in range(3)],
            [max(p[k] for p in dentro) + m[k] for k in range(3)])


def seccion(formas, eje, v):
    """(min, max, lado) de la sección en el plano eje=v, o None si no corta.
    eje 'x': min/max en Y; eje 'y': min/max en X. lado = semiancho en Z."""
    lo, hi = caja(formas)
    k = 1 if eje == "x" else 0                     # dirección que se barre
    pts = [lo[k] + (hi[k] - lo[k]) * j / 80 for j in range(81)]
    def punto(w):
        return (v, w, 0.0) if eje == "x" else (w, v, 0.0)
    dentro = [w for w in pts if M.sdf(formas, punto(w)) < 0]
    if not dentro:
        return None
    wc = (min(dentro) + max(dentro)) / 2
    c = punto(wc)
    dmas = (0, 1, 0) if eje == "x" else (1, 0, 0)
    dmen = (0, -1, 0) if eje == "x" else (-1, 0, 0)
    up, dn, lz = borde(formas, c, dmas), borde(formas, c, dmen), borde(formas, c, (0, 0, 1))
    if up is None or dn is None or lz is None:
        return None
    return wc - dn, wc + up, lz


def formas_de(spec, pieza):
    return [e for e in spec.get(pieza, []) if isinstance(e, M.Forma)]


def junta(spec, pieza, ancla):
    """Compara torso y `pieza` en el plano de `ancla` (y a ±0,05). El eje de la
    junta sale de la dirección del ancla respecto al centro del torso."""
    ft, fp = formas_de(spec, "torso"), formas_de(spec, pieza)
    a = spec.get("anclas", {}).get(ancla)
    if not ft or not fp or a is None:
        print(f"[{pieza}] sin formas SDF o sin ancla '{ancla}': no se comprueba")
        return
    # Plano de la junta: el perpendicular al tronco/cuello del torso en el ancla,
    # es decir, el que da el corte del torso MÁS PEQUEÑO (pez -> x; pingüino o
    # cuello vertical de cobra -> y). El sentido, hacia donde queda la pieza.
    def tam(sec):
        return 1e9 if sec is None else (sec[1] - sec[0]) + 2 * sec[2]
    eje = "y" if tam(seccion(ft, "y", a[1])) < tam(seccion(ft, "x", a[0])) else "x"
    k = 0 if eje == "x" else 1
    base = a[k]
    plo, phi = caja(fp)
    signo = 1 if (plo[k] + phi[k]) / 2 >= a[k] else -1
    print(f"[torso–{pieza}] junta en {eje}={base:.3f} (ancla '{ancla}')")
    print(f"   {eje:>6}   torso (min..max, lado)        {pieza} (min..max, lado)      diferencia")
    sobresale, hueco = 0.0, 0.0
    for off in (-0.05, 0.0, 0.05):
        v = base + off * signo
        st, sp = seccion(ft, eje, v), seccion(fp, eje, v)
        fmt = lambda s_: "   (no corta)          " if s_ is None else f"{s_[0]:6.3f}..{s_[1]:6.3f}, {s_[2]:5.3f}"
        dif = ""
        if st and sp:
            d = (sp[0] - st[0], sp[1] - st[1], sp[2] - st[2])
            dif = f"{d[0]:+.3f} {d[1]:+.3f} {d[2]:+.3f}"
            if off == 0.0:
                # cuánto se sale la pieza del torso, y cuánto le falta para cubrirlo
                sobresale = max(-d[0], d[1], d[2], 0.0)
                hueco = max(d[0], -d[1], -d[2], 0.0)
        print(f"   {v:6.3f}   {fmt(st):26}   {fmt(sp):26}   {dif}")
    tol = 0.015
    if sobresale > tol:
        print(f"   -> SOBRESALE {sobresale:.3f}: si la {pieza} CONTINÚA el cuerpo (pez, cetáceo, topo, "
              "sin cuello) es un escalón: iguala su base con el torso. Si es un cuello que sube o una "
              "cabeza que asoma por encima, es normal: confírmalo en el visor de perfil")
    elif hueco <= tol:
        print("   -> OK: las secciones casan en la junta (continuación sin escalón)")
    else:
        print(f"   -> OK: la {pieza} nace por dentro del torso (hasta {hueco:.3f} más fina). Bien para "
              "cuellos y colas finas; en peces/cetáceos/topos (sin cuello) iguálala con el torso")


args = sys.argv[1:]
if not args:
    sys.exit(__doc__)
cid = int(args.pop(0))
# MODELOS va por nombre de animal: se traduce el id con el CSV.
with open(bm.DATA / "bestiario.csv", newline="", encoding="utf-8") as f:
    nombre = next((r["animal"].strip() for r in csv.DictReader(f) if int(r["id"]) == cid), "")
fn = bm.MODELOS.get(nombre)
if fn is None:
    sys.exit(f"#{cid} no está en MODELOS (es un maniquí)")
spec = fn()

if "--junta" in args:
    junta(spec, "cabeza", "cabeza")
    junta(spec, "cola", "cola")
    sys.exit(0)
if "--ojo" in args:
    x, y = (float(v) for v in args[args.index("--ojo") + 1].split(","))
    z = borde(formas_de(spec, "cabeza"), (x, y, 0.0), (0, 0, 1))
    print(f"superficie de la cabeza en x={x}, y={y}: z = {z}")
    sys.exit(0)

eje = "x"
if "--eje" in args:
    i = args.index("--eje"); eje = args[i + 1]; del args[i:i + 2]
vals = None
if "--en" in args:
    i = args.index("--en"); vals = [float(v) for v in args[i + 1].split(",")]; del args[i:i + 2]
for pieza in (args or ["torso", "cabeza"]):
    fs = formas_de(spec, pieza)
    if not fs:
        print(f"[{pieza}] sin formas SDF")
        continue
    lo, hi = caja(fs)
    k = 0 if eje == "x" else 1
    pos = vals or [lo[k] + (hi[k] - lo[k]) * (i + 0.5) / 12 for i in range(12)]
    otro = "y" if eje == "x" else "x"
    print(f"[{pieza}]  {eje:>6}   {otro}_min   {otro}_max   largo   lado(z)")
    for v in pos:
        s = seccion(fs, eje, v)
        print(f"        {v:7.3f}   (no corta)" if s is None else
              f"        {v:7.3f}  {s[0]:6.3f}  {s[1]:6.3f}  {s[1] - s[0]:6.3f}  {s[2]:6.3f}")
