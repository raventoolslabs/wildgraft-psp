#!/usr/bin/env python3
"""build_model.py — Genera los modelos POR PARTES del bestiario (formato WGM3).

Cada animal se describe por ranuras (torso, cabeza, pata, cola, extra) con los
elementos de tools/modelado.py:
  - formas SDF (Elip, Cono, Caja) que se funden y se mallan juntas (orgánico),
  - mallas explícitas (tubo, L, E, C, B, ojos) para patas, colas, aletas, ojos...
  - capas de pintura (Capa sobre regiones 3D) por pieza,
más los anclajes del torso donde se enganchan las demás piezas.

- Los animales de MODELOS (abajo, por nombre) están modelados a mano. Los de
  animales descartados del bestiario están en tools/descartados/modelos.py.
- El resto usa un "maniquí" procedural a partir de bestiario.csv.

La luz la pone el GU en tiempo real. El albedo va en una textura T8 256x256 con
CLUT (atlas con cartas UV por eje dominante, pintado desde el color 3D + capas,
más una tesela de ojo): superficies SDF y mallas explícitas grandes (aletas,
patas, colas); los detalles pequeños usan color de vértice sobre un texel
blanco. La oclusión ambiental (con el SDF de todo el animal) va en el color de
vértice y modula la textura. Cada pieza lleva un "casco" (malla
más simplificada, inflada por la normal) para el contorno cel-shading.

Presupuesto por pieza (triángulos, malla principal): torso 500, cabeza 300,
patas 400 EN TOTAL repartidas entre sus copias, cola 180, extra 150 (100 por
lado si es par). El casco ~35 % de eso.

Caché: build/modelos_cache/, por hash del código del generador + descripción
del animal + fila del CSV. Multiproceso.

Uso:  python3 tools/build_model.py [ids...] [--sin-cache]
Salida: assets/models/<id>.bin  (formato de src/core/mesh.h)
"""
import csv
import hashlib
import inspect
import math  # noqa: F401  (disponible para las descripciones)
import multiprocessing
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modelado as M                                    # noqa: E402
from modelado import (E, C, B, L, tubo, ojos, Elip, Cono, Caja, Lamina, cadena, elip_entre, Capa, Plano, Moteado, Pelaje, Escamas, Plumas,  # noqa: E402,F401
                      add, sub, mul, dot, cross, norm, aclarar, oscurecer, mezclar)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "assets" / "models"
CACHE = ROOT / "build" / "modelos_cache"

MESH_MAGIC = 0x334D4757  # "WGM3"
VERSION = 3
STRIDE = 20
HDR = struct.Struct("<IHHBBBBf")          # 16 B
ANCHORS = struct.Struct("<24f")           # 8 anclajes x 3 = 96 B
SECCIONES = struct.Struct("<12I")         # 6 x (off, count) = 48 B
PART = struct.Struct("<HHHH6f")           # 32 B
VTX = struct.Struct("<HHIbbbxhhhxx")      # u, v, color(ABGR), normal int8, pos int16 = 20 B
HVTX = struct.Struct("<hhh")              # casco: solo posición = 6 B (stride que deduce el GE)
HEADER_SIZE = HDR.size + ANCHORS.size + SECCIONES.size + 5 * PART.size
assert HEADER_SIZE == 320 and VTX.size == STRIDE

TEX_LOG2 = 8                              # atlas 256x256 T8
GROSOR_CONTORNO = 0.012                   # unidades de modelo (torso = 1): trazo fino

# Orden de ranuras = enum Parte de src/core/gametypes.h
PARTES = ["cabeza", "torso", "patas", "cola", "extra"]
ANCLAS = ["cabeza", "cola", "dorso", "lado", "pecho", "cadera", "cadera2", "cabeza_top"]
EXTRA_UBIC = {"dorso": 0, "lado": 1, "pecho": 2, "cabeza": 3}
EXTRA_PAR = 0x80
LOCOMOCION = {"2 patas": 0, "4 patas": 1, "6 patas": 2, "8 patas": 3,
              "Aletas": 4, "Sin patas": 5, "Tentáculos": 6}
COPIAS_PATA = {0: 2, 1: 4, 2: 6, 3: 8, 4: 2, 5: 1, 6: 8}

PRESUPUESTO = {"torso": 500, "cabeza": 300, "cola": 180, "extra": 150}
PRESUPUESTO_PATAS = 400
FRACCION_CASCO = 0.35

TYPE_RGB = {
    "Marino": (40, 120, 220), "Aéreo": (150, 200, 240), "Subterráneo": (150, 100, 60),
    "Glaciar": (160, 220, 240), "Desértico": (220, 200, 120), "Pantano": (90, 130, 80),
    "Depredador": (180, 40, 40), "Coraza": (140, 140, 150), "Veneno": (150, 60, 170),
    "Sigilo": (70, 70, 90), "Velocidad": (240, 220, 60), "Coloso": (120, 90, 60),
    "Enjambre": (120, 170, 40), "Ingenio": (230, 150, 200), "Sensorial": (200, 120, 220),
}

NEGRO = "16161a"

# --------------------------------------------------------------------------
# Modelos a mano. Coordenadas ABSOLUTAS del animal (X delante, Y arriba,
# Z costado), salvo "pata", que va en local (origen = cadera, hacia +Z).
# El extra de par se modela solo en el lado +Z. "pintura" = capas por pieza.
# --------------------------------------------------------------------------

def vientre(y, col, borde=0.08):
    """Capa de contrasombreado: todo lo que queda por debajo de `y`."""
    return Capa(Plano((0, y, 0), (0, 1, 0)), col, borde)


def lomo(y, col, borde=0.1, fuerza=1.0):
    """Capa sobre todo lo que queda por encima de `y`."""
    return Capa(Plano((0, y, 0), (0, -1, 0)), col, borde, fuerza)


def borde_ojo(c, r, col="1c140e", alto=0.8, fuerza=0.9):
    """Contorno oscuro de un par de ojos (mismos `c` y `r` que `ojos()`): sin él
    la mirada se pierde a tamaño de PSP."""
    return [Capa(Elip((c[0], c[1], c[2] * s), (1.7 * r, 1.7 * alto * r, 2.5 * r)), col, 0.5 * r, fuerza)
            for s in (1, -1)]


def delfin():
    # Delfín mular. Largo total (morro-muesca) ≈ 3,1 u: altura máx. ≈ 0,2 del
    # largo y a ~1/3 desde el morro; melón redondeado con pliegue neto sobre un
    # pico corto; dorsal falciforme a media espalda; pectorales cortas y
    # puntiagudas tras la cabeza; pedúnculo comprimido de lado; caudal ≈ 1/4 del
    # largo. Color: capa dorsal oscura, flancos gris medio, vientre claro.
    gris, oscuro, capa, claro = "8a959f", "59636c", "3b434b", "eeeeec"
    aleta, boca = "4a5560", "343c44"

    def lamina_aleta(raiz, eje, cuerda, perfil):
        """Contorno de aleta: `perfil` = [(s, t)] con s a lo largo de `eje` y t
        a lo largo de `cuerda` (ambos vectores unitarios), desde `raiz`."""
        return [add(raiz, add(mul(eje, s), mul(cuerda, t))) for s, t in perfil]

    def contrasombra():
        """Capa dorsal oscura (baja en cuña bajo la dorsal y hacia el ojo),
        flanco gris y vientre claro de límite suave. Es la misma en torso,
        cabeza y cola para que no se note la junta entre piezas."""
        return [lomo(0.1, capa, 0.07, 0.92),
                Capa(Elip((-0.05, 0.12, 0), (0.6, 0.1, 0.8), rot=(0, 0, -6)), capa, 0.1, 0.55),
                Capa(Elip((1.12, 0.1, 0), (0.3, 0.07, 0.8), rot=(0, 0, -8)), capa, 0.06, 0.7),
                vientre(-0.045, claro, 0.05),
                # el gris del flanco baja en cuña hacia el ano
                Capa(Elip((-0.55, -0.08, 0), (0.5, 0.075, 0.8), rot=(0, 0, 10)), gris, 0.07, 0.85),
                Capa(Elip((0.45, -0.06, 0), (0.3, 0.035, 0.8), rot=(0, 0, -6)), gris, 0.06, 0.5),
                # franja tenue del ojo a la pectoral
                Capa(Elip((0.95, -0.05, 0), (0.4, 0.028, 0.8), rot=(0, 0, 12)), oscuro, 0.05, 0.3)]

    # pectoral: hacia atrás, abajo y fuera, con el borde de ataque convexo
    eje = norm((-0.5, -0.42, 0.76))
    cuerda = norm(sub((1.0, 0.0, 0.0), mul(eje, dot((1.0, 0.0, 0.0), eje))))
    pectoral = lamina_aleta((0, 0, 0), eje, cuerda,
                            [(-0.03, 0.1), (0.12, 0.09), (0.25, 0.05), (0.36, 0.0), (0.44, -0.06),
                             (0.32, -0.075), (0.18, -0.09), (0.04, -0.1), (-0.03, -0.1)])
    cara = cross(cuerda, eje)
    cara = cara if cara[1] > 0 else mul(cara, -1.0)        # normal de la cara de arriba
    return dict(
        # masas: tronco (máx. a ~1/3 del morro), frente que se afina hacia la
        # cabeza, lomo trasero, vientre y pedúnculo comprimido de lado
        torso=[Elip((0.2, 0.0, 0), (0.65, 0.31, 0.275), gris, suave=0),
               Elip((0.6, -0.01, 0), (0.5, 0.27, 0.265), gris, suave=0.2),
               Elip((-0.3, 0.05, 0), (0.62, 0.22, 0.18), gris, suave=0.25),
               Elip((0.2, -0.07, 0), (0.5, 0.25, 0.24), gris, suave=0.15),
               Elip((-0.76, 0.06, 0), (0.42, 0.15, 0.09), gris, suave=0.15),
               # dorsal falciforme: borde de ataque convexo, punta hacia atrás
               Lamina([(0.36, 0.22, 0), (0.22, 0.37, 0), (0.06, 0.5, 0), (-0.1, 0.6, 0),
                       (-0.28, 0.66, 0), (-0.22, 0.54, 0), (-0.16, 0.4, 0), (-0.18, 0.22, 0)],
                      0.06, aleta, agudos=(4,), suave=0.04)],
        # cabeza: cono que sigue el afinado del tronco (misma sección en la
        # junta) + melón + garganta + pico corto con pliegue neto
        cabeza=[Cono((0.74, -0.01, 0), (1.22, 0.0, 0), 0.272, 0.12, gris, suave=0),
                Elip((1.2, 0.02, 0), (0.2, 0.14, 0.135), gris, suave=0.08),
                Elip((1.2, -0.07, 0), (0.26, 0.1, 0.12), gris, suave=0.08),
                elip_entre((1.36, -0.05, 0), (1.63, -0.065, 0), 0.055, 0.048, gris, suave=0.05),
                *ojos((1.27, -0.01, 0.15), 0.022, iris="2a1e1a", dir=(0.3, 0.05, 1))],
        pata=[Lamina(pectoral, 0.045, aleta, agudos=(4,), curva=0.01)],
        # pedúnculo comprimido de lado (más alto que ancho) + caudal horizontal
        cola=[elip_entre((-0.55, 0.06, 0), (-1.25, 0.065, 0), 0.105, 0.165, gris, suave=0),
              elip_entre((-1.0, 0.065, 0), (-1.42, 0.065, 0), 0.05, 0.085, gris, suave=0.08),
              Lamina([(-1.28, 0.065, 0), (-1.4, 0.065, 0.16), (-1.54, 0.065, 0.32), (-1.72, 0.065, 0.44),
                       (-1.69, 0.065, 0.3), (-1.64, 0.065, 0.13), (-1.69, 0.065, 0),
                       (-1.64, 0.065, -0.13), (-1.69, 0.065, -0.3), (-1.72, 0.065, -0.44),
                       (-1.54, 0.065, -0.32), (-1.4, 0.065, -0.16)],
                      0.045, aleta, agudos=(3, 6, 9), curva=0.01, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=[*contrasombra(),
                   Capa(Elip((-0.26, 0.64, 0), (0.12, 0.1, 0.3)), oscurecer(aleta, 0.7), 0.08, 0.6),
                   Moteado(escala=0.1, fuerza=0.05)],
            cabeza=[*contrasombra(),
                    # pico algo más oscuro
                    Capa(Elip((1.56, -0.03, 0), (0.12, 0.05, 0.8)), oscuro, 0.06, 0.6),
                    # boca: línea fina que sube un poco hacia la comisura
                    Capa(Elip((1.47, -0.072, 0), (0.17, 0.007, 0.8), rot=(0, 0, -7)), boca, 0.01, 0.9),
                    Capa(Elip((1.31, -0.052, 0), (0.03, 0.006, 0.8), rot=(0, 0, -30)), boca, 0.01, 0.8),
                    # espiráculo
                    Capa(Elip((1.1, 0.245, 0), (0.012, 0.03, 0.03)), boca, 0.01, 0.9),
                    Moteado(escala=0.1, fuerza=0.05)],
            patas=[Capa(Plano((0, 0, 0), cara), aclarar(aleta, 0.55), 0.006),
                   Moteado(escala=0.1, fuerza=0.05)],
            cola=[*contrasombra(), Capa(Elip((-1.6, 0.06, 0), (0.25, 0.1, 0.6)), capa, 0.1, 0.5),
                  Moteado(escala=0.1, fuerza=0.05)]),
        anclas=dict(cabeza=(0.8, 0.0, 0), cola=(-0.86, 0.06, 0), dorso=(0.08, 0.29, 0),
                    cadera2=(0.62, -0.17, 0.2), lado=(0.1, 0.05, 0.27), cadera=(0.55, -0.2, 0.18),
                    pecho=(0.62, -0.2, 0.18), cabeza_top=(1.05, 0.25, 0)),
    )


def ave(plumaje, pecho, cabeza_col, pico_col, pata_col, ala_col, punta_col,
        bigotera=None, garras="1e1e1e", tam=1.0, iris="e0a020",
        ala="ancha", calza=None, tarso_plumado=False, pico=1.0, ceja=1.0, cola_larga=1.0,
        cere="e0b83a", pico_punta="2a2a30", remeras=None, anillo=None,
        marcas=None):
    """Plantilla de rapaz posada: cuerpo inclinado 35°, cuello corto y grueso,
    cabeza con arco superciliar y pico ganchudo con cera, alas alzadas en V
    (extra lado+par) y patas con calzas, 4 dedos y garras curvas.
    Todo SDF (Elip/Cono/Lamina) salvo los ojos: nada de L/tubo/C/B.
    - ala: "ancha" (águila: mano ancha con 4 primarias abiertas en dedos) o
      "aguda" (halcón: ala larga, estrecha y en punta).
    - calza: color de las plumas del muslo; tarso_plumado = calzas hasta los
      dedos (águila real); si no, tarso desnudo de color `pata_col`.
    - pico / ceja / cola_larga: factores de forma (1 = águila).
    - remeras: color de las plumas de vuelo (borde de salida del ala);
      punta_col: el de la mano (primarias).
    - bigotera: color de la bigotera (franja malar bajo el ojo, halcones);
      anillo: color del anillo ocular desnudo (None = sin anillo).
    - marcas: función opcional g -> {pieza: [Capa...]}; recibe la geometría
      (`g["P"]`, `g["eje"]`, `g["W"]`, `g["C2"]`, `g["ojo"]`...) para pintar
      patrones propios de la especie. Van antes del moteado final."""
    s = tam
    calza = calza or plumaje
    remeras = remeras or punta_col

    def P(x, y, z=0.0):
        return (x * s, y * s, z * s)

    def cad(pts, radios, col, suave, suave0=None):
        """Como cadena(), pero el primer cono también se funde (suave0) con lo
        que ya hay en la pieza."""
        return [Cono(pts[i], pts[i + 1], radios[i], radios[i + 1], col,
                     suave=(suave if suave0 is None else suave0) if i == 0 else suave)
                for i in range(len(pts) - 1)]

    # --- torso: masas a lo largo del eje del cuerpo (inclinado A grados) ---
    A = 35.0
    ca, sa = math.cos(math.radians(A)), math.sin(math.radians(A))
    dorsal = (-sa, ca, 0.0)                        # normal "hacia el lomo"

    def eje(t, n, z=0.0):
        """Punto a `t` a lo largo del eje del cuerpo y `n` hacia el lomo."""
        return P(t * ca - n * sa, t * sa + n * ca, z)

    torso = [Elip(eje(0, 0), (0.46 * s, 0.28 * s, 0.26 * s), plumaje, rot=(0, 0, A), suave=0),
             # pechuga (quilla): abomba hacia delante y abajo
             Elip(eje(0.17, -0.07), (0.3 * s, 0.25 * s, 0.245 * s), plumaje, rot=(0, 0, A + 8), suave=0.14),
             # vientre, que se recoge hacia la cloaca
             Elip(eje(-0.2, -0.07), (0.3 * s, 0.21 * s, 0.22 * s), plumaje, rot=(0, 0, A - 6), suave=0.12),
             # hombros anchos y espalda plana (perfil asimétrico)
             Elip(eje(0.06, 0.13), (0.36 * s, 0.13 * s, 0.27 * s), plumaje, rot=(0, 0, A - 6), suave=0.12),
             # rabadilla: afina hacia la cola
             Cono(eje(-0.3, 0.02), eje(-0.52, 0.02), 0.17 * s, 0.09 * s, plumaje, suave=0.1)]

    # --- cabeza: cuello grueso, cráneo plano, ceja saliente, pico ganchudo ---
    pk = pico
    bx, by = 0.635, 0.525                          # base del pico (cera)
    ojo = P(0.605, 0.52, 0.11)
    culmen = [P(bx, by + 0.01), P(bx + 0.075 * pk, by + 0.008 * pk), P(bx + 0.135 * pk, by - 0.025 * pk),
              P(bx + 0.165 * pk, by - 0.085 * pk), P(bx + 0.155 * pk, by - 0.125 * pk)]
    cabeza = [Cono(P(0.26, 0.26), P(0.43, 0.45), 0.2 * s, 0.155 * s, plumaje, suave=0),
              Elip(P(0.42, 0.5), (0.13 * s, 0.13 * s, 0.13 * s), cabeza_col, suave=0.08),          # nuca
              Elip(P(0.5, 0.53), (0.155 * s, 0.122 * s, 0.122 * s), cabeza_col, rot=(0, 0, -6), suave=0.07),
              Elip(P(0.57, 0.47), (0.1 * s, 0.075 * s, 0.1 * s), cabeza_col, suave=0.06),         # mejilla
              Elip(P(0.588, 0.565), (0.066 * s, (0.018 + 0.014 * ceja) * s, (0.1 + 0.018 * ceja) * s),
                   cabeza_col, rot=(0, 0, -14), suave=0.035),                                       # ceja
              # maxila: alta en la base, se curva hasta el gancho
              *cad(culmen, [0.058 * s, 0.05 * s, 0.036 * s, 0.02 * s, 0.006 * s], pico_col, 0.02, 0.03),
              # mandíbula, metida bajo la maxila
              elip_entre(P(bx - 0.01, by - 0.06), P(bx + 0.1 * pk, by - 0.07 * pk), 0.034 * s, 0.02 * s,
                         pico_col, suave=0.02),
              *ojos(ojo, 0.026 * s, iris=iris, dir=(0.45, 0.05, 1))]

    # --- pata (local; origen = cadera): calza, tarso, 3 dedos delante + hallux, garras ---
    tarso_col = calza if tarso_plumado else pata_col
    rt = (0.052, 0.044) if tarso_plumado else (0.034, 0.029)
    F = (0.04, -0.4)

    def dedo(medio, punta, r0=0.026):
        """Dedo (cadena que se afina) + garra curva y oscura que baja al suelo."""
        d = norm(sub(punta, medio))
        g1 = add(punta, add(mul(d, 0.035 * s), P(0, -0.008)))
        g2 = add(g1, add(mul(d, 0.012 * s), P(0, -0.03)))
        return [*cad([P(F[0], F[1]), medio, punta], [r0 * s, 0.021 * s, 0.018 * s], pata_col, 0.015, 0.03),
                *cad([punta, g1, g2], [0.017 * s, 0.012 * s, 0.003 * s], garras, 0.012)]

    pata = [Elip(P(0.02, -0.06), (0.1 * s, 0.15 * s, 0.085 * s), calza, rot=(0, 0, -10), suave=0),
            *cad([P(0.03, -0.14), P(0.04, -0.39)], [rt[0] * s, rt[1] * s], tarso_col, 0.06),
            *dedo(P(0.13, -0.435, 0.02), P(0.22, -0.45, 0.03)),           # medio
            *dedo(P(0.1, -0.435, 0.08), P(0.15, -0.45, 0.14)),            # externo
            *dedo(P(0.1, -0.435, -0.06), P(0.15, -0.45, -0.11)),          # interno
            *dedo(P(-0.04, -0.435, -0.005), P(-0.11, -0.45, -0.01), 0.028)]  # hallux

    # --- cola: abanico (Lamina) que sigue el eje del cuerpo + cobertoras ---
    ang = math.radians(180 + 28)
    u = (math.cos(ang), math.sin(ang), 0.0)
    R = P(-0.34, -0.16)
    lc = 0.72 * cola_larga
    w = 0.19 if ala == "ancha" else 0.13            # semiancho en la punta

    def C2(l, z):
        """Punto de la cola a `l` de la base y `z` de costado."""
        return add(R, (u[0] * l * s, u[1] * l * s, z * s))

    perfil_cola = [(0.0, 0.07), (0.3 * lc, 0.11), (0.62 * lc, w), (0.88 * lc, w + 0.01), (0.97 * lc, w * 0.6),
                   (lc, 0.0), (0.97 * lc, -w * 0.6), (0.88 * lc, -w - 0.01), (0.62 * lc, -w), (0.3 * lc, -0.11),
                   (0.0, -0.07)]
    cola = [Elip(C2(0.1, 0), (0.17 * s, 0.075 * s, 0.1 * s), plumaje, rot=(0, 0, 28), suave=0),
            Lamina([C2(l, z) for l, z in perfil_cola], 0.045 * s, plumaje, curva=-0.012 * s, suave=0.06)]

    # --- alas (extra lado+par): alzadas en V sobre el lomo ---
    # El plano del ala queda a <20° de un plano de la rejilla SDF: inclinada
    # a 45° el mallado se escalona y no se deja simplificar a 100 tris.
    e = math.radians(74)                       # elevación del ala
    O = P(-0.01, 0.17, 0.15)                   # raíz (dentro del cuerpo)
    span = (0.0, math.sin(e), math.cos(e))
    nrm = (0.0, -math.cos(e), math.sin(e))     # normal de la cara inferior (hacia fuera)

    def W(a, b, c=0.0):
        """Punto del ala: a = cuerda (+ delante), b = envergadura, c = normal (+ envés)."""
        return add(O, add((a * s, 0.0, 0.0), add(mul(span, b * s), mul(nrm, c * s))))

    if ala == "ancha":     # águila: ala ancha, 4 primarias abiertas en dedos
        contorno = [(0.1, 0.0), (0.15, 0.22), (0.13, 0.45), (0.08, 0.62), (0.01, 0.8),
                    (-0.04, 1.0), (-0.1, 0.9), (-0.15, 1.02), (-0.2, 0.91), (-0.26, 1.0),
                    (-0.3, 0.88), (-0.37, 0.92), (-0.45, 0.75), (-0.5, 0.55), (-0.5, 0.3),
                    (-0.43, 0.08), (-0.34, 0.0)]
        agudos = (5, 6, 7, 8, 9, 10, 11)
        mano = 0.66
    else:                  # halcón: ala larga, estrecha y en punta
        contorno = [(0.1, 0.0), (0.15, 0.2), (0.12, 0.42), (0.06, 0.56), (-0.06, 0.8),
                    (-0.2, 1.1), (-0.27, 0.9), (-0.33, 0.68), (-0.38, 0.45), (-0.38, 0.22),
                    (-0.31, 0.0)]
        agudos = (5,)
        mano = 0.6
    extra = [Lamina([W(a, b) for a, b in contorno], 0.05 * s, ala_col, agudos=agudos, suave=0),
             # borde de ataque (patagio + cobertoras): más grueso y redondo
             *cad([W(0.04, 0.02), W(0.09, 0.3), W(0.05, mano)], [0.045 * s, 0.036 * s, 0.024 * s],
                  ala_col, 0.04)]

    def plumas_ala(borde, fuerza=0.7):
        """Coberteras cortas delante y remeras largas en el borde de salida."""
        corte = W(-0.1, 0.0)
        return [Plumas(dir=add((-0.8, 0, 0), mul(span, 0.6)), tam=(0.085 * s, 0.08 * s), fuerza=fuerza,
                       borde=borde, centro=O, lat=span, region=Plano(corte, (-1, 0, 0))),
                Plumas(dir=add((-0.8, 0, 0), mul(span, 0.6)), tam=(0.5 * s, 0.075 * s), fuerza=fuerza,
                       borde=borde, centro=O, lat=sub(mul(span, 0.8), (-0.6, 0, 0)),
                       region=Plano(corte, (1, 0, 0)))]

    g = dict(P=P, eje=eje, dorsal=dorsal, A=A, W=W, span=span, nrm=nrm, e=e, mano=mano,
             C2=C2, u=u, lc=lc, ojo=ojo, culmen=culmen, largo=(ca, sa, 0.0), plumas_ala=plumas_ala)
    m = marcas(g) if marcas else {}
    pintura = dict(
        torso=[Capa(Plano(eje(0, 0.02), dorsal), pecho, 0.1),            # contrasombreado
               *m.get("torso", []), Moteado(escala=0.05 * s, fuerza=0.12)],
        cabeza=[Capa(Plano(P(0, 0.4), (0.4, 1, 0)), pecho, 0.06, 0.8),  # garganta
                *m.get("cabeza", []),
                Capa(Elip(P(bx + 0.022, by + 0.012), (0.03 * s, 0.075 * s, 0.085 * s)), cere, 0.016),   # cera
                # narina (sobre la cera)
                Capa(Elip(P(bx + 0.014, by + 0.012), (0.012 * s, 0.009 * s, 0.3 * s)), "1e1a18", 0.006, 0.8),
                Capa(Elip(culmen[4], (0.055 * s, 0.07 * s, 0.3 * s)), pico_punta, 0.05),       # punta
                Capa(Elip(P(bx - 0.03, by - 0.05), (0.04 * s, 0.007 * s, 0.3 * s), rot=(0, 0, 8)),
                     cere, 0.008, 0.9),                                                         # comisura
                Moteado(escala=0.04 * s, fuerza=0.08)],
        patas=[*m.get("patas", []), Moteado(escala=0.04 * s, fuerza=0.1)],
        cola=[*m.get("cola", []), Moteado(escala=0.05 * s, fuerza=0.1)],
        # (las dos caras del ala comparten textura: el atlas reparte las
        # caras ±Z en la misma carta, así que no hay envés distinto)
        extra=[Capa(Plano(W(-0.16, 0.5), (1, 0, 0)), remeras, 0.08, 0.75),      # remeras detrás
               Capa(Plano(W(0, mano + 0.05), mul(span, -1)), punta_col, 0.12, 0.9),   # mano (primarias)
               *m.get("extra", []), Moteado(escala=0.05 * s, fuerza=0.1)])
    i = 1 + len(m.get("cabeza", []))
    if anillo:
        pintura["cabeza"].insert(i, Capa(Elip(ojo, (0.046 * s, 0.042 * s, 0.05 * s)), anillo, 0.008))
    if bigotera:
        pintura["cabeza"].insert(i, Capa(
            Elip(add(ojo, P(0.0, -0.065, -0.11)), (0.036 * s, 0.08 * s, 0.4 * s), rot=(0, 0, -10)),
            bigotera, 0.018))
    return dict(
        torso=torso, cabeza=cabeza, pata=pata, cola=cola, extra=extra, pintura=pintura,
        anclas=dict(cabeza=P(0.32, 0.3), cola=R, dorso=P(-0.08, 0.3),
                    lado=P(-0.02, 0.16, 0.2), cadera2=P(0.02, -0.24, 0.13),
                    cadera=P(0.25, -0.2, 0.15), pecho=P(0.3, -0.1, 0.16),
                    cabeza_top=P(0.5, 0.65)),
        extra_modo="lado+par", plumas_ala=plumas_ala,
    )


def aguila():
    # Águila (pigargo americano, medido sobre input/3d/aguila): cuerpo y alas
    # pardo muy oscuro con bordes de pluma algo más claros; cabeza y cuello
    # BLANCOS hasta la base del cuello, cola blanca y ancha que cae hacia la
    # percha; pico grande y ganchudo, cera y pico amarillos; iris amarillo
    # pálido; calzas oscuras y tarso desnudo amarillo con garras negras.
    blanco, oscuro, borde, amarillo = "ece8de", "2a1d15", "5a4232", "e2b22c"

    def marcas(g):
        P, eje, C2, lc = g["P"], g["eje"], g["C2"], g["lc"]
        return dict(
            torso=[Capa(Plano(eje(0, 0.18), (0, -1, 0)), oscuro, 0.12, 0.5),          # lomo
                   Plumas(dir=mul(g["largo"], -1), tam=(0.1, 0.09), fuerza=0.8, borde=borde)],
            cabeza=[Capa(Plano(P(0.3, 0.27), (-0.6, -1, 0)), blanco, 0.04),          # cuello blanco
                    Capa(Elip(P(0.76, 0.49), (0.125, 0.14, 0.08)), amarillo, 0.008),  # el pico, amarillo
                    Capa(Elip(P(0.6, 0.56), (0.06, 0.02, 0.3), rot=(0, 0, -14)), "d6d0c4", 0.02, 0.6),  # ceja
                    Plumas(dir=(-0.6, -1, 0), tam=(0.07, 0.06), fuerza=0.3, centro=P(0.45, 0.45), radio=0.14,
                           region=Elip(P(0.4, 0.42), (0.2, 0.3, 0.3)))],
            patas=[Capa(Plano(P(0.03, -0.2), (0, 1, 0)), amarillo, 0.03, 0.95)],    # tarso desnudo
            cola=[Capa(Elip(C2(0.4 * lc, 0), (2.0, 2.0, 2.0)), blanco, 0.01),
                  Capa(Elip(C2(0.02 * lc, 0), (0.12, 0.1, 0.3)), "cfc8b8", 0.05, 0.5),  # base algo gris
                  Plumas(dir=g["u"], tam=(0.5, 0.07), fuerza=0.35, centro=C2(0, 0), lat=(0, 0, 1))],
            extra=[*g["plumas_ala"](borde)])

    return ave(oscuro, "33241a", blanco, amarillo, amarillo, oscuro, "1a120d",
               garras="141414", iris="eee2a0", ala="ancha", calza=oscuro, tarso_plumado=False,
               pico=1.18, ceja=1.2, cola_larga=1.05, cere=amarillo, pico_punta="d49a1c",
               remeras="1a120d", marcas=marcas)

def halcon():
    # Halcón peregrino: dorso gris pizarra, capucha negruzca con bigotera ancha,
    # mejilla y garganta blancas, pecho crema con motas, vientre y flancos
    # barrados, cola barrada con punta clara, cera y anillo ocular amarillos,
    # tarso desnudo amarillo y ala larga en punta con el envés claro barrado.
    crema, barra, blanco, amarillo = "e8dcc4", "3a3c46", "f2ede2", "f0c840"

    def marcas(g):
        P, eje, W, C2, lc, ojo = g["P"], g["eje"], g["W"], g["C2"], g["lc"], g["ojo"]
        A, rx = g["A"], 90 - math.degrees(g["e"])
        return dict(
            torso=[Capa(Plano(eje(0, 0.2), (0, -1, 0)), "445064", 0.12, 0.5),        # lomo más oscuro
                   Plumas(dir=mul(g["largo"], -1), tam=(0.09, 0.08), fuerza=0.6, borde="75839a",
                          region=Plano(eje(0, 0.0), (0, -1, 0))),
                   # barras del vientre y flancos (perpendiculares al eje)
                   *[Capa(Elip(eje(t, -0.24), (0.011, 0.26, 0.6), rot=(0, 0, A)), barra, 0.016, 0.7)
                     for t in (0.08, 0.02, -0.04, -0.1, -0.16, -0.22, -0.28, -0.34)],
                   # motas del pecho
                   Moteado(escala=0.03, fuerza=0.4, col=barra,
                           region=Elip(eje(0.24, -0.14), (0.14, 0.2, 0.6), rot=(0, 0, A)))],
            cabeza=[Capa(Elip(P(0.54, 0.42), (0.085, 0.085, 0.3), rot=(0, 0, -20)), blanco, 0.025),   # mejilla
                    Capa(Elip(P(0.62, 0.4), (0.13, 0.07, 0.3)), blanco, 0.03),                        # barbilla
                    Capa(Elip(P(0.46, 0.36), (0.1, 0.1, 0.3)), crema, 0.05)],                         # garganta
            patas=[*[Capa(Elip(P(0.02, y), (0.2, 0.008, 0.2)), barra, 0.012, 0.6)
                     for y in (-0.03, -0.07, -0.11, -0.15)]],
            cola=[*[Capa(Elip(C2(l * lc, 0), (0.012, 0.3, 0.4), rot=(0, 0, 28)), barra, 0.016, 0.6)
                    for l in (0.22, 0.34, 0.46, 0.58, 0.7, 0.82)],
                  Capa(Plano(C2(0.93 * lc, 0), mul(g["u"], -1)), "d8d0c0", 0.03, 0.9)],             # punta clara
            extra=[*g["plumas_ala"]("75839a", 0.6)])

    out = ave("4e5a6c", crema, "262a32", "4c5262", "eec84a", "4a5466", "262a32",
              bigotera="1c1e24", garras="1a1a1e", iris="2a1a12", ala="aguda", calza=crema,
              pico=0.82, ceja=0.6, cola_larga=0.88, cere=amarillo, anillo=amarillo, pico_punta="1e2026",
              remeras="3a4252", marcas=marcas)
    return out


def topo():
    # Topo europeo: cilindro bajo y macizo (alto ≈ 0,3 del largo), sin cuello:
    # la cabeza es un cono que sigue la línea del cuerpo hasta un hocico largo,
    # fino y rosado. Hombros anchos (músculos de cavar), ancas redondeadas,
    # vientre casi a ras de suelo. Manos-pala enormes, con la palma hacia
    # fuera y atrás y cinco uñas claras; patas traseras pequeñas y rosadas;
    # cola corta en maza. Pelaje aterciopelado gris pizarra casi negro, con el
    # vientre algo más pardo; ojos diminutos escondidos en el pelo.
    piel, lomo_c, panza = "3c3b40", "2e2d32", "57514d"
    rosa, rosa_osc, una = "d8968f", "b0706c", "ece3cf"

    # Mano-pala, en local de la pata (origen = cadera (0.45, -0.2, 0.2)): plano
    # de la palma mirando hacia fuera y atrás, dedos hacia delante, fuera y algo
    # abajo. La pata se replica: las traseras también llevan pala.
    n_palma = norm((-0.45, 0.05, 0.89))
    u = norm((0.85, -0.3, 0.43))                       # dirección de los dedos
    u = norm(sub(u, mul(n_palma, dot(u, n_palma))))
    v = cross(n_palma, u)                              # "arriba" en la palma
    cm = (0.17, 0.03, 0.17)                            # centro de la mano

    def pm(a, b):
        return add(cm, add(mul(u, a), mul(v, b)))

    # palma: muñeca estrecha detrás y borde delantero ancho festoneado en cinco
    # dedos cortos (el suavizado los redondea); las uñas, claras, van pintadas
    palma = [pm(-0.12, -0.07), pm(0.0, -0.145), pm(0.15, -0.15), pm(0.19, -0.115), pm(0.15, -0.075),
             pm(0.205, -0.045), pm(0.16, -0.01), pm(0.215, 0.025), pm(0.16, 0.06), pm(0.205, 0.095),
             pm(0.15, 0.125), pm(0.185, 0.16), pm(0.12, 0.175), pm(0.0, 0.16), pm(-0.12, 0.08)]

    def contrasombra():
        return [vientre(-0.12, panza, 0.12), lomo(0.16, lomo_c, 0.14, 0.8)]

    return dict(
        torso=[Elip((-0.12, 0.03, 0), (0.62, 0.3, 0.32), piel, suave=0),
               Elip((-0.45, 0.04, 0), (0.3, 0.28, 0.29), piel, suave=0.15),      # ancas altas y redondas
               Elip((0.22, -0.03, 0), (0.36, 0.27, 0.33), piel, suave=0.16),     # hombros anchos
               Cono((0.3, -0.035, 0), (0.72, -0.035, 0), 0.27, 0.13, piel, suave=0.12),   # se afila hacia la cabeza
               Elip((-0.02, -0.13, 0), (0.5, 0.16, 0.27), piel, suave=0.12)],    # vientre plano
        # cabeza = cono que continúa el afilado del torso (misma pendiente, sin
        # cuello ni escalón); mandíbula y rinario fundidos
        cabeza=[Cono((0.58, -0.035, 0), (1.05, -0.06, 0), 0.18, 0.04, piel, suave=0),
                Elip((0.8, -0.1, 0), (0.17, 0.05, 0.09), piel, suave=0.08),           # mandíbula
                Elip((1.08, -0.058, 0), (0.05, 0.034, 0.034), rosa, suave=0.04),      # rinario
                *ojos((0.83, 0.02, 0.094), 0.011, iris="1a1a1e", dir=(0.3, 0.2, 1))],
        pata=[*cadena([(0.02, 0.07, 0.02), pm(-0.09, 0.0)], [0.08, 0.065], piel),
              Lamina(palma, 0.07, rosa, curva=0.012, suave=0.05)],
        # cola corta en maza, algo levantada
        cola=[*cadena([(-0.62, 0.07, 0), (-0.74, 0.12, 0), (-0.85, 0.19, 0)], [0.034, 0.05, 0.032], piel,
                      suave=0.05)],
        extra=[],
        pintura=dict(
            torso=[*contrasombra(), Pelaje(dir=(-1, -0.25, 0), largo=0.14, ancho=0.035, fuerza=0.24)],
            cabeza=[*contrasombra(),
                    # el hocico pasa del pelo a la piel rosada
                    Capa(Elip((1.07, -0.058, 0), (0.09, 0.07, 0.08)), rosa, 0.04),
                    Capa(Elip((1.125, -0.06, 0), (0.012, 0.012, 0.035)), rosa_osc, 0.012),   # narinas
                    Capa(Elip((0.92, -0.1, 0), (0.12, 0.008, 0.6), rot=(0, 0, 8)), "1e1a1e", 0.01, 0.7),
                    Pelaje(dir=(-1, -0.1, 0), largo=0.14, ancho=0.035, fuerza=0.22, region=Plano((0.98, 0, 0), (1, 0, 0)))],
            patas=[Capa(Plano(pm(0.15, 0.0), mul(u, -1)), una, 0.03),                  # uñas claras
                   # surcos entre los dedos (atraviesan la palma de lado a lado)
                   *[Capa(elip_entre(pm(0.1, b), pm(0.26, b), 0.07, 0.008, rosa_osc), rosa_osc, 0.012, 0.85)
                     for b in (-0.095, -0.028, 0.043, 0.11)],
                   Capa(Plano(pm(-0.1, 0.0), u), piel, 0.04),                         # pelo de la muñeca
                   Moteado(escala=0.04, fuerza=0.08)],
            cola=[Capa(Elip((-0.87, 0.2, 0), (0.05, 0.05, 0.06)), aclarar(piel, 0.2), 0.04, 0.5),
                  Pelaje(dir=(-1, -0.25, 0), largo=0.1, ancho=0.035, fuerza=0.3)]),
        anclas=dict(cabeza=(0.6, -0.035, 0), cola=(-0.64, 0.07, 0), dorso=(-0.1, 0.32, 0),
                    pecho=(0.46, -0.14, 0.24), cadera=(0.45, -0.2, 0.2), cadera2=(-0.1, -0.2, 0.2),
                    lado=(-0.05, 0.04, 0.32), cabeza_top=(0.72, 0.13, 0)),
    )


def rata_topo():
    # Rata topo desnuda: cuerpo rechoncho de lomo arqueado, sin cuello marcado,
    # con la piel suelta en pliegues verticales (rollos apretados tras la
    # cabeza). Cabeza grande, redonda y roma, nariz rosa de cerdito y labios que
    # cierran DETRÁS de los incisivos: los de arriba largos, los de abajo apenas
    # asoman. Ojos diminutos, un simple orificio por oreja. Patas cortas de
    # dedos largos y cola gruesa en la base que cae curvada. Color: rosa pálido,
    # malva en los pliegues, crema en las crestas y lomo salpicado de ocre.
    piel, panza, ocre = "e6b9ae", "efc3b8", "c8936f"
    pliegue, cresta, malva = "a8747c", "f8e0cf", "b592a0"
    nariz, hocico, encia = "dd8c92", "e3b49a", "7a3f42"
    diente = "f3e0b4"

    class Pliegues:
        """Arrugas transversales: surco malva y cresta clara, de trazo irregular,
        más juntas a partir de `x_cuello`; un segundo juego en diagonal las cruza."""
        def __init__(self, paso=0.088, paso_cuello=0.066, x_cuello=0.28, fuerza=1.0, eje=0, region=None):
            self.paso, self.paso_cuello, self.x_cuello = paso, paso_cuello, x_cuello
            self.fuerza, self.eje, self.region = fuerza, eje, region

        def aplicar(self, p, rgb):
            if self.region is not None and self.region.d(p) > 0:
                return rgb
            x, y, z = p[self.eje], p[1 - self.eje], abs(p[2])
            q = (x, y, z)
            s = x + 0.17 * (M.ruido(q, 0.26) - 0.5) + 0.07 * (M.ruido(q, 0.1) - 0.5) - 0.1 * y
            c = self.x_cuello
            fase = s / self.paso if s < c else c / self.paso + (s - c) / self.paso_cuello
            t = fase - math.floor(fase)
            k = self.fuerza * max(0.12, min(1.0, 2.4 * M.ruido(q, 0.15) - (0.6 if s < c else 0.25)))   # trazo a tramos
            rgb = mezclar(rgb, M.color(pliegue), min(1.0, max(0.0, 1 - min(t, 1 - t) / 0.24) * 0.7 * k))
            rgb = mezclar(rgb, M.color(cresta), min(1.0, max(0.0, 1 - abs(t - 0.42) / 0.26) * 0.6 * k))
            d = (0.75 * x + 0.65 * y + 0.06 * M.ruido(q, 0.12)) / 0.105
            d -= math.floor(d)
            return mezclar(rgb, M.color(malva), max(0.0, 1 - min(d, 1 - d) / 0.2) * 0.35 * self.fuerza * M.ruido(q, 0.11))

    # incisivos: tubos explícitos (en SDF son demasiado finos para la rejilla)
    ejes_d = [(pts, rad) for z in (0.021, -0.021)
              for pts, rad in (([(1.05, -0.1, z), (1.11, -0.18, z), (1.11, -0.275, z)], [0.028, 0.027, 0.02]),
                               ([(1.02, -0.2, z), (1.07, -0.235, z), (1.085, -0.25, z)], [0.022, 0.02, 0.015]))]
    dientes = [tubo(pts, rad, diente, lados=5, aplanar=0.7) for pts, rad in ejes_d]
    # la pintura de la cabeza también tiñe mallas grandes: marfil solo sobre cada diente
    pinta_d = [Capa(Elip((1.12, -0.2, 0), (0.055, 0.12, 0.052)), diente, 0.004),
               Capa(Elip((1.075, -0.245, 0), (0.035, 0.025, 0.06)), diente, 0.004)]
    ojo = (0.925, 0.075, 0.168)
    dedos = [Cono((0.1, -0.268, 0.05 + dz * 0.6), (0.205 - abs(dz) * 0.5, -0.276, 0.05 + dz * 1.5), 0.026, 0.017,
                  panza, suave=0.015) for dz in (-0.04, 0.0, 0.04)]
    return dict(
        torso=[Elip((-0.06, 0.04, 0), (0.54, 0.33, 0.29), piel, suave=0),                 # lomo arqueado
               Elip((0.36, -0.04, 0), (0.32, 0.25, 0.265), piel, suave=0.12),            # hombros
               Elip((-0.42, -0.05, 0), (0.28, 0.25, 0.26), piel, suave=0.12),            # ancas
               *[Elip((-0.42, -0.16, 0.16 * s), (0.17, 0.14, 0.1), piel, suave=0.08) for s in (1, -1)],  # muslos
               Cono((0.4, -0.04, 0), (0.58, -0.04, 0), 0.235, 0.22, piel, suave=0.1),     # cuello
               # rollos de piel tras la cabeza y bajo el vientre
               *[Elip((x, -0.045, 0), (0.034, r, r * 1.04), piel, rot=(0, 0, 8), suave=0.03)
                 for x, r in ((0.34, 0.285), (0.46, 0.278), (0.58, 0.262))],
               *[Elip((x, -0.2, 0), (0.07, 0.08, 0.22), piel, suave=0.06) for x in (0.14, -0.04, -0.22)]],
        cabeza=[Elip((0.78, -0.035, 0), (0.24, 0.215, 0.22), piel, suave=0),
                Elip((0.85, 0.02, 0), (0.17, 0.15, 0.17), piel, suave=0.08),             # frente redonda
                Elip((0.82, -0.11, 0), (0.16, 0.13, 0.215), piel, suave=0.08),           # maseteros
                Elip((0.97, -0.06, 0), (0.12, 0.125, 0.145), hocico, suave=0.06),        # hocico romo
                *[Elip((1.03, -0.115, 0.06 * s), (0.06, 0.065, 0.06), hocico, suave=0.03)  # belfos
                  for s in (1, -1)],
                Elip((1.085, -0.025, 0), (0.032, 0.034, 0.05), nariz, suave=0.025),      # nariz
                Elip((0.97, -0.205, 0), (0.08, 0.04, 0.085), piel, suave=0.03),          # mentón
                *dientes,
                *ojos(ojo, 0.014, iris="20202a", dir=(0.45, 0.2, 1))],
        pata=[*cadena([(0, 0.03, 0), (-0.02, -0.11, 0.03), (0.0, -0.235, 0.045)], [0.095, 0.064, 0.042], piel),
              Elip((0.06, -0.262, 0.05), (0.08, 0.024, 0.05), panza, suave=0.03), *dedos],
        cola=[*cadena([(-0.6, -0.08, 0), (-0.76, -0.11, 0), (-0.87, -0.2, 0), (-0.91, -0.31, 0), (-0.85, -0.39, 0)],
                      [0.07, 0.05, 0.04, 0.032, 0.02], piel, suave=0.04)],
        extra=[],
        pintura=dict(
            torso=[vientre(-0.16, panza, 0.14), lomo(0.2, "d9ab98", 0.16, 0.7),
                   Moteado(escala=0.13, fuerza=0.5, col=malva),
                   Moteado(escala=0.07, fuerza=0.75, col=ocre, region=Plano((0, 0.17, 0), (0, -1, 0))),
                   Pliegues()],
            cabeza=[vientre(-0.14, panza, 0.1), lomo(0.1, "e8c3ab", 0.12, 0.7),
                    Moteado(escala=0.09, fuerza=0.35, col=malva),
                    Capa(Elip((1.04, -0.1, 0), (0.1, 0.11, 0.16)), hocico, 0.05, 0.7),
                    Moteado(escala=0.045, fuerza=0.4, col="c4805a", region=Plano((0.98, 0, 0), (-1, 0, 0))),
                    Capa(Plano((0.76, 0, 0), (1, 0, 0)), piel, 0.06, 0.4),
                    Pliegues(fuerza=0.35, region=Plano((0.95, 0, 0), (1, 0, 0))),
                    Pliegues(fuerza=0.8, region=Plano((0.72, 0, 0), (1, 0, 0))),
                    # párpado malva, orificio del oído y surco de la mejilla
                    *[Capa(Elip((ojo[0], ojo[1], ojo[2] * s), (0.045, 0.036, 0.06)), malva, 0.025, 0.75) for s in (1, -1)],
                    *borde_ojo(ojo, 0.013, "4a343c"),
                    Capa(Elip((0.78, 0.07, 0), (0.026, 0.028, 0.6)), cresta, 0.012, 0.8),
                    Capa(Elip((0.78, 0.07, 0), (0.012, 0.014, 0.6)), pliegue, 0.01),
                    Capa(Elip((0.9, -0.08, 0), (0.012, 0.1, 0.6), rot=(0, 0, 14)), pliegue, 0.02, 0.6),
                    # nariz, narinas y boca
                    Capa(Elip((1.1, -0.02, 0), (0.05, 0.042, 0.06)), nariz, 0.02),
                    *[Capa(Elip((1.115, -0.03, 0.02 * s), (0.03, 0.012, 0.009)), encia, 0.006) for s in (1, -1)],
                    Capa(Elip((0.99, -0.175, 0), (0.1, 0.012, 0.6), rot=(0, 0, 6)), encia, 0.012, 0.7),
                    Capa(Elip((1.06, -0.17, 0), (0.06, 0.04, 0.055)), encia, 0.012, 0.85),
                    *pinta_d],
            patas=[Capa(Plano((0, -0.22, 0), (0, 1, 0)), "f2c9bf", 0.06),
                   Pliegues(paso=0.07, x_cuello=9, fuerza=0.7, eje=1),
                   Capa(Elip((0.2, -0.275, 0.05), (0.03, 0.03, 0.12)), cresta, 0.02, 0.9)],  # uñas
            cola=[Moteado(escala=0.07, fuerza=0.3, col=malva), Pliegues(paso=0.07, x_cuello=9, fuerza=0.55)]),
        anclas=dict(cabeza=(0.6, -0.04, 0), cola=(-0.64, -0.08, 0), dorso=(0, 0.36, 0),
                    cadera=(0.5, -0.19, 0.17), cadera2=(0.0, -0.19, 0.2), pecho=(0.5, -0.17, 0.2),
                    lado=(0, 0.04, 0.28), cabeza_top=(0.82, 0.17, 0)),
        extra_modo="dorso",
        foco=dict(cabeza=(Elip((1.0, -0.05, 0), (0.2, 0.26, 0.24)), 5.0)),
        presupuesto=dict(cabeza=(380, 200)),
    )


def pinguino():
    # Pingüino emperador: ~1,15 m de alto, cuerpo fusiforme erguido con el
    # vientre bajo y abombado (forma de pera), lomo casi recto; cabeza pequeña
    # (~1/5 del alto) sobre un cuello grueso, pico largo, fino y algo curvado;
    # aletas estrechas que cuelgan hasta media altura; pies cortos y cola rígida
    # que apoya en el suelo (trípode). Color: cabeza negra, lomo gris pizarra,
    # frente blanco con el pecho alto amarillo pálido, manchas auriculares
    # naranja-dorado en coma y placa rosa-anaranjada en la mandíbula.
    negro, pizarra, blanco = "17191f", "343b47", "f2f2ee"
    oreja, pecho_am, placa, pie = "eea43a", "f4d88e", "e2876a", "26252a"

    def frente(y_tope):
        """Frente blanco con el límite algo inclinado (más ancho abajo) + pecho
        amarillo pálido; `y_tope` corta el blanco por arriba (cabeza)."""
        return [Capa(Plano((0.1, 0, 0), (-1, 0.15, 0)), blanco, 0.035),
                Capa(Plano((0, y_tope, 0), (0, -1, 0)), negro, 0.04),
                Capa(Elip((0.3, 0.52, 0), (0.2, 0.2, 0.6)), pecho_am, 0.12, 0.8),
                Capa(Elip((0.2, 0.62, 0), (0.12, 0.12, 0.6)), pecho_am, 0.06, 0.85)]

    return dict(
        torso=[Elip((0, -0.05, 0), (0.72, 0.4, 0.36), pizarra, rot=(0, 0, 90), suave=0),
               Elip((0.07, -0.32, 0), (0.42, 0.38, 0.35), pizarra, rot=(0, 0, 90), suave=0.15),
               Elip((0.05, 0.3, 0), (0.3, 0.3, 0.29), pizarra, rot=(0, 0, 90), suave=0.12)],
        # cuello grueso que nace dentro del torso (sin escalón) + cráneo + pico SDF
        cabeza=[Cono((0.02, 0.47, 0), (0.06, 0.8, 0), 0.2, 0.15, negro, suave=0),
                Elip((0.07, 0.87, 0), (0.17, 0.145, 0.14), negro, suave=0.1),
                Elip((0.16, 0.875, 0), (0.1, 0.075, 0.085), negro, suave=0.06),
                elip_entre((0.17, 0.88, 0), (0.36, 0.855, 0), 0.03, 0.04, negro, suave=0.04),
                Cono((0.3, 0.858, 0), (0.46, 0.81, 0), 0.028, 0.011, negro, suave=0.03),
                *ojos((0.15, 0.905, 0.128), 0.02, iris="3a2418", dir=(0.3, 0.1, 1))],
        # UN pie en local: tarso corto + planta + tres dedos hacia delante
        pata=[*cadena([(0, 0.02, 0), (0.03, -0.07, 0)], [0.06, 0.045], pie),
              Elip((0.08, -0.085, 0), (0.1, 0.028, 0.065), pie, suave=0.04),
              *[c for dz in (-0.05, 0.0, 0.05)
                for c in cadena([(0.1, -0.09, dz), (0.21, -0.098, dz * 1.6)], [0.026, 0.014], pie, suave=0.03)]],
        # cola rígida en cuña que toca el suelo
        cola=[Elip((-0.24, -0.6, 0), (0.08, 0.05, 0.07), pizarra, suave=0),
              Lamina([(-0.2, -0.57, 0.07), (-0.38, -0.76, 0.06), (-0.45, -0.83, 0.0),
                      (-0.38, -0.76, -0.06), (-0.2, -0.57, -0.07)], 0.05, negro, agudos=(2,), suave=0.05)],
        # aleta (+Z; se refleja): estrecha, borde de ataque convexo, cuelga hacia atrás
        extra=[Lamina([(0.09, 0.37, 0.268), (0.1, 0.18, 0.325), (0.05, -0.08, 0.403), (-0.06, -0.32, 0.475),
                       (-0.1, -0.12, 0.415), (-0.12, 0.12, 0.343), (-0.08, 0.33, 0.28)],
                      0.045, pizarra, agudos=(3,), curva=0.012)],
        pintura=dict(
            torso=[lomo(0.55, negro, 0.12, 0.8), *frente(2.0),
                   Plumas(dir=(0, -1, 0), tam=(0.08, 0.07), fuerza=0.28, radio=0.35)],
            cabeza=[*frente(0.7),
                    # mancha auricular en coma: ancha tras el ojo, baja por el cuello
                    Capa(Elip((-0.01, 0.835, 0), (0.07, 0.075, 0.6)), oreja, 0.03),
                    Capa(Elip((0.04, 0.75, 0), (0.048, 0.1, 0.6), rot=(0, 0, 28)), oreja, 0.03),
                    Capa(Elip((0.12, 0.665, 0), (0.03, 0.065, 0.6), rot=(0, 0, 60)), oreja, 0.04, 0.7),
                    # placa de la mandíbula inferior
                    Capa(Elip((0.31, 0.832, 0), (0.12, 0.012, 0.6), rot=(0, 0, -9)), placa, 0.012),
                    Plumas(dir=(-0.4, -1, 0), tam=(0.06, 0.055), fuerza=0.25, radio=0.16, region=Plano((0.14, 0, 0), (1, 0, 0)))],
            cola=[Moteado(escala=0.06, fuerza=0.06)],
            patas=[Escamas(tam=0.045, fuerza=0.4)],
            # punta más oscura (el envés no se puede pintar aparte: las dos caras
            # de una lámina casi vertical comparten la carta ±Z del atlas)
            extra=[Capa(Elip((-0.06, -0.3, 0.47), (0.1, 0.12, 0.1)), negro, 0.06, 0.8),
                   Plumas(dir=(0, -1, 0), tam=(0.07, 0.06), fuerza=0.35, lat=(1, 0, 0))]),
        anclas=dict(cabeza=(0.03, 0.6, 0), cola=(-0.22, -0.6, 0), dorso=(-0.36, 0.1, 0),
                    lado=(0.0, 0.36, 0.3), cadera2=(0.05, -0.72, 0.15), cadera=(0.15, -0.6, 0.15),
                    pecho=(0.3, 0.1, 0.15), cabeza_top=(0.07, 1.0, 0)),
        extra_modo="lado+par",
    )


def fenec():
    # Fénec: el zorro más pequeño. Cuerpo ~2,5 veces su alto a la cruz, pecho
    # hondo y vientre recogido, patas finas (lo visible ≈ el alto del cuerpo),
    # cabeza pequeña de hocico fino y ojos grandes; orejas enormes (más altas
    # que la cabeza, abiertas ~30º) en cuchara; cola tupida de ~3/4 del cuerpo,
    # baja. Color: crema-arena con el lomo algo más rojizo, vientre, garganta y
    # cara blancos, lágrima oscura del ojo al hocico, nariz negra, interior de
    # la oreja blanco-rosado y cola con mancha oscura en la base y punta negra.
    arena, lomo_c, blanco, negro = "dbb88a", "c49c6c", "f5ede0", NEGRO
    rosa, pelo_or, lagrima = "e2a596", "f1e2d2", "7a5034"

    # Oreja del lado +Z: marco base B, eje A (arriba, fuera, algo atrás),
    # normal N (abre hacia delante-fuera) y ancho W. La cabeza no se refleja:
    # la oreja -Z es su espejo (lado = -1).
    B = (0.62, 0.41, 0.08)
    A = norm((-0.08, 0.85, 0.45))
    N = norm(sub((1.0, 0.0, 1.0), mul(A, dot((1.0, 0.0, 1.0), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.12, 0.0), (-0.135, 0.12), (-0.11, 0.27), (-0.06, 0.42), (0.0, 0.52),
                    (0.06, 0.42), (0.11, 0.27), (0.135, 0.12), (0.12, 0.0)]

    def espejo(p, lado):
        return (p[0], p[1], p[2] * lado)

    def contorno(esc=1.0, dn=0.0, lado=1):
        """Puntos 3D del contorno de la oreja (escalado hacia su centro y
        desplazado `dn` a lo largo de N: regiones de pintura de la cara interior)."""
        cx = sum(t for t, _ in perfil_oreja) / len(perfil_oreja)
        cy = sum(s for _, s in perfil_oreja) / len(perfil_oreja)
        return [espejo(add(B, add(add(mul(W, cx + (t - cx) * esc), mul(A, cy + (s - cy) * esc)), mul(N, dn))), lado)
                for t, s in perfil_oreja]

    def curva(lado):
        """Cuchara: el centro se hunde hacia atrás (-N), sea cual sea el giro del contorno."""
        return 0.012 if dot(Lamina(contorno(lado=lado), 0.065, arena).n, espejo(N, lado)) < 0 else -0.012

    def oreja(lado):
        return Lamina(contorno(lado=lado), 0.065, arena, agudos=(4,), curva=curva(lado), suave=0.03)

    def pintura_oreja(lado):
        def cara_interior(esc, col, borde, fuerza=1.0):
            return Capa(Lamina(contorno(esc, 0.026, lado), 0.036, col, curva=curva(lado)), col, borde, fuerza)
        return [cara_interior(0.82, pelo_or, 0.02), cara_interior(0.55, rosa, 0.03, 0.75),
                Capa(Elip(espejo(add(B, mul(A, 0.5)), lado), (0.08, 0.08, 0.08)), lomo_c, 0.05, 0.6)]  # punta

    return dict(
        torso=[Elip((0, 0.04, 0), (0.5, 0.2, 0.19), arena, suave=0),
               Elip((0.3, 0.0, 0), (0.27, 0.25, 0.21), arena, suave=0.12),      # pecho hondo
               Elip((-0.36, 0.05, 0), (0.26, 0.23, 0.2), arena, suave=0.12),    # ancas
               Elip((0.3, 0.12, 0), (0.18, 0.13, 0.17), arena, suave=0.1)],     # cruz/escápulas
        cabeza=[Cono((0.38, 0.08, 0), (0.6, 0.3, 0), 0.15, 0.11, arena, suave=0),   # cuello
                Elip((0.66, 0.34, 0), (0.15, 0.13, 0.135), arena, suave=0.08),     # cráneo
                Elip((0.7, 0.29, 0), (0.12, 0.09, 0.14), arena, suave=0.08),       # mejillas
                Cono((0.76, 0.31, 0), (0.95, 0.262, 0), 0.075, 0.028, arena, suave=0.06),  # hocico
                Elip((0.82, 0.25, 0), (0.1, 0.04, 0.05), arena, suave=0.05),       # mandíbula
                oreja(1), oreja(-1),
                *ojos((0.8, 0.345, 0.093), 0.032, iris="4a2c16", pupila="vertical", dir=(0.35, 0.1, 1))],
        pata=[*cadena([(0, 0.04, 0), (0.0, -0.24, 0), (-0.01, -0.44, 0)], [0.075, 0.045, 0.036], arena),
              Elip((0.03, -0.465, 0), (0.06, 0.032, 0.045), mezclar(M.color(arena), M.color(pelo_or), 0.6), suave=0.04)],
        cola=[*cadena([(-0.48, 0.1, 0), (-0.68, 0.04, 0), (-0.88, -0.06, 0), (-1.08, -0.13, 0), (-1.24, -0.15, 0)],
                      [0.05, 0.07, 0.105, 0.1, 0.06], arena, suave=0.06),
              Elip((-0.95, -0.09, 0), (0.2, 0.11, 0.11), arena, rot=(0, 0, 18), suave=0.08)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.12, lomo_c, 0.12, 0.8), vientre(-0.1, blanco, 0.08),
                   Capa(Elip((0.52, -0.04, 0), (0.1, 0.2, 0.6)), blanco, 0.08, 0.85),   # pecho
                   Pelaje(dir=(-1, -0.25, 0), largo=0.16, ancho=0.035, fuerza=0.2)],
            cabeza=[lomo(0.42, lomo_c, 0.06, 0.6),
                    Capa(Plano((0.62, 0.17, 0), (-0.55, 1, 0)), blanco, 0.05),   # garganta
                    Capa(Elip((0.84, 0.33, 0), (0.06, 0.035, 0.6)), blanco, 0.03, 0.7),
                    # lágrima: del lagrimal hacia la comisura
                    Capa(Elip((0.86, 0.3, 0), (0.06, 0.008, 0.6), rot=(0, 0, -35)), lagrima, 0.015, 0.8),
                    Capa(Elip((0.86, 0.245, 0), (0.1, 0.006, 0.6), rot=(0, 0, -8)), lagrima, 0.012, 0.8),  # boca
                    Capa(Elip((0.955, 0.262, 0), (0.035, 0.035, 0.04)), negro, 0.012),                  # nariz
                    *pintura_oreja(1), *pintura_oreja(-1),
                    *borde_ojo((0.8, 0.345, 0.093), 0.026),
                    Pelaje(dir=(-1, -0.3, 0), largo=0.12, ancho=0.035, fuerza=0.12, region=Plano((0.8, 0, 0), (1, 0, 0)))],
            patas=[Capa(Plano((0, -0.34, 0), (0, 1, 0)), pelo_or, 0.16, 0.6), Pelaje(dir=(0, -1, 0), largo=0.14, ancho=0.035, fuerza=0.14)],
            cola=[lomo(0.02, lomo_c, 0.1, 0.7),
                  Capa(Elip((-0.66, 0.12, 0), (0.05, 0.04, 0.05)), "5a3e2a", 0.03, 0.7),   # glándula
                  Capa(Elip((-1.27, -0.15, 0), (0.13, 0.13, 0.13)), negro, 0.06),           # punta negra
                  Pelaje(dir=(-1, -0.4, 0), largo=0.22, ancho=0.04, fuerza=0.28)]),
        anclas=dict(cabeza=(0.5, 0.18, 0), cola=(-0.5, 0.08, 0), dorso=(0, 0.24, 0),
                    cadera=(0.36, -0.1, 0.14), cadera2=(0.0, -0.1, 0.14), pecho=(0.4, -0.15, 0.14),
                    lado=(0, 0.05, 0.21), cabeza_top=(0.64, 0.46, 0)),
    )


def escorpion():
    paja, dorso, junta, claro = "cfae68", "8a6532", "4e3820", "e6d6a2"
    ambar, punta, dedo = "b07a38", "2e1c12", "4a2e1a"
    vesic, aguijon = "8e5630", "140e0a"          # vesícula rojiza, acúleo casi negro

    def seg(a, b, r, col, suave=0.02, k=0.62):
        """Elipsoide alargado de a a b (segmento de artrópodo): r = (ry, rz) de sección."""
        d = sub(b, a)
        lg = math.sqrt(dot(d, d))
        ry = -math.degrees(math.asin(d[2] / lg))
        rz = math.degrees(math.atan2(d[1], d[0]))
        return Elip(mul(add(a, b), 0.5), (lg * k, r[0], r[1]), col, rot=(0, ry, rz), suave=suave)

    # Mesosoma: 7 terguitos solapados, más anchos en el centro.
    xs = [0.06 - 0.155 * i for i in range(8)]                 # juntas de 0.06 a -1.025
    anchos = [0.25, 0.29, 0.31, 0.31, 0.29, 0.25, 0.2]
    altos = [0.115, 0.125, 0.13, 0.13, 0.125, 0.115, 0.1]
    tergos = [Elip(((xs[i] + xs[i + 1]) / 2, 0.01, 0), (0.1, altos[i], anchos[i]), paja, suave=0.025)
              for i in range(7)]

    # Metasoma: 5 segmentos arqueados sobre el lomo + vesícula + aguijón.
    p, pts = (-0.97, 0.05, 0), [(-0.97, 0.05, 0)]
    for lg, ang in ((0.2, 150), (0.22, 116), (0.235, 80), (0.25, 44), (0.27, 10)):
        a = math.radians(ang)
        p = (p[0] + lg * math.cos(a), p[1] + lg * math.sin(a), 0)
        pts.append(p)
    radios = [(0.075, 0.08), (0.072, 0.076), (0.07, 0.072), (0.068, 0.068), (0.062, 0.064)]
    cola = [seg(pts[i], pts[i + 1], radios[i], paja, suave=0 if i == 0 else 0.022, k=0.6) for i in range(5)]
    # Telson: vesícula bulbosa rojiza tras un cuello fino y aguijón (acúleo)
    # oscuro en garfio, tan largo como la vesícula, curvado hacia abajo-delante.
    # El acúleo es lo único explícito de la cola: una espina fina y curva que
    # el mallado SDF (rejilla de ~0,03 y 180 tris) redondeaba hasta perderla.
    # Nace dentro del cono en que se afila la vesícula y acaba en punta (radio
    # ~0): 40 tris. Radio < 0,03 a propósito: así no genera casco de contorno,
    # que se comería el del resto de la cola (y es casi negro: no le hace falta).
    v = add(pts[5], (0.1, -0.022, 0))
    cola += [Elip(v, (0.115, 0.08, 0.075), vesic, rot=(0, 0, -14), suave=0.03),
             # la vesícula se afila hacia la base del acúleo (sin muesca)
             Cono(add(v, (0.04, -0.015, 0)), add(v, (0.135, -0.06, 0)), 0.055, 0.03, vesic, suave=0.04),
             tubo([add(v, d) for d in ((0.09, -0.045, 0), (0.135, -0.062, 0), (0.18, -0.1, 0),
                                       (0.195, -0.165, 0), (0.18, -0.215, 0))],
                  [0.029, 0.029, 0.022, 0.012, 0.002], aguijon, lados=5, tapas=False)]

    # Pedipalpo (+Z; el montaje lo refleja): fémur, patela, mano gruesa y dos dedos.
    o = (0.52, -0.01, 0.17)
    codo = (0.62, 0.08, 0.42)
    muneca = (0.85, 0.07, 0.46)
    pinza = [*cadena([o, codo, muneca], [0.04, 0.036, 0.042], paja, suave=0.03),
             Elip((1.0, 0.055, 0.41), (0.16, 0.095, 0.12), paja, rot=(0, 18, 0), suave=0.05),   # mano
             # dedos en un plano algo inclinado (el móvil sube, el fijo baja):
             # de perfil también se lee la pinza abierta, no un pico
             *cadena([(1.1, 0.045, 0.34), (1.23, 0.028, 0.29), (1.34, 0.012, 0.23)],              # dedo fijo
                     [0.04, 0.03, 0.012], dedo, suave=0.03),
             *cadena([(1.1, 0.065, 0.43), (1.25, 0.082, 0.41), (1.36, 0.08, 0.32)],               # dedo móvil
                     [0.038, 0.029, 0.012], dedo, suave=0.03)]

    juntas_meso = [Capa(Elip((x, 0, 0), (0.014, 0.4, 0.6)), junta, 0.025, 0.75) for x in xs[1:7]]
    # bandas oscuras en las juntas del metasoma y en el cuello de la vesícula
    juntas_cola = [Capa(Elip(pts[i], (0.014, 0.14, 0.14),
                             rot=(0, 0, math.degrees(math.atan2(pts[min(i + 1, 5)][1] - pts[i - 1][1],
                                                                pts[min(i + 1, 5)][0] - pts[i - 1][0])))),
                        junta, 0.02, 0.8) for i in range(1, 6)]
    # pintura del telson (va DESPUÉS del lomo ámbar, que si no lo apaga):
    # vesícula rojiza que se oscurece hacia delante y acúleo casi negro
    telson = [Capa(Elip(v, (0.125, 0.09, 0.085), rot=(0, 0, -14)), vesic, 0.03),
              Capa(Plano(add(v, (0.07, -0.012, 0)), (-0.97, 0.24, 0)), oscurecer(vesic, 0.6), 0.05, 0.8),
              Capa(Plano(add(v, (0.112, -0.03, 0)), (-0.97, 0.24, 0)), aguijon, 0.025)]
    return dict(
        torso=[Elip((0.32, 0.03, 0), (0.3, 0.12, 0.25), paja, suave=0),     # prosoma
               *tergos],
        cabeza=[Elip((0.58, 0.04, 0), (0.17, 0.095, 0.2), paja, suave=0),     # borde del caparazón
                Elip((0.55, 0.1, 0), (0.07, 0.045, 0.06), paja, suave=0.05),  # tubérculo ocular
                Elip((0.75, 0.0, 0.055), (0.075, 0.045, 0.045), paja, suave=0.04),   # quelíceros
                Elip((0.75, 0.0, -0.055), (0.075, 0.045, 0.045), paja, suave=0.04),
                *ojos((0.565, 0.135, 0.034), 0.02, iris="2a1a1a", dir=(0.15, 0.9, 0.4))],
        pata=[*cadena([(0, 0, 0), (0.0, 0.12, 0.22), (0.0, 0.07, 0.38), (0.0, -0.2, 0.5)],
                      [0.038, 0.03, 0.025, 0.011], paja, suave=0.02)],
        cola=cola,
        extra=pinza,
        pintura=dict(
            torso=[vientre(-0.04, claro, 0.06), lomo(0.05, dorso, 0.07, 0.9), *juntas_meso,
                   Capa(Elip((0.32, 0.14, 0), (0.25, 0.04, 0.05)), junta, 0.05, 0.5),
                   Escamas(tam=0.05, fuerza=0.28), Moteado(0.06, 0.14)],
            cabeza=[vientre(0.0, claro, 0.05), lomo(0.08, dorso, 0.05, 0.8),
                    Capa(Elip((0.82, 0.0, 0), (0.05, 0.08, 0.3)), dedo, 0.03),     # puntas de quelíceros
                    Capa(Elip((0.55, 0.12, 0), (0.06, 0.04, 0.05)), junta, 0.03, 0.6),
                    Escamas(tam=0.045, fuerza=0.25), Moteado(0.05, 0.12)],
            cola=[*juntas_cola, lomo(0.6, ambar, 0.25, 0.7), *telson, Moteado(0.06, 0.1)],
            patas=[vientre(-0.1, aclarar(paja, 0.25), 0.06),
                   Capa(Elip((0, 0.07, 0.38), (0.04, 0.04, 0.03)), junta, 0.02, 0.6)],
            extra=[Capa(Elip(muneca, (0.03, 0.08, 0.08)), junta, 0.02, 0.6),
                   Capa(Elip((1.34, 0.05, 0.28), (0.07, 0.1, 0.12)), punta, 0.05, 0.8), Escamas(tam=0.05, fuerza=0.22), Moteado(0.05, 0.12)]),
        anclas=dict(cabeza=(0.55, 0.03, 0), cola=(-0.97, 0.05, 0), dorso=(-0.4, 0.13, 0),
                    lado=(-0.3, 0.04, 0.28), pecho=(0.52, -0.01, 0.17),
                    cadera=(0.3, -0.04, 0.17), cadera2=(-0.15, -0.04, 0.22),
                    cabeza_top=(0.57, 0.14, 0)),
        extra_modo="pecho+par",
    )


def lobo():
    # Lobo gris de pelaje de invierno: cuerpo robusto por el pelo denso, pecho
    # hondo, patas fuertes de pies grandes; cabeza ANCHA (collar de pelo en
    # cuello y mejillas) con frente amplia, hocico recto y fuerte de frente romo
    # y orejas cortas, gruesas y de punta redonda. Color: gris frío con el lomo
    # casi negro y mechones claros en los flancos; patas, vientre y pecho crema;
    # máscara clara (mejillas, hocico y sobre los ojos) bajo una frente oscura,
    # raya oscura del ojo a la mejilla, ojos ámbar y cola oscura.
    gris, silla, claro, crema = "7d7f84", "2f3136", "a9abb0", "ddd5c9"
    beis, negro = "a08a75", NEGRO

    # Oreja: marco base B (lado +Z), eje A (arriba, algo fuera), normal N (abre
    # hacia delante-fuera), ancho W. La de -Z, reflejada.
    B = (0.83, 0.365, 0.088)
    A = norm((-0.1, 0.92, 0.28))
    N = norm(sub((1.0, 0.0, 0.35), mul(A, dot((1.0, 0.0, 0.35), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.085, -0.02), (-0.082, 0.07), (-0.055, 0.15), (0.0, 0.195),
                    (0.055, 0.15), (0.082, 0.07), (0.085, -0.02)]

    def lam_oreja(s, k=1.0, fuera=0.0, grosor=0.065, col=gris):
        pts = [add(add(B, mul(N, fuera)), add(mul(W, t * k), mul(A, 0.02 + h * k))) for t, h in perfil_oreja]
        return Lamina([(x, y, z * s) for x, y, z in pts], grosor, col, suave=0.04)

    ojo = (0.985, 0.29, 0.08)
    torso = [Elip((-0.02, 0.04, 0), (0.6, 0.2, 0.185), gris, suave=0),                  # tronco
             Elip((0.36, -0.01, 0), (0.3, 0.27, 0.21), gris, suave=0.14),               # pecho hondo
             Elip((0.34, 0.13, 0), (0.25, 0.16, 0.19), gris, suave=0.12),               # cruz
             Elip((0.42, -0.19, 0), (0.18, 0.1, 0.13), gris, suave=0.1),                # pelo del pecho
             Elip((-0.44, 0.06, 0), (0.25, 0.2, 0.19), gris, rot=(0, 0, -5), suave=0.14),  # grupa
             *[Elip((-0.46, -0.05, 0.11 * s), (0.2, 0.2, 0.1), gris, suave=0.1)         # muslos
               for s in (1, -1)]]
    return dict(
        torso=torso,
        cabeza=[Cono((0.52, 0.08, 0), (0.78, 0.22, 0), 0.215, 0.165, gris, suave=0),      # cuello
                Elip((0.65, 0.12, 0), (0.17, 0.23, 0.205), gris, rot=(0, 0, 30), suave=0.1),  # collar de pelo
                *[Elip((0.8, 0.185, 0.115 * s), (0.085, 0.13, 0.08), gris, rot=(0, 0, 15), suave=0.05)  # patillas
                  for s in (1, -1)],
                Elip((0.86, 0.285, 0), (0.14, 0.125, 0.14), gris, suave=0.07),           # cráneo ancho
                Elip((0.935, 0.32, 0), (0.06, 0.035, 0.095), gris, suave=0.05),          # frente
                Cono((0.95, 0.245, 0), (1.13, 0.212, 0), 0.088, 0.06, crema, suave=0.05),  # caña del hocico
                *[Elip((1.125, 0.183, 0.027 * s), (0.06, 0.045, 0.038), crema, suave=0.03)  # belfos
                  for s in (1, -1)],
                Elip((1.04, 0.145, 0), (0.12, 0.036, 0.055), crema, suave=0.03),         # mandíbula
                Elip((1.185, 0.222, 0), (0.028, 0.028, 0.038), negro, suave=0.015),      # trufa
                lam_oreja(1), lam_oreja(-1),
                *ojos(ojo, 0.021, iris="c07a30", dir=(0.9, 0.12, 1))],
        # pata fuerte, digitígrada: brazo/muslo, caña, cuartilla y pie ancho
        pata=[*cadena([(0, 0.04, 0), (0.0, -0.22, 0), (-0.01, -0.46, 0), (0.02, -0.55, 0)],
                      [0.11, 0.072, 0.052, 0.05], gris),
              Elip((0.05, -0.572, 0), (0.08, 0.044, 0.064), crema, suave=0.04)],
        # cola muy tupida que cuelga casi recta
        cola=[*cadena([(-0.66, 0.12, 0), (-0.8, 0.04, 0), (-0.9, -0.12, 0), (-0.95, -0.3, 0), (-0.96, -0.42, 0)],
                      [0.05, 0.085, 0.1, 0.088, 0.045], gris, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.1, silla, 0.16, 0.7),                                          # manto
                   Capa(Elip((0.12, 0.02, 0), (0.07, 0.2, 0.6), rot=(0, 0, 20)), claro, 0.1, 0.7),  # mechones tras el hombro
                   Capa(Elip((-0.28, 0.0, 0), (0.06, 0.16, 0.6), rot=(0, 0, 20)), claro, 0.1, 0.5),
                   vientre(-0.12, crema, 0.12),
                   Capa(Elip((0.6, -0.1, 0), (0.1, 0.2, 0.6)), crema, 0.1, 0.7),          # pecho
                   Pelaje(dir=(-1, -0.55, 0), largo=0.24, ancho=0.042, fuerza=0.42)],
            cabeza=[Capa(Elip((0.6, 0.3, 0), (0.2, 0.16, 0.6)), silla, 0.12, 0.75),       # nuca
                    Capa(Elip((0.73, 0.0, 0), (0.16, 0.12, 0.6)), crema, 0.1, 0.6),       # collar, abajo
                    # máscara: todo lo que queda por debajo y delante del ojo
                    Capa(Elip((0.9, 0.16, 0), (0.13, 0.1, 0.6), rot=(0, 0, -12)), crema, 0.04),
                    Capa(Elip((1.09, 0.17, 0), (0.15, 0.1, 0.6)), crema, 0.03),
                    # frente oscura que baja en cuña entre los ojos, y caña beis
                    Capa(Elip((0.93, 0.37, 0), (0.1, 0.07, 0.11)), "55575c", 0.05, 0.85),
                    Capa(Elip((1.06, 0.285, 0), (0.12, 0.03, 0.04)), beis, 0.03, 0.8),
                    Capa(Elip((0.975, 0.335, 0.062), (0.03, 0.018, 0.026)), crema, 0.018),   # sobre los ojos
                    Capa(Elip((0.975, 0.335, -0.062), (0.03, 0.018, 0.026)), crema, 0.018),
                    # raya del ojo a la mejilla, que separa frente y máscara
                    Capa(Elip((0.9, 0.262, 0), (0.07, 0.012, 0.6), rot=(0, 0, 28)), silla, 0.02, 0.75),
                    Capa(Elip((0.76, 0.15, 0), (0.025, 0.12, 0.6), rot=(0, 0, 14)), silla, 0.04, 0.6),  # borde de la patilla
                    *[Capa(lam_oreja(s, grosor=0.1), "3b3d43", 0.02, 0.85) for s in (1, -1)],
                    *[Capa(lam_oreja(s, k=0.62, fuera=0.035, grosor=0.05), "b3a494", 0.025) for s in (1, -1)],
                    Pelaje(dir=(-1, -0.5, 0), largo=0.18, ancho=0.035, fuerza=0.34,
                           region=Plano((0.93, 0, 0), (1, 0, 0))),
                    *borde_ojo(ojo, 0.019),
                    Capa(Elip((1.09, 0.163, 0), (0.1, 0.007, 0.6), rot=(0, 0, 5)), negro, 0.01, 0.9),  # labios
                    Capa(Elip((1.175, 0.185, 0), (0.03, 0.025, 0.005)), negro, 0.01, 0.8),
                    Capa(Elip((1.195, 0.224, 0), (0.037, 0.032, 0.042)), negro, 0.01)],      # trufa
            patas=[Capa(Plano((0, -0.1, 0), (0, 1, 0)), crema, 0.2, 0.9),
                   Capa(Elip((-0.06, -0.25, 0), (0.03, 0.2, 0.1)), beis, 0.05, 0.5),
                   # alto de la cadera (oculto): comparte carta con el empeine
                   Capa(Elip((0.11, 0.1, 0), (0.08, 0.1, 0.2)), crema, 0.02),
                   Pelaje(dir=(0, -1, 0), largo=0.16, ancho=0.035, fuerza=0.16),
                   *[Capa(Elip((0.135, -0.59, dz), (0.025, 0.03, 0.004)), silla, 0.008, 0.85)   # dedos
                     for dz in (-0.022, 0.022)]],
            cola=[lomo(-0.2, silla, 0.3, 0.8),
                  Capa(Elip((-0.96, -0.44, 0), (0.14, 0.14, 0.14)), negro, 0.08, 0.9),     # punta negra
                  Pelaje(dir=(-0.4, -0.9, 0), largo=0.24, ancho=0.04, fuerza=0.42)]),
        anclas=dict(cabeza=(0.6, 0.12, 0), cola=(-0.66, 0.12, 0), dorso=(0.0, 0.23, 0),
                    cadera=(0.42, -0.12, 0.125), cadera2=(0.0, -0.12, 0.125), pecho=(0.55, -0.18, 0.14),
                    lado=(0, 0.04, 0.2), cabeza_top=(0.86, 0.39, 0)),
        extra_modo="dorso",
        foco=dict(cabeza=(Elip((0.99, 0.28, 0), (0.25, 0.3, 0.26)), 8.0)),
        presupuesto=dict(cabeza=(400, 200)),
    )


def cobra_real():
    # Cobra real erguida en postura de amenaza: el tercio delantero se levanta
    # casi vertical con la capucha abierta y la cabeza en horizontal; el resto
    # del cuerpo serpentea por el suelo (curva en S, en X-Z) y la cola se afila.
    # Proporciones (estilizadas): cuerpo largo y fino (radio ≈ 1/35 del largo
    # total), cabeza ≈ 1/13, ancha y aplanada, poco más ancha que el cuello;
    # capucha larga y relativamente estrecha (la de la cobra real lo es más que
    # la de la cobra de anteojos), ≈ 3 veces el cuello de ancho.
    # Color: oliva pardo con bandas claras finas que se marcan más hacia la
    # cola (casi negra); garganta y vientre crema amarillento; cara de la
    # capucha crema con borde oliva, dorso de la capucha oliva.
    oliva, oscuro, banda = "5e5a34", "3e3b24", "ad9f62"
    crema, cola_col, cab_col = "ddcf96", "2f2c1e", "625e38"
    boca, garganta = "3a2c1c", "e6d89c"

    A = 0.17                                         # amplitud de la S
    x0, x1 = -0.62, 0.28                             # tramo en el suelo: una onda entera

    def z_s(x):
        return A * math.sin(2 * math.pi * (x - x0) / (x1 - x0))

    # Tramo del suelo (centro en y≈0; se afina un poco hacia atrás) + subida.
    xs = [x0 + (x1 - x0) * i / 8 for i in range(9)]
    suelo = [(x, -0.01 * (1 - (x - x0) / (x1 - x0)), z_s(x)) for x in xs]
    r_suelo = [0.066, 0.072, 0.078, 0.08, 0.08, 0.08, 0.079, 0.077, 0.076]
    subida = [(0.39, 0.08, 0), (0.45, 0.25, 0), (0.468, 0.45, 0), (0.462, 0.63, 0), (0.455, 0.77, 0)]
    r_subida = [0.073, 0.066, 0.058, 0.053, 0.051]
    cuerpo = cadena(suelo + subida, r_suelo + r_subida, oliva, suave=0.04)

    # Bandas claras transversales (planos en X: la textura ±Z es compartida).
    bandas = [Capa(Elip((x, 0, 0), (0.016, 0.3, 0.6)), banda, 0.02, 0.7)
              for x in [x0 + 0.05 + 0.11 * i for i in range(8)]]
    # en la subida, bandas horizontales (anillos en Y) que no tocan la garganta
    bandas += [Capa(Elip((0.4, y, 0), (0.06, 0.016, 0.6)), banda, 0.02, 0.7) for y in (0.22, 0.36, 0.5)]

    # Cabeza: remate del cuello que se dobla hacia delante + cráneo ancho y
    # plano + hocico romo + mandíbula; ojos medianos, oscuros, pupila redonda.
    cabeza = [*cadena([(0.455, 0.71, 0), (0.46, 0.815, 0), (0.495, 0.865, 0)], [0.051, 0.051, 0.05],
                      cab_col, suave=0.04),
              Elip((0.56, 0.88, 0), (0.105, 0.042, 0.064), cab_col, suave=0.05),
              Elip((0.64, 0.873, 0), (0.06, 0.034, 0.047), cab_col, suave=0.05),
              Elip((0.555, 0.85, 0), (0.095, 0.028, 0.055), cab_col, suave=0.04),
              *ojos((0.61, 0.892, 0.055), 0.017, iris="3a2814", dir=(0.35, 0.15, 1))]

    # Capucha: el cuello aplanado y extendido por las costillas, detrás de la
    # cabeza. Dos mitades (el torso no se refleja), planos Y-Z ahuecados hacia
    # delante (el borde exterior adelantado) para que de frente se lea el escudo.
    def hx(z):
        return 0.462 + 0.4 * abs(z)

    contorno = [(0.885, 0.008), (0.89, 0.07), (0.855, 0.135), (0.78, 0.185), (0.68, 0.205),
                (0.58, 0.19), (0.5, 0.14), (0.44, 0.08), (0.41, 0.03), (0.4, 0.008)]
    capucha = [Lamina([(hx(z), y, z * lado) for y, z in contorno], 0.045, oliva, curva=0.01, suave=0.03)
               for lado in (1, -1)]

    def pintura_capucha(lado):
        cara = norm((1, 0, -0.4 * lado))            # normal de la cara delantera
        # cara delantera crema con el borde oliva y dorso oliva: regiones con la
        # forma de la capucha, para no pintar el resto del cuerpo
        return [Capa(Lamina([add((hx(z), y, z * lado), mul(cara, 0.025))
                             for y, z in contorno[1:-1]], 0.03, crema, curva=0.01), crema, 0.03),
                Capa(Lamina([add((hx(z), y, z * lado), mul(cara, -0.025)) for y, z in contorno],
                            0.03, oliva, curva=0.01), oliva, 0.02),
                Capa(Elip((0.5, 0.5, 0.1 * lado), (0.3, 0.025, 0.12)), oscuro, 0.03, 0.45)]

    return dict(
        torso=[*cuerpo, *capucha],
        cabeza=cabeza,
        pata=[],
        cola=[*cadena([(-0.58, -0.012, 0), (-0.74, -0.02, -0.12), (-0.88, -0.03, -0.15),
                       (-1.0, -0.044, -0.07), (-1.06, -0.058, 0.05), (-1.04, -0.072, 0.16)],
                      [0.064, 0.058, 0.049, 0.036, 0.022, 0.008], oliva, suave=0.04)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.02, oscuro, 0.06, 0.6), vientre(-0.045, crema, 0.03),
                   # garganta: la cara delantera (vientre) de la parte erguida
                   Capa(Elip((0.53, 0.48, 0), (0.07, 0.38, 0.6)), crema, 0.03),
                   *bandas,
                   # se oscurece hacia atrás, hacia la cola
                   Capa(Plano((-0.42, 0, 0), (1, 0, 0)), cola_col, 0.25, 0.45),
                   *pintura_capucha(1), *pintura_capucha(-1),
                   Escamas(tam=0.045, fuerza=0.4), Moteado(escala=0.07, fuerza=0.1)],
            cabeza=[Capa(Elip((0.6, 0.835, 0), (0.1, 0.022, 0.6)), garganta, 0.02),   # labios y mentón
                    lomo(0.895, oscurecer(cab_col, 0.8), 0.03, 0.7),
                    # garganta del cuello que sube (por delante)
                    Capa(Elip((0.53, 0.74, 0), (0.07, 0.12, 0.6)), crema, 0.03),
                    # boca: línea fina bajo el labio superior, de la comisura al hocico
                    Capa(Elip((0.6, 0.857, 0), (0.1, 0.005, 0.6), rot=(0, 0, -3)), boca, 0.008, 0.85),
                    # escamas grandes de la coronilla: bandas finas oscuras
                    Capa(Elip((0.53, 0.925, 0), (0.008, 0.03, 0.04)), oscuro, 0.012, 0.5),
                    Capa(Elip((0.585, 0.925, 0), (0.008, 0.03, 0.035)), oscuro, 0.012, 0.4),
                    *borde_ojo((0.61, 0.892, 0.06), 0.012, fuerza=0.7),
                    Escamas(tam=0.045, fuerza=0.35), Moteado(escala=0.05, fuerza=0.08)],
            cola=[lomo(0.0, cola_col, 0.08, 0.6), vientre(-0.06, aclarar(oliva, 0.4), 0.02),
                  *[Capa(Elip((x, 0, 0), (0.012, 0.3, 0.6)), banda, 0.02, 0.6)
                    for x in (-0.68, -0.8, -0.92)],
                  Capa(Plano((-0.95, 0, 0), (1, 0, 0)), cola_col, 0.15, 0.6),
                  Escamas(tam=0.045, fuerza=0.4), Moteado(escala=0.07, fuerza=0.1)]),
        anclas=dict(cabeza=(0.455, 0.75, 0), cola=(-0.58, -0.012, 0), dorso=(-0.17, 0.07, 0),
                    lado=(0.28, 0.04, 0.07), pecho=(0.43, 0.2, 0.05),
                    cadera=(0.28, -0.03, 0.12), cadera2=(-0.17, -0.03, 0.09),
                    cabeza_top=(0.56, 0.92, 0)),
    )


def leon():
    # León macho, medido sobre la referencia input/3d/leon (torso ≈ 1,4 de
    # largo): patas cortas para su tamaño (del vientre al suelo ≈ 0,7 del alto
    # del tronco), cabeza ALTA sobre el pecho y poco adelantada, y una MELENA
    # enorme (rasgo, en la cabeza: viaja con ella en las fusiones) que sube por
    # encima del lomo, cubre la cruz y cuelga hasta la línea del vientre; rojiza
    # junto a la cara y casi negra atrás y abajo. Leonado cálido, vientre y
    # hocico crema, ojos ámbar, cola que cuelga hasta casi el suelo con borla negra.
    leonado, leon_osc, crema = "c08a52", "8e5f32", "e6d2b0"
    melena, melena_osc, melena_rojiza = "6e4220", "35200f", "a8692e"
    negro, rosa = "1c140e", "b07264"

    torso = [Elip((-0.02, 0.06, 0), (0.62, 0.2, 0.19), leonado, suave=0),                 # tronco
             Elip((0.34, 0.02, 0), (0.31, 0.27, 0.21), leonado, suave=0.14),             # pecho hondo
             Elip((0.32, 0.15, 0), (0.25, 0.16, 0.19), leonado, suave=0.12),             # cruz/hombros
             *[Elip((0.22, 0.05, 0.12 * s), (0.2, 0.16, 0.09), leonado, suave=0.12)       # escápulas
               for s in (1, -1)],
             Elip((-0.46, 0.07, 0), (0.28, 0.22, 0.2), leonado, rot=(0, 0, -4), suave=0.14),  # grupa
             *[Elip((-0.48, -0.04, 0.11 * s), (0.24, 0.22, 0.1), leonado, suave=0.1)      # muslos
               for s in (1, -1)]]
    return dict(
        torso=torso,
        # melena: masas grandes que envuelven la junta, suben por encima del lomo
        # y bajan por el pecho; la cara sale por delante del collar.
        cabeza=[Elip((0.56, 0.3, 0), (0.24, 0.34, 0.3), melena, suave=0),                  # masa central
                Elip((0.36, 0.28, 0), (0.24, 0.18, 0.25), melena, suave=0.12),            # sobre la cruz
                Elip((0.56, 0.5, 0), (0.2, 0.18, 0.26), melena, suave=0.1),               # coronilla/nuca
                Elip((0.6, 0.02, 0), (0.17, 0.27, 0.21), melena, rot=(0, 0, 14), suave=0.12),  # babero hasta el vientre
                Elip((0.65, 0.36, 0), (0.09, 0.3, 0.3), melena, suave=0.1),               # collar que enmarca la cara
                *[Elip((0.71, 0.27, 0.16 * s), (0.08, 0.13, 0.08), melena, suave=0.08)   # patillas
                  for s in (1, -1)],
                # mechones: borde irregular abajo y atrás (silueta greñuda)
                *[Elip(c, r, melena, suave=0.06) for c, r in (
                    ((0.5, -0.2, 0), (0.07, 0.1, 0.09)), ((0.64, -0.2, 0), (0.07, 0.1, 0.08)),
                    ((0.38, 0.0, 0.16), (0.08, 0.1, 0.07)), ((0.38, 0.0, -0.16), (0.08, 0.1, 0.07)),
                    ((0.22, 0.24, 0.12), (0.09, 0.09, 0.08)), ((0.22, 0.24, -0.12), (0.09, 0.09, 0.08)),
                    ((0.26, 0.4, 0), (0.1, 0.08, 0.1)), ((0.46, 0.66, 0), (0.1, 0.07, 0.12)))],
                Elip((0.79, 0.44, 0), (0.14, 0.13, 0.135), leonado, suave=0.05),         # cráneo
                Elip((0.87, 0.475, 0), (0.07, 0.04, 0.1), leonado, suave=0.05),           # arco de las cejas
                *[Elip((0.83, 0.35, 0.085 * s), (0.08, 0.085, 0.055), leonado, suave=0.05)  # pómulos
                  for s in (1, -1)],
                # hocico cuadrado: caña ancha y recta que acaba en un frente alto y romo
                Cono((0.87, 0.4, 0), (1.0, 0.375, 0), 0.085, 0.07, leonado, suave=0.05),
                *[Elip((1.0, 0.33, 0.042 * s), (0.07, 0.06, 0.055), crema, suave=0.03)    # belfos
                  for s in (1, -1)],
                Elip((0.965, 0.262, 0), (0.08, 0.05, 0.06), crema, suave=0.03),           # mentón
                Elip((1.056, 0.402, 0), (0.026, 0.026, 0.046), negro, suave=0.015),          # trufa
                # orejas redondas, por delante de la melena
                *[Elip((0.75, 0.59, 0.165 * s), (0.06, 0.08, 0.07), leonado, rot=(30 * s, 0, 0), suave=0.05)
                  for s in (1, -1)],
                *ojos((0.905, 0.44, 0.094), 0.024, iris="d09a30", dir=(0.9, 0.1, 1))],
        # pata corta y fuerte + zarpa ancha
        pata=[*cadena([(0, 0.05, 0), (0.0, -0.17, 0), (-0.01, -0.36, 0), (0.03, -0.44, 0)],
                      [0.12, 0.082, 0.064, 0.06], leonado),
              Elip((0.065, -0.46, 0), (0.09, 0.045, 0.075), leonado, suave=0.04)],
        # cola larga que cuelga casi hasta el suelo y remonta un poco; borla al final
        cola=[*cadena([(-0.66, 0.1, 0), (-0.84, 0.02, 0), (-0.98, -0.16, 0),
                       (-1.06, -0.36, 0), (-1.13, -0.44, 0)],
                      [0.045, 0.04, 0.034, 0.03, 0.03], leonado, suave=0.05),
              Elip((-1.16, -0.45, 0), (0.08, 0.06, 0.06), negro, suave=0.04)],             # borla
        extra=[],
        pintura=dict(
            torso=[lomo(0.16, leon_osc, 0.12, 0.4),
                   vientre(-0.08, crema, 0.12),
                   Capa(Elip((0.5, -0.14, 0), (0.12, 0.2, 0.6)), crema, 0.1, 0.55),      # pecho
                   Pelaje(dir=(-1, -0.25, 0), largo=0.24, ancho=0.04, fuerza=0.2), Moteado(escala=0.08, fuerza=0.08)],
            cabeza=[Capa(Elip((0.48, 0.12, 0), (0.24, 0.5, 0.6)), melena_osc, 0.16, 0.75),  # oscura atrás/abajo
                    Capa(Elip((0.6, -0.12, 0), (0.14, 0.16, 0.6)), melena_osc, 0.1, 0.6),  # flecos del babero
                    Capa(Elip((0.7, 0.36, 0), (0.07, 0.3, 0.6)), melena_rojiza, 0.08, 0.7),  # rojiza junto a la cara
                    Capa(Elip((0.92, 0.39, 0), (0.17, 0.15, 0.6)), leonado, 0.03),        # cara leonada
                    Capa(Elip((0.98, 0.45, 0), (0.12, 0.03, 0.035)), leon_osc, 0.03, 0.4),  # caña de la nariz
                    Capa(Elip((1.15, 0.32, 0), (0.24, 0.065, 0.6)), crema, 0.025),       # belfos
                    Capa(Elip((1.1, 0.24, 0), (0.26, 0.075, 0.6)), crema, 0.03),          # mentón
                    # de frente, la garganta de detrás comparte carta con el mentón
                    Capa(Elip((0.95, 0.27, 0), (0.3, 0.1, 0.075)), crema, 0.02),
                    Capa(Elip((0.9, 0.4, 0), (0.05, 0.016, 0.6)), crema, 0.02, 0.8),      # claro bajo el ojo
                    Capa(Elip((0.89, 0.49, 0), (0.035, 0.014, 0.6)), crema, 0.02, 0.6),   # y sobre el ojo
                    # contorno negro del ojo y lagrimal hacia el hocico
                    Capa(Elip((0.905, 0.44, 0.094), (0.042, 0.032, 0.05)), negro, 0.012),
                    Capa(Elip((0.905, 0.44, -0.094), (0.042, 0.032, 0.05)), negro, 0.012),
                    Capa(Elip((0.945, 0.415, 0), (0.026, 0.009, 0.6), rot=(0, 0, -40)), negro, 0.012, 0.8),
                    # boca: comisura, y la línea que baja de la trufa
                    Capa(Elip((0.98, 0.293, 0), (0.1, 0.009, 0.6), rot=(0, 0, 4)), negro, 0.012, 0.9),
                    Capa(Elip((1.06, 0.34, 0), (0.05, 0.045, 0.007)), negro, 0.012, 0.9),
                    Capa(Elip((1.065, 0.41, 0), (0.04, 0.022, 0.046)), negro, 0.012),     # trufa: ancha arriba...
                    Capa(Elip((1.065, 0.385, 0), (0.04, 0.026, 0.022)), negro, 0.012),    # ...y en punta abajo
                    *[c for s in (1, -1) for c in (                                       # oreja: borde claro, fondo oscuro
                        Capa(Elip((0.765, 0.605, 0.17 * s), (0.05, 0.085, 0.075), rot=(30 * s, 0, 0)), leonado, 0.015),
                        Capa(Elip((0.8, 0.605, 0.168 * s), (0.03, 0.05, 0.04), rot=(30 * s, 0, 0)), melena_osc, 0.03, 0.85))],
                    # melena: mechones largos que nacen de la cara
                    Pelaje(centro=(0.88, 0.4, 0), largo=0.9, ancho=0.03, fuerza=0.45,
                           region=Plano((0.72, 0.36, 0), (1, 0, 0))),
                    Moteado(escala=0.06, fuerza=0.08)],
            patas=[Capa(Plano((0, -0.34, 0), (0, 1, 0)), crema, 0.1, 0.4),
                   Capa(Elip((0.1, -0.48, 0), (0.03, 0.03, 0.08)), leon_osc, 0.02, 0.6),
                   Pelaje(dir=(0, -1, 0), largo=0.2, ancho=0.035, fuerza=0.18)],
            cola=[lomo(0.0, leon_osc, 0.1, 0.4),
                  Capa(Elip((-1.16, -0.45, 0), (0.1, 0.09, 0.09)), negro, 0.04),          # borla
                  Pelaje(dir=(-0.7, -0.7, 0), largo=0.12, ancho=0.035, fuerza=0.2)]),
        anclas=dict(cabeza=(0.56, 0.16, 0), cola=(-0.66, 0.1, 0), dorso=(0.0, 0.26, 0),
                    cadera=(0.44, -0.12, 0.12), cadera2=(0.0, -0.12, 0.12), pecho=(0.52, -0.18, 0.14),
                    lado=(0, 0.05, 0.21), cabeza_top=(0.7, 0.66, 0)),
        extra_modo="dorso",
        foco=dict(cabeza=(Elip((0.89, 0.45, 0), (0.25, 0.27, 0.27)), 10.0)),   # la cara y las orejas, no la melena
        presupuesto=dict(cabeza=(400, 220)),
    )


def zorro_artico():
    # Zorro ártico en pelaje de invierno, según foto: todo él es una bola de
    # pelo. Cuerpo compacto, pechera mullida y patas cortas y gruesas; cabeza
    # ANCHA y redonda por el pelo de las mejillas, hocico corto y fino, orejas
    # cortas, gruesas y de punta redonda, muy separadas; cola tupidísima.
    # Color: blanco limpio con sombra fría entre mechones y apenas crema en lomo
    # y cola; ojos ámbar rasgados con borde oscuro, trufa gris pardo e interior
    # de la oreja beis con el fondo oscuro.
    blanco, crema, sombra = "f8f6f1", "ebe0cc", "b9c0c9"
    beis, hondo, negro, trufa = "c0ab98", "6a5850", "2a2220", "3c3234"

    # Oreja: base B (lado +Z), eje A (arriba, algo fuera), normal N (abre hacia
    # delante), ancho W. La de -Z, reflejada.
    B = (0.575, 0.335, 0.1)
    A = norm((-0.12, 0.9, 0.36))
    N = norm(sub((1.0, 0.0, 0.3), mul(A, dot((1.0, 0.0, 0.3), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.066, -0.02), (-0.074, 0.045), (-0.064, 0.095), (-0.034, 0.138), (0.0, 0.153),
                    (0.034, 0.138), (0.064, 0.095), (0.074, 0.045), (0.066, -0.02)]

    def lam_oreja(s, k=1.0, fuera=0.0, grosor=0.06):
        pts = [add(add(B, mul(N, fuera)), add(mul(W, t * k), mul(A, 0.012 + h * k))) for t, h in perfil_oreja]
        return Lamina([(x, y, z * s) for x, y, z in pts], grosor, blanco, suave=0.035)

    ojo = (0.712, 0.272, 0.083)
    return dict(
        torso=[Elip((0, 0.04, 0), (0.46, 0.21, 0.205), blanco, suave=0),
               Elip((0.26, 0.02, 0), (0.25, 0.24, 0.22), blanco, suave=0.14),      # pecho
               Elip((0.38, -0.05, 0), (0.12, 0.17, 0.16), blanco, suave=0.08),     # pechera
               Elip((-0.28, 0.05, 0), (0.25, 0.23, 0.21), blanco, suave=0.14),     # ancas
               *[Elip((-0.3, -0.06, 0.11 * s), (0.16, 0.16, 0.1), blanco, suave=0.08) for s in (1, -1)]],  # muslos
        cabeza=[Cono((0.34, 0.06, 0), (0.52, 0.21, 0), 0.19, 0.16, blanco, suave=0),   # cuello
                Elip((0.45, 0.1, 0), (0.14, 0.19, 0.18), blanco, rot=(0, 0, 30), suave=0.1),  # gorguera
                Elip((0.595, 0.275, 0), (0.135, 0.122, 0.145), blanco, suave=0.07),   # cráneo ancho
                *[Elip((0.6, 0.2, 0.1 * s), (0.075, 0.1, 0.08), blanco, rot=(0, 0, 18), suave=0.05)  # mejillas
                  for s in (1, -1)],
                Cono((0.69, 0.228, 0), (0.797, 0.203, 0), 0.074, 0.043, blanco, suave=0.05),  # hocico
                *[Elip((0.794, 0.184, 0.02 * s), (0.042, 0.032, 0.028), blanco, suave=0.02)  # belfos
                  for s in (1, -1)],
                Elip((0.738, 0.154, 0), (0.076, 0.028, 0.042), blanco, suave=0.03),    # mandíbula
                Elip((0.836, 0.214, 0), (0.021, 0.02, 0.027), trufa, suave=0.012),   # trufa
                lam_oreja(1), lam_oreja(-1),
                *ojos(ojo, 0.019, iris="d09038", dir=(0.9, 0.08, 1))],
        pata=[*cadena([(0, 0.04, 0), (0.0, -0.13, 0), (-0.01, -0.25, 0)], [0.09, 0.068, 0.054], blanco),
              Elip((0.035, -0.275, 0), (0.07, 0.036, 0.058), blanco, suave=0.04)],
        cola=[*cadena([(-0.46, 0.08, 0), (-0.6, 0.03, 0), (-0.78, -0.06, 0), (-0.97, -0.12, 0), (-1.08, -0.12, 0)],
                      [0.06, 0.11, 0.145, 0.12, 0.06], blanco, suave=0.07)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.14, crema, 0.14, 0.6),
                   Moteado(escala=0.16, fuerza=0.3, col=sombra),
                   Pelaje(dir=(-1, -0.5, 0), largo=0.28, ancho=0.042, fuerza=0.17)],
            cabeza=[Capa(Elip((0.45, 0.28, 0), (0.12, 0.12, 0.6)), crema, 0.08, 0.5),     # nuca
                    Capa(Elip((0.47, 0.06, 0), (0.06, 0.16, 0.6), rot=(0, 0, 25)), sombra, 0.06, 0.4),  # bajo la mejilla
                    Capa(Elip((0.77, 0.25, 0), (0.08, 0.025, 0.03)), crema, 0.03, 0.7),   # caña nasal
                    Pelaje(dir=(-1, -0.6, 0), largo=0.14, ancho=0.035, fuerza=0.15,
                           region=Plano((0.7, 0, 0), (1, 0, 0))),
                    # orejas: borde en sombra, interior beis y fondo oscuro
                    *[Capa(lam_oreja(s, k=0.74, fuera=0.034, grosor=0.04), beis, 0.02, 0.85) for s in (1, -1)],
                    Capa(elip_entre(add(B, add(mul(N, 0.03), mul(A, 0.02))), add(B, add(mul(N, 0.03), mul(A, 0.07))),
                                      0.022, 0.03, blanco), hondo, 0.02, 0.8),
                    *[Capa(Elip((ojo[0], ojo[1], ojo[2] * s), (0.04, 0.026, 0.06), rot=(0, 0, -25)), beis, 0.02, 0.45)
                      for s in (1, -1)],
                    *borde_ojo(ojo, 0.018, negro, alto=0.72),
                    # rabillo: alarga el ojo hacia el lagrimal, que lo hace rasgado
                    *[Capa(Elip((ojo[0] + 0.024, ojo[1] - 0.012, (ojo[2] - 0.012) * s), (0.02, 0.006, 0.04), rot=(0, 0, -30)),
                           negro, 0.008, 0.85) for s in (1, -1)],
                    Capa(Elip((0.77, 0.174, 0), (0.07, 0.005, 0.6), rot=(0, 0, -4)), hondo, 0.009, 0.8),  # boca
                    Capa(Elip((0.712, 0.183, 0), (0.02, 0.005, 0.6), rot=(0, 0, -35)), hondo, 0.009, 0.6),  # comisura
                    Capa(Elip((0.841, 0.215, 0), (0.028, 0.026, 0.034)), trufa, 0.008)],
            patas=[Moteado(escala=0.12, fuerza=0.25, col=sombra),
                   Pelaje(dir=(0, -1, 0), largo=0.14, ancho=0.04, fuerza=0.12),
                   *[Capa(Elip((0.1, -0.285, dz), (0.02, 0.022, 0.004)), hondo, 0.007, 0.7) for dz in (-0.018, 0.018)]],
            cola=[lomo(0.0, crema, 0.14, 0.6), Moteado(escala=0.14, fuerza=0.3, col=sombra),
                  Capa(Elip((-1.1, -0.12, 0), (0.12, 0.14, 0.14)), crema, 0.08, 0.7),
                  Pelaje(dir=(-1, -0.4, 0), largo=0.24, ancho=0.045, fuerza=0.22)]),
        anclas=dict(cabeza=(0.42, 0.14, 0), cola=(-0.46, 0.08, 0), dorso=(0, 0.25, 0),
                    cadera=(0.3, -0.1, 0.13), cadera2=(0.0, -0.1, 0.13), pecho=(0.36, -0.15, 0.14),
                    lado=(0, 0.05, 0.21), cabeza_top=(0.6, 0.4, 0)),
        extra_modo="dorso",
        foco=dict(cabeza=(Elip((0.67, 0.31, 0), (0.22, 0.24, 0.24)), 10.0)),
        presupuesto=dict(cabeza=(400, 200)),
    )


def tortuga_caiman():
    # Tortuga caimán, según foto: caparazón casi negro con TRES hileras de
    # escudos en pirámide, cada uno con la punta clara y gastada, estrías que
    # bajan de ella y anillos de crecimiento; algas en las crestas y borde
    # trasero dentado. Cabeza enorme y rugosa, parda con óxidos, pico ganchudo y
    # boca ENTREABIERTA (acecha así): interior oscuro y señuelo rosa en la
    # lengua. Patas gruesas y escamosas; cola larga con cresta.
    concha, junta, punta, alga = "3d382f", "0f0d0a", "b39a66", "44602c"
    piel, oxido, oscura = "5c4a3a", "8c5a38", "2a211a"
    panza, pico_c, fauces, senuelo = "8a7a58", "3a2f24", "1c0f0c", "c8605c"

    def domo_y(x, z):
        """Altura del domo del caparazón en (x, z) (para posar los picos)."""
        k = 1 - (x / 0.82) ** 2 - (z / 0.64) ** 2
        return 0.1 + 0.3 * math.sqrt(max(k, 0.0))

    # (x, z, altura) de cada pico; los costales, en las dos mitades
    picos = [(x, 0.0, 0.15) for x in (0.5, 0.18, -0.14, -0.46)]
    picos += [(x, z, 0.13) for x in (0.36, 0.06, -0.24, -0.52) for z in (0.36, -0.36)]

    def cima(x, z, h):
        return (x - 0.07, domo_y(x, z) + h, z * 1.06)

    def escudo(x, z, h):
        """Pirámide de base ancha, con la punta echada hacia atrás."""
        return Cono((x + 0.05, domo_y(x, z) - 0.08, z), cima(x, z, h), 0.13, 0.016, concha, suave=0.05)

    rx, rz = 0.92, 0.74                              # reborde marginal

    def diente(th):
        c, s = math.cos(th), math.sin(th)
        return Cono((-rx * 0.86 * c, -0.04, rz * 0.86 * s), (-rx * 1.08 * c, -0.05, rz * 1.08 * s),
                    0.07, 0.016, concha, suave=0.03)

    class Estrias:
        """Dibujo de cada escudo: junta oscura con el vecino, estrías radiales
        desde la punta y anillos de crecimiento."""
        def aplicar(self, p, rgb):
            if p[1] < 0.02:
                return rgb
            x, z = p[0], abs(p[2])
            ds = sorted((math.hypot(x - c[0], z - abs(c[2])), c) for c in cimas)
            d, c = ds[0]
            d2 = next(e for e, o in ds if o[0] != c[0] or abs(o[2]) != abs(c[2]))
            a = math.atan2(z - abs(c[2]), x - c[0])
            est = M.ruido((math.cos(a) * 4.5 + c[0] * 9, math.sin(a) * 4.5 + c[2] * 9, d * 2.5), 1.0) - 0.5
            anillo = math.sin(d * 2 * math.pi / 0.075)
            rgb = M._tono(rgb, 1.5 * est + 0.22 * anillo + 0.3 * max(0.0, 1 - d / 0.16) - 0.08)
            return mezclar(rgb, M.color(junta), max(0.0, 1.0 - (d2 - d) / 0.045) * 0.85)

    cimas = [cima(*q) for q in picos]

    # mandíbula inferior: lámina aparte (carta propia, para pintar su interior)
    ang = math.radians(-17)

    def Q(l, z, h=0.0):
        """Punto de la mandíbula: l = de la bisagra a la punta."""
        return (1.0 + l * math.cos(ang) - h * math.sin(ang), -0.1 + l * math.sin(ang) + h * math.cos(ang), z)

    mandibula = [(0.0, 0.17), (0.12, 0.175), (0.24, 0.13), (0.33, 0.07), (0.37, 0.0),
                 (0.33, -0.07), (0.24, -0.13), (0.12, -0.175), (0.0, -0.17)]
    return dict(
        torso=[Elip((0, 0.1, 0), (0.82, 0.3, 0.64), concha, suave=0),                    # domo
               Elip((0, -0.04, 0), (rx, 0.13, rz), concha, suave=0.08),                   # reborde marginal
               Elip((0.04, -0.1, 0), (0.7, 0.12, 0.48), panza, suave=0.08),               # plastrón
               *[escudo(*q) for q in picos],
               *[diente(th) for th in (0.0, 0.34, -0.34, 0.68, -0.68, 1.02, -1.02)]],
        cabeza=[Cono((0.6, -0.03, 0), (0.88, 0.0, 0), 0.2, 0.2, piel, suave=0),             # cuello grueso
                Elip((1.0, 0.05, 0), (0.23, 0.15, 0.26), piel, suave=0.08),              # cráneo ancho
                Elip((1.0, 0.13, 0), (0.2, 0.07, 0.17), piel, suave=0.04),               # placa de la coronilla
                *[Elip((1.11, 0.135, 0.15 * s), (0.09, 0.04, 0.05), piel, suave=0.03)      # cejas
                  for s in (1, -1)],
                Elip((1.2, 0.06, 0), (0.18, 0.085, 0.15), piel, suave=0.05),             # maxilar
                *cadena([(1.28, 0.085, 0), (1.38, 0.06, 0), (1.425, -0.01, 0), (1.415, -0.085, 0)],
                        [0.07, 0.056, 0.038, 0.012], pico_c, suave=0.03),                 # pico en gancho
                Lamina([Q(l, z) for l, z in mandibula], 0.075, piel, suave=0.02),
                Cono(Q(0.31, 0), Q(0.39, 0, 0.07), 0.045, 0.012, pico_c, suave=0.025),    # pico inferior
                *ojos((1.16, 0.095, 0.172), 0.028, iris="b8923e", dir=(0.5, 0.35, 1))],
        # pata corta, gruesa y abierta hacia fuera; pie ancho con uñas pintadas
        pata=[*cadena([(0, 0.02, 0), (0.01, 0.0, 0.17), (0.03, -0.08, 0.26)], [0.13, 0.11, 0.095], piel),
              Elip((0.07, -0.12, 0.28), (0.13, 0.045, 0.12), piel, suave=0.06)],
        # cola larga y gruesa en la base, con cresta de dientes sobre el lomo
        cola=[*cadena([(-0.7, -0.06, 0), (-1.0, -0.1, 0), (-1.3, -0.15, 0), (-1.58, -0.2, 0), (-1.78, -0.22, 0)],
                      [0.11, 0.08, 0.055, 0.035, 0.014], piel, suave=0.05),
              *[Cono((x + 0.04, y, 0), (x - 0.04, y + h, 0), r, 0.01, concha, suave=0.025)
                for x, y, h, r in ((-0.95, -0.03, 0.08, 0.045), (-1.15, -0.06, 0.065, 0.04),
                                   (-1.35, -0.1, 0.05, 0.034), (-1.53, -0.15, 0.04, 0.03))]],
        extra=[],
        pintura=dict(
            torso=[Estrias(),
                   # algas en las crestas, más densas arriba
                   Moteado(escala=0.13, fuerza=0.5, col=alga, region=Plano((0, 0.24, 0), (0, -1, 0))),
                   *[Capa(Elip(c, (0.06, 0.05, 0.05)), punta, 0.05, 0.95) for c in cimas],     # puntas gastadas
                   Capa(Plano((0, -0.04, 0), (0, 1, 0)), "2a2620", 0.05, 0.6),             # reborde
                   vientre(-0.13, panza, 0.04),
                   Escamas(tam=0.045, fuerza=0.22)],
            cabeza=[Moteado(escala=0.1, fuerza=0.8, col=oxido),
                    Moteado(escala=0.07, fuerza=0.7, col=oscura),
                    Capa(Elip((1.4, 0.0, 0), (0.09, 0.12, 0.1)), pico_c, 0.03, 0.85),      # pico
                    Capa(Elip((1.4, 0.085, 0.028), (0.016, 0.012, 0.012)), "0c0806", 0.008),  # narinas
                    Capa(Elip((1.4, 0.085, -0.028), (0.016, 0.012, 0.012)), "0c0806", 0.008),
                    Escamas(tam=0.05, fuerza=0.5, irregular=0.9, junta=oscura),
                    *borde_ojo((1.16, 0.095, 0.172), 0.024),
                    Capa(Elip((1.16, 0.145, 0), (0.06, 0.012, 0.6)), "8a7858", 0.015, 0.6),
                    # labio córneo claro y, dentro, las fauces
                    Capa(Elip((1.24, -0.02, 0), (0.2, 0.018, 0.6)), "8a7858", 0.015, 0.7),
                    Capa(Elip((1.2, -0.085, 0), (0.22, 0.085, 0.125), rot=(0, 0, -8)), fauces, 0.02),
                    Capa(Elip(Q(0.2, 0, 0.04), (0.055, 0.03, 0.022)), senuelo, 0.012)],
            patas=[vientre(-0.15, oscurecer(piel, 0.7), 0.06),
                   Moteado(escala=0.08, fuerza=0.5, col=oscura),
                   Escamas(tam=0.055, fuerza=0.6, irregular=0.8, junta=oscura),
                   Capa(Elip((0.2, -0.13, 0.28), (0.03, 0.03, 0.12)), "9a8660", 0.02, 0.8)],  # uñas
            cola=[lomo(-0.05, concha, 0.06, 0.8), Escamas(tam=0.055, fuerza=0.6, junta=oscura)]),
        anclas=dict(cabeza=(0.72, -0.02, 0), cola=(-0.74, -0.06, 0), dorso=(0, 0.4, 0),
                    cadera=(0.42, -0.1, 0.46), cadera2=(0.0, -0.1, 0.46), pecho=(0.62, -0.12, 0.4),
                    lado=(0, 0.05, 0.66), cabeza_top=(1.1, 0.19, 0)),
        extra_modo="dorso",
        foco=dict(cabeza=(Elip((1.22, -0.02, 0), (0.28, 0.24, 0.24)), 8.0)),              # boca y ojos
        presupuesto=dict(cabeza=(400, 200), torso=(600, 270)),
    )


def armadillo():
    # Armadillo de nueve bandas: caparazón alto y arqueado (alto ≈ 0,5 del
    # largo) en tres zonas: escudo escapular delante, nueve bandas móviles en
    # medio (algo más estrechas, con piel clara en las juntas) y escudo
    # pélvico detrás; el borde cae como una falda que tapa casi toda la pata.
    # Cabeza pequeña y estrecha con escudo cefálico, hocico largo y fino;
    # orejas erguidas en cucharilla; ojos diminutos. Patas cortas con uñas
    # largas. Cola cónica ≈ 0,7 del cuerpo, acorazada en anillos. Color: gris
    # pardo con reflejos rosados y bordes de escama amarillentos; piel del
    # vientre y las juntas rosada clara.
    coraza, junta, piel = "8a735c", "dcc499", "d2a896"
    oscuro, una = "54443a", "3a3028"

    # Oreja: marco base B (lado +Z), eje A (arriba, algo atrás y fuera),
    # normal N (abre hacia delante-fuera), ancho W. La de -Z, reflejada.
    B = (0.98, 0.13, 0.07)
    A = norm((-0.35, 0.9, 0.3))
    N = norm(sub((1.0, 0.0, 0.6), mul(A, dot((1.0, 0.0, 0.6), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.055, 0.0), (-0.075, 0.1), (-0.065, 0.19), (0.0, 0.27),
                    (0.065, 0.19), (0.075, 0.1), (0.055, 0.0)]

    def oreja(s):
        pts = [add(B, add(mul(W, t), mul(A, h))) for t, h in perfil_oreja]
        return Lamina([(x, y, z * s) for x, y, z in pts], 0.045, oscurecer(piel, 0.8), agudos=(3,), curva=0.012, suave=0.03)

    # bandas: x de las juntas (de delante atrás) en la zona media
    bandas = [0.26 - i * 0.065 for i in range(10)]

    # cola: eje de la cadena y anillos perpendiculares a él
    eje_cola = [(-0.78, 0.0, 0), (-1.08, -0.11, 0), (-1.4, -0.24, 0), (-1.74, -0.34, 0)]

    def anillos_cola():
        capas = []
        for i in range(len(eje_cola) - 1):
            a, b = eje_cola[i], eje_cola[i + 1]
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) + 180
            for t in (0.0, 0.33, 0.66):
                c = add(a, mul(sub(b, a), t))
                capas.append(Capa(Elip(c, (0.014, 0.25, 0.25), rot=(0, 0, ang)), oscuro, 0.015, 0.75))
                capas.append(Capa(Elip(add(c, mul(sub(b, a), 0.06)), (0.01, 0.25, 0.25), rot=(0, 0, ang)),
                                  junta, 0.012, 0.55))
        return capas

    torso = [Elip((-0.05, 0.06, 0), (0.85, 0.35, 0.4), coraza, suave=0),              # tronco (cintura de bandas)
             Elip((0.44, 0.04, 0), (0.36, 0.33, 0.43), coraza, suave=0.04),           # escudo escapular (más bajo)
             Elip((-0.48, 0.1, 0), (0.4, 0.4, 0.47), coraza, suave=0.04),             # escudo pélvico (alto)
             Elip((-0.03, -0.17, 0), (0.86, 0.07, 0.46), coraza, suave=0.05),         # falda: el borde sobresale
             Elip((0.0, -0.17, 0), (0.62, 0.17, 0.3), piel, suave=0.1)]               # vientre bajo la falda
    return dict(
        torso=torso,
        # cuello corto + cráneo estrecho con escudo + hocico largo y fino;
        # orejas Lamina erguidas
        cabeza=[Cono((0.72, 0.0, 0), (0.92, 0.04, 0), 0.17, 0.14, piel, suave=0),
                Elip((0.98, 0.04, 0), (0.17, 0.12, 0.12), coraza, suave=0.08),        # cráneo
                Elip((1.06, 0.1, 0), (0.2, 0.05, 0.1), coraza, rot=(0, 0, -12), suave=0.03),  # escudo cefálico
                Cono((1.06, 0.02, 0), (1.42, -0.1, 0), 0.085, 0.032, coraza, suave=0.08),   # hocico
                Elip((1.05, -0.05, 0), (0.15, 0.06, 0.09), piel, suave=0.06),         # mejillas/mandíbula
                oreja(1), oreja(-1),
                *ojos((1.07, 0.06, 0.109), 0.025, iris="1e1612", dir=(0.4, 0.15, 1))],
        # pata corta y gruesa bajo la falda; pie con uñas largas (pintadas)
        pata=[*cadena([(0, 0.04, 0), (0.01, -0.08, 0.02), (0.03, -0.15, 0.03)], [0.1, 0.07, 0.055], piel),
              Elip((0.07, -0.175, 0.03), (0.085, 0.03, 0.055), piel, suave=0.04),
              Cono((0.11, -0.175, 0.03), (0.2, -0.2, 0.03), 0.032, 0.01, una, suave=0.02)],   # uñas
        # cola cónica acorazada
        cola=[*cadena(eje_cola, [0.12, 0.08, 0.045, 0.016], coraza, suave=0.05)],
        extra=[],
        pintura=dict(
            torso=[# escudos: granulado de placas (moteado fino y contrastado)
                   Escamas(tam=0.055, fuerza=0.5, junta=oscuro),
                   Moteado(escala=0.06, fuerza=0.15, col=oscuro),
                   # bandas: junta clara + filo oscuro detrás
                   *[Capa(Elip((x, 0.2, 0), (0.016, 0.5, 0.7)), junta, 0.012, 0.95) for x in bandas],
                   *[Capa(Elip((x - 0.024, 0.2, 0), (0.013, 0.5, 0.7)), oscuro, 0.012, 0.8) for x in bandas],
                   # escudos algo más oscuros que la zona de bandas, con la falda clara
                   Capa(Elip((0.55, 0.1, 0), (0.25, 0.5, 0.7)), oscurecer(coraza, 0.88), 0.08, 0.6),
                   Capa(Elip((-0.62, 0.1, 0), (0.27, 0.55, 0.7)), oscurecer(coraza, 0.88), 0.08, 0.6),
                   Capa(Plano((0, -0.13, 0), (0, 1, 0)), junta, 0.04, 0.85),
                   vientre(-0.17, piel, 0.04),
                   Moteado(escala=0.08, fuerza=0.08)],
            cabeza=[Capa(Elip((1.04, 0.14, 0), (0.22, 0.05, 0.6), rot=(0, 0, -12)), oscurecer(coraza, 0.85), 0.03, 0.7),  # escudo
                    Escamas(tam=0.05, fuerza=0.4, junta=oscuro),
                    vientre(-0.06, piel, 0.04),
                    Capa(Elip((1.42, -0.1, 0), (0.035, 0.035, 0.04)), oscuro, 0.015, 0.9),  # punta del hocico
                    Capa(Elip((0.95, 0.26, 0), (0.08, 0.12, 0.12)), oscurecer(piel, 0.7), 0.04, 0.6),  # orejas
                    Moteado(escala=0.06, fuerza=0.06)],
            patas=[Capa(Plano((0, -0.1, 0), (0, -1, 0)), oscurecer(piel, 0.85), 0.06, 0.6),   # escamas
                   Capa(Elip((0.17, -0.19, 0.03), (0.07, 0.04, 0.06)), una, 0.02, 0.9),
                   Escamas(tam=0.045, fuerza=0.4)],
            cola=[*anillos_cola(), Escamas(tam=0.05, fuerza=0.35)]),
        anclas=dict(cabeza=(0.8, 0.0, 0), cola=(-0.82, 0.0, 0), dorso=(0, 0.44, 0),
                    cadera=(0.45, -0.18, 0.28), cadera2=(0.0, -0.18, 0.28), pecho=(0.62, -0.16, 0.28),
                    lado=(0, 0.06, 0.44), cabeza_top=(0.96, 0.17, 0)),
        extra_modo="dorso",
    )


def abeja():
    # Abeja melífera (obrera): cabeza triangular de frente con ojos compuestos
    # grandes, antenas acodadas, tórax peludo leonado, cintura (pecíolo) y
    # abdomen con bandas ámbar y negras que acaba en el aguijón (rasgo, en el
    # TORSO). 6 patas finas y dos pares de alas membranosas claras (extra).
    pelo, pelo_osc, ambar, negro = "b08848", "3a2c1e", "d09a34", "231a12"
    cara, ojo_c, pata_c, ala_c, vena = "3e3228", "141216", "2e2620", "a9b3ba", "3a2c1e"

    # Abdomen: 6 terguitos solapados a lo largo de un eje que baja hacia atrás.
    def eje_abd(x):
        return (x, -0.06 + 0.2 * (x + 0.08), 0.0)

    xs = [-0.12 - 0.15 * i for i in range(6)]
    rad = [(0.2, 0.22), (0.25, 0.27), (0.27, 0.29), (0.26, 0.27), (0.22, 0.22), (0.15, 0.14)]
    tergos = [Elip(eje_abd(xs[i]), (0.13, rad[i][0], rad[i][1]), ambar, rot=(0, 0, 11), suave=0.03)
              for i in range(6)]
    punta = eje_abd(-0.92)
    torso = [Elip((0.3, 0.06, 0), (0.31, 0.26, 0.26), pelo, suave=0),                # tórax
             Elip((0.12, 0.2, 0), (0.12, 0.08, 0.15), pelo, suave=0.06),             # escutelo
             Elip((0.0, -0.02, 0), (0.08, 0.08, 0.08), pelo_osc, suave=0.05),        # pecíolo
             *tergos,
             # aguijón: espina fina y oscura (explícita: el SDF la redondearía)
             tubo([add(punta, d) for d in ((0.03, 0.0, 0), (-0.08, -0.025, 0), (-0.22, -0.07, 0))],
                  [0.028, 0.016, 0.002], "120e0a", lados=5, tapas=False)]

    # Cabeza (hipognata: la cara mira delante-abajo), ojos compuestos grandes
    # a los lados, mandíbulas y antenas acodadas (escapo + flagelo).
    def antena(z):
        return tubo([(0.84, 0.08, 0.05 * z), (0.94, 0.26, 0.08 * z), (1.08, 0.24, 0.13 * z),
                     (1.18, 0.12, 0.16 * z)], [0.02, 0.018, 0.016, 0.013], negro, lados=4, tapas=False)

    cabeza = [Elip((0.72, 0.04, 0), (0.13, 0.22, 0.22), cara, rot=(0, 0, -15), suave=0),
              Elip((0.78, -0.1, 0), (0.08, 0.1, 0.12), cara, rot=(0, 0, -20), suave=0.06),   # clípeo
              Elip((0.74, 0.06, 0.18), (0.1, 0.19, 0.08), ojo_c, rot=(0, 0, -15), suave=0.02),
              Elip((0.74, 0.06, -0.18), (0.1, 0.19, 0.08), ojo_c, rot=(0, 0, -15), suave=0.02),
              Elip((0.83, -0.2, 0.05), (0.05, 0.04, 0.035), pata_c, suave=0.03),               # mandíbulas
              Elip((0.83, -0.2, -0.05), (0.05, 0.04, 0.035), pata_c, suave=0.03),
              antena(1), antena(-1)]

    # Pata (local): coxa-fémur que sale hacia fuera, tibia que baja y tarso.
    pata = [*cadena([(0, 0, 0), (0.02, 0.04, 0.2), (0.0, -0.18, 0.32), (-0.03, -0.34, 0.37)],
                    [0.036, 0.03, 0.022, 0.012], pata_c, suave=0.02)]

    # Alas (+Z; lado+par): ala anterior grande y posterior pequeña detrás,
    # abiertas hacia el costado y atrás, casi horizontales (alzadas 16°).
    O = (0.3, 0.22, 0.14)
    e = math.radians(16)
    span = norm((-0.35, math.sin(e), math.cos(e)))
    cuerda = norm(sub((1, 0, 0), mul(span, span[0])))
    nrm = norm(cross(cuerda, span))

    def W(a, b, c=0.0):
        return add(O, add(mul(cuerda, a), add(mul(span, b), mul(nrm, c))))

    # Un solo contorno: ala anterior (borde de ataque a la punta), muesca y
    # ala posterior más corta detrás (así no quedan dos láminas que se cortan).
    contorno = [(0.05, 0.0), (0.09, 0.25), (0.08, 0.55), (0.04, 0.82), (-0.03, 0.97), (-0.11, 0.96),
                (-0.18, 0.78), (-0.2, 0.55), (-0.27, 0.6), (-0.34, 0.55), (-0.38, 0.38),
                (-0.36, 0.18), (-0.24, 0.02)]
    extra = [Lamina([W(a, b) for a, b in contorno], 0.05, ala_c, agudos=(7,), suave=0)]
    venas = [Capa(Cono(W(*p), W(*q), 0.032, 0.03, vena), vena, 0.008, 0.8) for p, q in (
        ((0.06, 0.0), (0.05, 0.62)),                     # costa (borde de ataque)
        ((0.0, 0.05), (-0.02, 0.6)), ((-0.08, 0.05), (-0.09, 0.45)),
        ((0.05, 0.62), (-0.09, 0.45)), ((-0.02, 0.6), (-0.15, 0.62)),
        ((-0.09, 0.45), (-0.17, 0.5)), ((-0.2, 0.12), (-0.33, 0.45)))]

    bandas = [Capa(Elip(add(eje_abd(xs[i] - 0.06), (0, 0, 0)), (0.06, 0.4, 0.4), rot=(0, 0, 11)),
                   negro, 0.03) for i in range(1, 5)]
    return dict(
        torso=torso, cabeza=cabeza, pata=pata, cola=[], extra=extra,
        pintura=dict(
            torso=[Capa(Plano((-0.02, 0, 0), (1, 0, 0)), ambar, 0.06),                   # abdomen ámbar
                   *bandas,
                   Capa(Plano(eje_abd(-0.74), (1, 0, 0)), negro, 0.05),                  # punta oscura
                   Capa(Elip((0.3, -0.12, 0), (0.3, 0.14, 0.4)), pelo_osc, 0.1, 0.8),    # pecho oscuro
                   Capa(Elip((0.0, -0.02, 0), (0.07, 0.1, 0.1)), pelo_osc, 0.03),
                   Pelaje(centro=(0.25, 0.0, 0), largo=0.5, ancho=0.035, fuerza=0.25, region=Elip((0.25, 0.06, 0), (0.36, 0.3, 0.3))),
                   Moteado(escala=0.05, fuerza=0.1)],
            cabeza=[Capa(Elip((0.74, 0.06, 0.18), (0.11, 0.2, 0.09), rot=(0, 0, -15)), ojo_c, 0.02),
                    Capa(Elip((0.74, 0.06, -0.18), (0.11, 0.2, 0.09), rot=(0, 0, -15)), ojo_c, 0.02),
                    Capa(Elip((0.7, 0.16, 0.2), (0.05, 0.05, 0.06)), "5a6878", 0.04, 0.5),     # brillo del ojo
                    Capa(Elip((0.84, 0.02, 0), (0.06, 0.12, 0.1)), "8a7050", 0.05, 0.6),       # pelo de la cara
                    Capa(Elip((0.66, 0.2, 0), (0.08, 0.06, 0.12)), pelo, 0.05, 0.7),       # vértice peludo
                    *[Capa(Elip((0.78, 0.2, z), (0.03, 0.02, 0.02)), "6a5a40", 0.01)       # ocelos
                      for z in (0.0, 0.05, -0.05)],
                    Moteado(escala=0.03, fuerza=0.12)],
            patas=[Capa(Plano((0, -0.2, 0), (0, 1, 0)), "5a4632", 0.05, 0.8),              # tarsos
                   Moteado(escala=0.04, fuerza=0.12)],
            extra=[*venas, Capa(Plano(W(0, 0.85), mul(span, -1)), aclarar(ala_c, 0.3), 0.1, 0.6),
                   Moteado(escala=0.06, fuerza=0.05)]),
        anclas=dict(cabeza=(0.58, 0.06, 0), cola=(-0.9, -0.22, 0), dorso=(0.3, 0.3, 0),
                    lado=O, pecho=(0.5, -0.1, 0.15),
                    cadera=(0.3, -0.1, 0.15), cadera2=(0.3, -0.1, 0.16),
                    cabeza_top=(0.72, 0.26, 0)),
        extra_modo="lado+par",
    )


def cuervo():
    # Cuervo grande: todo negro con brillo azul-violáceo (alas, lomo, nuca),
    # pico robusto y alto, algo curvo, con cerdas nasales que cubren su base,
    # plumas hirsutas en la garganta, alas de primarias en dedos y cola en
    # cuña (las rectrices centrales más largas). Usa la plantilla `ave` y le
    # cambia el pico, la garganta, la cola y la pintura.
    negro, pico_c, brillo, violeta = "303036", "141417", "46506c", "463e58"
    filo = "5c6688"                                # borde de pluma, brillo azulado
    out = ave(negro, negro, negro, pico_c, "1a1a1e", negro, "1c1c22",
              garras="0e0e10", iris="1e1612", ala="ancha", calza=negro, pico=1.0, ceja=0.25,
              cola_larga=1.0, cere=negro, pico_punta=pico_c, remeras="1e1e26")

    def P(x, y, z=0.0):
        return (x, y, z)

    # Cabeza: cuello, nuca, cráneo, mejilla y ceja de la plantilla; fuera su
    # pico de rapaz (4 conos del culmen + mandíbula) y se queda con los ojos.
    base = out["cabeza"]
    assert len(base) >= 10          # (sin ojos en la versión del contorno)
    cuello, ojos_ = base[:5], base[10:]
    bx, by = 0.625, 0.53
    culmen = [P(bx, by + 0.02), P(bx + 0.1, by + 0.03), P(bx + 0.2, by + 0.01), P(bx + 0.28, by - 0.03),
              P(bx + 0.31, by - 0.07)]
    pico = [Cono(culmen[i], culmen[i + 1], r0, r1, pico_c, suave=0.03 if i == 0 else 0.02)
            for i, (r0, r1) in enumerate(((0.068, 0.058), (0.058, 0.044), (0.044, 0.026), (0.026, 0.007)))]
    cabeza = [*cuello, *pico,
              # mandíbula: alta en la base y recta, bajo la maxila
              elip_entre(P(bx - 0.01, by - 0.055), P(bx + 0.26, by - 0.06), 0.042, 0.028, pico_c, suave=0.02),
              # cerdas nasales sobre la base del pico
              elip_entre(P(bx - 0.02, by + 0.045), P(bx + 0.1, by + 0.04), 0.034, 0.032, negro, suave=0.03),
              # plumas hirsutas de la garganta: mechones en punta hacia abajo
              *[Cono(P(0.56 + dx, 0.43, z), P(0.6 + dx, 0.25 + dy, z * 1.5), 0.045, 0.008, negro, suave=0.015)
                for dx, dy, z in ((0.02, 0.0, 0.0), (0.0, 0.02, 0.055), (0.0, 0.02, -0.055),
                                  (-0.06, 0.03, 0.03), (-0.06, 0.03, -0.03))],
              *ojos_]
    out["cabeza"] = cabeza

    # Cola en cuña: misma base y dirección que la plantilla, contorno con las
    # rectrices centrales más largas.
    ang = math.radians(180 + 28)
    u = (math.cos(ang), math.sin(ang), 0.0)
    R = (-0.34, -0.16, 0.0)
    lc = 0.74

    def C2(l, z):
        return add(R, (u[0] * l, u[1] * l, z))

    perfil = [(0.0, 0.07), (0.3 * lc, 0.11), (0.6 * lc, 0.15), (0.78 * lc, 0.15), (0.9 * lc, 0.1),
              (lc, 0.0), (0.9 * lc, -0.1), (0.78 * lc, -0.15), (0.6 * lc, -0.15), (0.3 * lc, -0.11),
              (0.0, -0.07)]
    out["cola"] = [Elip(C2(0.1, 0), (0.17, 0.075, 0.1), negro, rot=(0, 0, 28), suave=0),
                   Lamina([C2(l, z) for l, z in perfil], 0.045, negro, agudos=(5,), curva=-0.012, suave=0.06)]

    pin = out["pintura"]
    pin["torso"] = [Capa(Plano((0, 0.1, 0), (0, -1, 0)), brillo, 0.15, 0.4),             # lomo azulado
                    Capa(Plano((0, -0.1, 0), (0, 1, 0)), oscurecer(negro, 0.8), 0.15, 0.6),  # vientre mate
                    Plumas(dir=(-0.82, -0.57, 0), tam=(0.1, 0.09), fuerza=0.75, borde=filo),
                    Moteado(escala=0.05, fuerza=0.1)]
    pin["cabeza"] = [Capa(Elip(P(0.4, 0.5), (0.14, 0.12, 0.3)), violeta, 0.08, 0.35),         # nuca violácea
                     Capa(Elip(P(0.5, 0.36), (0.1, 0.08, 0.3)), aclarar(negro, 0.08), 0.05, 0.6),  # garganta
                     Capa(Plano((0, 0.4, 0), (0, -1, 0)), brillo, 0.15, 0.4),                  # brillo como el lomo
                     Capa(Elip(culmen[2], (0.2, 0.12, 0.3)), pico_c, 0.02),                  # pico (repinta la mezcla)
                     Capa(Elip(P(bx + 0.14, by + 0.045), (0.1, 0.012, 0.3)), "4a4a52", 0.02, 0.6),  # brillo del culmen
                     Plumas(dir=(-0.6, -1, 0), tam=(0.07, 0.06), fuerza=0.6, borde=filo, centro=P(0.45, 0.45), radio=0.14,
                            region=Plano(P(0.55, 0.5), (1, 0, 0))),
                     Moteado(escala=0.03, fuerza=0.08)]
    pin["cola"] = [Plumas(dir=u, tam=(0.5, 0.07), fuerza=0.6, borde=filo, centro=R, lat=(0, 0, 1)), Moteado(escala=0.05, fuerza=0.1)]
    pin["extra"] = [Capa(Plano((0, 0.6, 0), (0, -1, 0)), brillo, 0.2, 0.5),                # cobertoras con brillo
                    *out.pop("plumas_ala")(filo, 0.75),
                    Moteado(escala=0.05, fuerza=0.1)]
    pin["patas"] = [Moteado(escala=0.04, fuerza=0.12)]
    return out


def pez_piedra():
    # Pez piedra (Synanceia): pez de fondo rechoncho, ~1/3 de alto respecto al
    # largo, sin escamas y cubierto de verrugas; cabeza enorme (≈ 1/3 del
    # cuerpo), ancha y aplanada por arriba, con la boca casi vertical vuelta
    # hacia arriba en el frente y ojos pequeños y saltones en lo alto; cresta
    # de espinas dorsales venenosas envueltas en piel verrugosa (rasgo
    # Espinas, en el torso); pectorales enormes en abanico, apoyadas en el
    # fondo; pedúnculo corto y caudal redondeada. Color de camuflaje: pardo
    # grisáceo moteado con parches rojizos y ocres, vientre algo más claro.
    pardo, gris, rojo, ocre = "6e5e4e", "7c7468", "8c4a38", "a08458"
    oscuro, claro, boca = "3a3029", "b4a690", "2a2020"

    def manchas(xs):
        """Parches de camuflaje (simétricos en Z: la textura de ±Z es común)."""
        return [Capa(Elip((x, y, 0), (r, r * 0.7, 0.8), rot=(0, 0, 25 * (i % 3 - 1))), col, 0.05, 0.7)
                for i, (x, y, r, col) in enumerate(xs)]

    def camuflaje():
        return [lomo(0.12, oscurecer(pardo, 0.8), 0.15, 0.6), vientre(-0.2, claro, 0.12)]

    # verrugas: bultos SDF por los costados y el lomo (el torso no se refleja)
    bultos = ((0.5, 0.2, 0.24, 0.08), (0.2, 0.24, 0.25, 0.08), (-0.15, 0.18, 0.21, 0.07),
              (0.35, 0.02, 0.32, 0.08), (0.0, 0.04, 0.3, 0.08), (-0.4, 0.07, 0.19, 0.06),
              (0.6, -0.1, 0.3, 0.07), (-0.2, -0.08, 0.25, 0.07), (0.7, 0.18, 0.2, 0.07))
    verrugas = [Elip((x, y, z * s), (r, r * 0.8, r * 0.7), pardo, suave=0.05) for x, y, z, r in bultos for s in (1, -1)]
    # la cima de cada verruga, más clara (resalta el relieve)
    cimas = [Capa(Elip((x, y, z * 1.25), (r * 0.8, r * 0.7, z * 0.5)), claro, 0.03, 0.45) for x, y, z, r in bultos]

    # cresta dorsal: una vela por espina (cada una en estrella desde su centro),
    # fundidas en una hilera de puntas con membrana verrugosa
    espinas = []
    for x, h in ((0.62, 0.22), (0.46, 0.28), (0.3, 0.3), (0.14, 0.28), (-0.02, 0.25), (-0.18, 0.21),
                 (-0.34, 0.17), (-0.5, 0.12)):
        yb = 0.3 - 0.25 * max(0.0, 0.1 - x) ** 2
        espinas.append(Lamina([(x + 0.1, yb - 0.06, 0), (x - 0.03, yb + h, 0), (x - 0.11, yb - 0.06, 0)],
                              0.09, pardo, agudos=(1,), borde=0.6, suave=0.05))

    # pectoral en abanico (local): hacia fuera, abajo y algo atrás, ancha y redonda
    eje = norm((-0.4, -0.14, 0.9))
    cuerda = norm(sub((1.0, 0.0, 0.0), mul(eje, dot((1.0, 0.0, 0.0), eje))))
    perfil = [(0.0, 0.12), (0.18, 0.2), (0.34, 0.2), (0.46, 0.1), (0.5, -0.05), (0.45, -0.2),
              (0.32, -0.29), (0.16, -0.26), (0.0, -0.12)]
    aleta = [add(mul(eje, 1.25 * s), mul(cuerda, 1.25 * t)) for s, t in perfil]
    cara = cross(cuerda, eje)
    cara = cara if cara[1] > 0 else mul(cara, -1.0)        # normal de la cara de arriba

    return dict(
        torso=[Elip((0.15, 0.0, 0), (0.75, 0.3, 0.33), pardo, suave=0),
               Elip((0.3, -0.1, 0), (0.55, 0.2, 0.35), pardo, suave=0.15),        # vientre ancho, apoyado
               Elip((0.38, 0.12, 0), (0.45, 0.2, 0.28), pardo, suave=0.15),       # joroba tras la cabeza
               Cono((-0.2, 0.0, 0), (-0.78, 0.03, 0), 0.27, 0.12, pardo, suave=0.25),
               *verrugas, *espinas],
        # cabeza enorme y chata: base con la sección del torso, cráneo ancho y
        # plano, mejillas óseas, mandíbula que sube por delante (boca vertical)
        cabeza=[Elip((0.82, 0.0, 0), (0.3, 0.29, 0.3), pardo, suave=0),
                Elip((1.02, 0.0, 0), (0.3, 0.17, 0.38), pardo, suave=0.12),        # cráneo ancho y chato
                Elip((0.98, -0.13, 0), (0.26, 0.13, 0.35), pardo, suave=0.1),      # mejillas
                elip_entre((1.02, -0.2, 0), (1.28, 0.06, 0), 0.26, 0.11, pardo, suave=0.08),  # mandíbula alzada
                *[Elip((1.05, 0.18, 0.12 * s), (0.075, 0.075, 0.065), pardo, suave=0.04) for s in (1, -1)],  # órbitas
                *[Elip((0.92, -0.04, 0.35 * s), (0.08, 0.07, 0.05), pardo, suave=0.05) for s in (1, -1)],  # verrugas
                *[Elip((1.1, -0.12, 0.28 * s), (0.06, 0.05, 0.05), pardo, suave=0.05) for s in (1, -1)],
                *ojos((1.075, 0.23, 0.145), 0.032, iris="9a7040", dir=(0.35, 0.75, 0.55))],
        pata=[Lamina(aleta, 0.06, pardo, curva=0.02, suave=0.04)],
        cola=[*cadena([(-0.7, 0.03, 0), (-0.95, 0.04, 0), (-1.08, 0.05, 0)], [0.12, 0.1, 0.075], pardo),
              # caudal redondeada, vertical
              Lamina([(-1.0, 0.1, 0), (-1.12, 0.24, 0), (-1.28, 0.3, 0), (-1.4, 0.2, 0), (-1.44, 0.04, 0),
                      (-1.4, -0.12, 0), (-1.28, -0.22, 0), (-1.12, -0.17, 0), (-1.0, -0.04, 0)],
                     0.06, pardo, suave=0.06),
              # dorsal blanda y anal, bajas, sobre el pedúnculo
              Lamina([(-0.72, 0.1, 0), (-0.8, 0.23, 0), (-0.95, 0.21, 0), (-1.0, 0.1, 0)],
                     0.05, pardo, suave=0.04),
              Lamina([(-0.72, -0.06, 0), (-0.8, -0.18, 0), (-0.93, -0.17, 0), (-0.98, -0.05, 0)],
                     0.05, pardo, suave=0.04)],
        extra=[],
        pintura=dict(
            torso=[*camuflaje(),
                   *manchas([(0.4, 0.05, 0.14, rojo), (0.0, 0.2, 0.12, ocre), (-0.35, -0.02, 0.12, rojo),
                             (0.2, -0.12, 0.1, gris), (-0.6, 0.12, 0.08, oscuro), (0.6, 0.25, 0.08, oscuro),
                             (-0.15, -0.15, 0.1, ocre)]),
                   *cimas,
                   lomo(0.45, claro, 0.06, 0.5),                    # puntas de las espinas
                   Escamas(tam=0.08, fuerza=0.4, irregular=0.9), Moteado(escala=0.05, fuerza=0.15),
                   Moteado(escala=0.12, fuerza=0.25, col=rojo)],
            cabeza=[*camuflaje(),
                    *manchas([(0.95, 0.05, 0.1, rojo), (1.15, 0.12, 0.06, ocre), (0.85, -0.12, 0.08, gris)]),
                    # boca vuelta hacia arriba: hendidura ancha en el frente
                    # con las comisuras que bajan por las mejillas
                    Capa(Elip((1.26, 0.07, 0), (0.1, 0.018, 0.22)), boca, 0.012, 0.95),
                    *[Capa(Elip((1.2, 0.02, 0.2 * s), (0.12, 0.016, 0.06), rot=(-50 * s, 0, 0)), boca, 0.012, 0.9)
                      for s in (1, -1)],
                    Capa(Elip((1.25, 0.03, 0), (0.06, 0.03, 0.2)), claro, 0.03, 0.5),   # labio inferior
                    Escamas(tam=0.07, fuerza=0.35, irregular=0.9), Moteado(escala=0.05, fuerza=0.15),
                    Moteado(escala=0.12, fuerza=0.25, col=rojo)],
            patas=[Capa(Plano((0, 0, 0), cara), mezclar(M.color(claro), M.color(ocre), 0.5), 0.006),
                   Capa(Plano(mul(eje, 0.38), mul(eje, -1.0)), oscuro, 0.05, 0.75),   # borde oscuro
                   Moteado(escala=0.05, fuerza=0.2), Moteado(escala=0.1, fuerza=0.2, col=rojo)],
            cola=[*camuflaje(),
                  Capa(Plano((-1.3, 0, 0), (1, 0, 0)), oscuro, 0.06, 0.7),             # borde de la caudal
                  Capa(Elip((-1.15, 0.02, 0), (0.06, 0.25, 0.3)), rojo, 0.05, 0.5),    # banda
                  Escamas(tam=0.08, fuerza=0.35, irregular=0.9),
                  Moteado(escala=0.12, fuerza=0.25, col=rojo)]),
        anclas=dict(cabeza=(0.72, 0.0, 0), cola=(-0.72, 0.03, 0), dorso=(0.1, 0.3, 0),
                    cadera2=(0.5, -0.17, 0.27), lado=(0.1, 0.05, 0.3), cadera=(0.5, -0.2, 0.22),
                    pecho=(0.6, -0.2, 0.22), cabeza_top=(1.0, 0.25, 0)),
    )


def liebre():
    # Liebre europea (torso ≈ 1,3 de largo): cuerpo esbelto y alto de ancas,
    # lomo arqueado, pecho estrecho, cuello corto; cabeza ≈ 1/4 del cuerpo, de
    # perfil romo, ojos grandes y saltones muy laterales (ámbar); orejas
    # larguísimas (≈ 1,5 veces la cabeza) con la punta negra (rasgo Orejas
    # grandes, en la cabeza); patas finas y largas con pies alargados (la
    # misma pata va delante y detrás: compromiso entre la mano fina y el pie
    # largo); cola corta alzada, negra por arriba y blanca por debajo.
    # Color: pardo agutí entrecano, flancos y pecho leonados, vientre blanco.
    pardo, lomo_c, leon, blanco = "9c7a52", "5e4630", "b88c5a", "efe9df"
    negro, rosa, ojo_c = NEGRO, "c8a090", "e8dccb"

    # Oreja +Z: base B, eje A (arriba y muy atrás, algo fuera), normal N
    # (abre hacia fuera-delante), ancho W. La de -Z es su espejo.
    B = (0.6, 0.4, 0.06)
    A = norm((-0.38, 0.86, 0.34))
    N = norm(sub((0.4, 0.0, 1.0), mul(A, dot((0.4, 0.0, 1.0), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.055, 0.0), (-0.07, 0.1), (-0.072, 0.24), (-0.06, 0.38), (-0.03, 0.51), (0.0, 0.55),
                    (0.03, 0.51), (0.06, 0.38), (0.072, 0.24), (0.07, 0.1), (0.055, 0.0)]

    def espejo(p, lado):
        return (p[0], p[1], p[2] * lado)

    def contorno(esc=1.0, dn=0.0, lado=1):
        cx = sum(t for t, _ in perfil_oreja) / len(perfil_oreja)
        cy = sum(s for _, s in perfil_oreja) / len(perfil_oreja)
        return [espejo(add(B, add(add(mul(W, cx + (t - cx) * esc), mul(A, cy + (s - cy) * esc)), mul(N, dn))), lado)
                for t, s in perfil_oreja]

    def curva(lado):
        """Cuchara: el centro se hunde hacia atrás (-N)."""
        return 0.01 if dot(Lamina(contorno(lado=lado), 0.05, pardo).n, espejo(N, lado)) < 0 else -0.01

    def oreja(lado):
        return Lamina(contorno(lado=lado), 0.05, pardo, agudos=(5,), curva=curva(lado), suave=0.03)

    def pintura_oreja(lado):
        interior = mezclar(M.color(rosa), M.color(leon), 0.5)
        return [Capa(Lamina(contorno(0.8, 0.02, lado), 0.03, rosa, curva=curva(lado)), interior, 0.02, 0.7),
                Capa(Elip(espejo(add(B, mul(A, 0.52)), lado), (0.09, 0.09, 0.09)), negro, 0.03)]   # punta negra

    return dict(
        torso=[Elip((-0.02, 0.06, 0), (0.55, 0.17, 0.15), pardo, suave=0),                  # tronco
               Elip((0.3, 0.0, 0), (0.24, 0.2, 0.15), pardo, suave=0.14),                   # pecho
               Elip((-0.32, 0.13, 0), (0.32, 0.24, 0.18), pardo, rot=(0, 0, 12), suave=0.15),  # ancas altas
               Elip((-0.05, 0.14, 0), (0.4, 0.1, 0.13), pardo, rot=(0, 0, 6), suave=0.12),   # lomo arqueado
               *[Elip((-0.36, -0.02, 0.09 * s), (0.22, 0.2, 0.09), pardo, rot=(0, 0, 15), suave=0.1)  # muslos
                 for s in (1, -1)]],
        cabeza=[Cono((0.38, 0.08, 0), (0.58, 0.27, 0), 0.13, 0.1, pardo, suave=0),          # cuello
                Elip((0.64, 0.31, 0), (0.15, 0.115, 0.11), pardo, suave=0.08),             # cráneo
                Elip((0.68, 0.26, 0), (0.12, 0.09, 0.115), pardo, suave=0.08),             # mejillas
                Elip((0.79, 0.25, 0), (0.1, 0.075, 0.075), pardo, rot=(0, 0, -15), suave=0.07),  # hocico romo
                Elip((0.86, 0.26, 0), (0.035, 0.04, 0.055), pardo, suave=0.04),            # belfo
                oreja(1), oreja(-1),
                *ojos((0.7, 0.33, 0.095), 0.034, iris="a87028", dir=(0.15, 0.2, 1))],
        # pata fina y larga; pie alargado (liebre)
        pata=[*cadena([(0, 0.06, 0), (0.02, -0.18, 0), (-0.03, -0.37, 0), (0.0, -0.47, 0)],
                      [0.09, 0.05, 0.036, 0.03], pardo),
              Elip((0.06, -0.485, 0), (0.1, 0.026, 0.04), pardo, suave=0.04)],
        # cola corta alzada en borla
        cola=[*cadena([(-0.6, 0.12, 0), (-0.7, 0.15, 0)], [0.05, 0.06], pardo, suave=0.04),
              Elip((-0.73, 0.15, 0), (0.08, 0.085, 0.075), blanco, rot=(0, 0, 30), suave=0.05)],
        extra=[],
        pintura=dict(
            torso=[Capa(Elip((0.0, 0.0, 0), (0.55, 0.12, 0.6)), leon, 0.12, 0.6),            # flancos leonados
                   lomo(0.13, lomo_c, 0.1, 0.75),
                   vientre(-0.08, blanco, 0.06),
                   Capa(Elip((0.48, -0.02, 0), (0.12, 0.14, 0.6)), leon, 0.08, 0.8),          # pecho
                   Pelaje(dir=(-1, -0.25, 0), largo=0.12, ancho=0.035, fuerza=0.28), Moteado(escala=0.08, fuerza=0.2, col=lomo_c)],
            cabeza=[lomo(0.38, lomo_c, 0.06, 0.6),
                    Capa(Elip((0.66, 0.24, 0), (0.12, 0.07, 0.6)), leon, 0.06, 0.6),          # mejilla
                    Capa(Plano((0.6, 0.18, 0), (-0.5, 1, 0)), blanco, 0.05),                  # garganta
                    Capa(Elip((0.7, 0.33, 0.1), (0.055, 0.05, 0.6)), ojo_c, 0.02, 0.8),       # anillo claro
                    Capa(Elip((0.8, 0.22, 0), (0.07, 0.03, 0.6)), blanco, 0.03, 0.7),         # bigotera
                    Capa(Elip((0.885, 0.275, 0), (0.02, 0.02, 0.03)), "4a3a34", 0.01, 0.8),   # nariz
                    Capa(Elip((0.87, 0.235, 0), (0.006, 0.03, 0.04)), "4a3a34", 0.008, 0.7),  # labio partido
                    *pintura_oreja(1), *pintura_oreja(-1),
                    *borde_ojo((0.7, 0.33, 0.095), 0.025),
                    Pelaje(dir=(-1, -0.4, 0), largo=0.1, ancho=0.035, fuerza=0.18, region=Plano((0.78, 0, 0), (1, 0, 0)))],
            patas=[Capa(Plano((0, -0.2, 0), (0, 1, 0)), leon, 0.12, 0.7),
                   Capa(Plano((0, -0.42, 0), (0, 1, 0)), blanco, 0.06, 0.55),
                   Pelaje(dir=(0, -1, 0), largo=0.14, ancho=0.035, fuerza=0.16)],
            cola=[Capa(Plano((-0.7, 0.2, 0), (0.15, -1, 0)), negro, 0.025, 0.9),            # negra por arriba
                  Pelaje(dir=(-1, -0.25, 0), largo=0.1, ancho=0.035, fuerza=0.15)]),
        anclas=dict(cabeza=(0.5, 0.15, 0), cola=(-0.6, 0.12, 0), dorso=(0, 0.22, 0),
                    cadera=(0.34, -0.08, 0.11), cadera2=(0.0, -0.08, 0.12), pecho=(0.4, -0.12, 0.12),
                    lado=(0, 0.05, 0.17), cabeza_top=(0.62, 0.43, 0)),
    )


def ajolote():
    # Ajolote (leucístico): salamandra neoténica de ~25 cm, cuerpo cilíndrico
    # algo deprimido y bajo, con surcos costales; cabeza ancha y aplanada, más
    # ancha que el cuello, hocico romo y boca muy ancha que sube en las
    # comisuras («sonrisa»); ojos pequeños, negros y sin párpados, en lo alto
    # de los lados. Tres pares de branquias externas plumosas detrás de la
    # cabeza (raquis + filamentos), abiertas hacia atrás y arriba. Patas cortas
    # y finas, abiertas al costado, con dedos delgados. Cola ≈ 40 % del largo,
    # aplanada de lado, con aleta que nace en el lomo y rodea la punta. Color:
    # rosa blanquecino translúcido, branquias rojo frambuesa, aleta más clara.
    piel, lomo_c, panza = "f2d2cc", "e8c2bc", "f8e4de"
    branq, raquis, aleta = "c8405a", "e48a98", "f4dcd6"
    surco, boca = "d4a8a2", "a05a5e"

    # Branquia: lámina explícita dentada (filamentos) del raquis `b` -> `t`, en
    # el plano de normal ~ ±Z. Explícita y no SDF: con 6 láminas finas la SDF
    # de la cabeza se simplifica mal y el casco del contorno las une con velos.
    # El raquis claro y los filamentos oscuros van pintados.
    def branquia(b, t, ancho, s):
        b, t = (b[0], b[1], b[2] * s), (t[0], t[1], t[2] * s)
        u = norm(sub(t, b))
        w = norm(cross((0.0, 0.0, s), u))           # perpendicular en el plano de la lámina
        lg = math.dist(b, t)

        def q(f, a):
            return add(add(b, mul(u, lg * f)), mul(w, a * ancho))
        lado = [(0.22, 0.3), (0.55, 1.0), (0.84, 0.8)]
        pts = [q(0.0, 0.0)] + [q(f, a) for f, a in lado] + [t] + [q(f, -a) for f, a in lado[::-1]]
        return L(pts, 0.022, branq, curva=0.008 * s)

    # tres pares: arriba (largo, hacia arriba-atrás), medio (atrás), abajo (corto)
    ejes_br = (((0.53, 0.08, 0.14), (0.34, 0.37, 0.31), 0.065),
               ((0.51, 0.03, 0.17), (0.24, 0.16, 0.39), 0.06),
               ((0.51, -0.03, 0.17), (0.29, -0.06, 0.37), 0.05))
    gills = [branquia(b, t, a, s) for s in (1, -1) for b, t, a in ejes_br]
    pint_br = []
    for s in (1, -1):
        for b, t, a in ejes_br:
            bb, tt = (b[0], b[1], b[2] * s), (t[0], t[1], t[2] * s)
            u = norm(sub(tt, bb))
            w = norm(cross((0.0, 0.0, s), u))
            lg = math.dist(bb, tt)
            # filamentos: barbas oscuras en espiga, inclinadas hacia la punta
            for f in (0.3, 0.42, 0.54, 0.66, 0.78, 0.9):
                c0 = add(bb, mul(u, lg * f))
                for sw in (1, -1):
                    c1 = add(add(c0, mul(u, lg * 0.12)), mul(w, sw * a * 1.3))
                    pint_br.append(Capa(elip_entre(c0, c1, 0.03, 0.007, branq), oscurecer(branq, 0.65), 0.008, 0.6))
            pint_br.append(Capa(Cono(bb, tt, 0.014, 0.007, raquis), raquis, 0.01, 0.9))

    # mano/pie en local: palma aplanada con cuatro dedos finos abiertos
    def mano():
        c = (0.05, -0.135, 0.17)
        dedos = []
        for ang, lg in ((60, 0.075), (20, 0.085), (-20, 0.08), (-60, 0.065)):
            a = math.radians(ang)
            dedos.append((c[0] + lg * math.cos(a), c[1], c[2] + lg * math.sin(a) * 0.9 + 0.02))
        pts = [(c[0] - 0.03, c[1], c[2] - 0.025)]
        for i, d in enumerate(dedos):
            pts.append(d)
            if i < 3:
                m = dedos[i + 1]
                pts.append((c[0] + (d[0] + m[0] - 2 * c[0]) * 0.32, c[1],
                            c[2] + (d[2] + m[2] - 2 * c[2]) * 0.32 + 0.008))
        pts.append((c[0] - 0.03, c[1], c[2] + 0.035))
        return Lamina(pts, 0.05, piel, agudos=(1, 3, 5, 7), borde=0.6, suave=0.03)

    return dict(
        torso=[Elip((-0.02, 0.0, 0), (0.56, 0.15, 0.17), piel, suave=0),
               Elip((0.3, -0.01, 0), (0.26, 0.145, 0.18), piel, suave=0.14),       # hombros
               Elip((-0.34, -0.005, 0), (0.26, 0.145, 0.175), piel, suave=0.14),   # pelvis
               Elip((0.0, -0.07, 0), (0.48, 0.09, 0.16), piel, suave=0.12),        # vientre plano
               Cono((-0.4, 0.0, 0), (-0.62, 0.01, 0), 0.14, 0.1, piel, suave=0.12)],
        # cabeza ancha y plana (más que el cuello) + hocico romo + mandíbula + branquias
        cabeza=[Elip((0.47, 0.0, 0), (0.12, 0.135, 0.17), piel, suave=0),          # base = sección del torso
                Elip((0.66, 0.01, 0), (0.22, 0.12, 0.22), piel, suave=0.12),       # cráneo ancho y chato
                Elip((0.8, -0.005, 0), (0.12, 0.09, 0.17), piel, suave=0.1),       # hocico romo
                Elip((0.68, -0.07, 0), (0.22, 0.06, 0.2), piel, suave=0.08),       # mandíbula
                *gills],
        pata=[*cadena([(0, 0.0, 0), (0.02, -0.03, 0.12), (0.04, -0.12, 0.16)], [0.045, 0.03, 0.022], piel),
              mano()],
        # cola aplanada de lado: núcleo comprimido + aleta que nace en el lomo y rodea la punta
        cola=[Elip((-0.56, 0.0, 0), (0.26, 0.14, 0.14), piel, suave=0),
              Elip((-0.92, 0.02, 0), (0.32, 0.075, 0.05), piel, suave=0.1),
              Lamina([(-0.42, 0.15, 0), (-0.62, 0.2, 0), (-0.9, 0.2, 0), (-1.15, 0.14, 0), (-1.34, 0.04, 0),
                      (-1.2, -0.06, 0), (-0.95, -0.1, 0), (-0.7, -0.09, 0), (-0.6, -0.03, 0)],
                     0.05, aleta, agudos=(4,), borde=0.6, suave=0.05)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.08, lomo_c, 0.1, 0.6), vientre(-0.08, panza, 0.08),
                   # surcos costales (tenues, en los flancos)
                   *[Capa(Elip((x, -0.02, 0), (0.008, 0.09, 0.6)), surco, 0.02, 0.45)
                     for x in (0.28, 0.19, 0.1, 0.01, -0.08, -0.17, -0.26)],
                   Moteado(escala=0.05, fuerza=0.06), Moteado(escala=0.12, fuerza=0.06, col="e0aca4")],
            cabeza=[lomo(0.06, lomo_c, 0.08, 0.5), vientre(-0.08, panza, 0.06),
                    # sonrisa: comisura a comisura por delante, subiendo atrás
                    Capa(Elip((0.8, -0.04, 0), (0.2, 0.006, 0.6), rot=(0, 0, 6)), boca, 0.008, 0.85),
                    Capa(Elip((0.6, -0.025, 0), (0.05, 0.005, 0.6), rot=(0, 0, -18)), boca, 0.008, 0.7),
                    # ojos pequeños, negros, sin párpado (pintados: el presupuesto va a las branquias)
                    Capa(Elip((0.75, 0.07, 0), (0.019, 0.017, 0.6)), "141416", 0.006),
                    Capa(Elip((0.755, 0.076, 0), (0.005, 0.005, 0.6)), "f4f4f4", 0.003, 0.9),
                    *pint_br,
                    Capa(Elip((0.935, 0.02, 0.03), (0.008, 0.006, 0.008)), boca, 0.006, 0.6),   # narinas
                    Capa(Elip((0.935, 0.02, -0.03), (0.008, 0.006, 0.008)), boca, 0.006, 0.6),
                    Moteado(escala=0.05, fuerza=0.06)],
            patas=[Moteado(escala=0.04, fuerza=0.05)],
            cola=[lomo(0.06, lomo_c, 0.08, 0.5),
                  Capa(Plano((0, 0.15, 0), (0, -1, 0)), aleta, 0.04, 0.6),
                  Capa(Plano((0, -0.09, 0), (0, 1, 0)), aleta, 0.04, 0.6),
                  Moteado(escala=0.06, fuerza=0.05)]),
        anclas=dict(cabeza=(0.45, 0.0, 0), cola=(-0.48, 0.0, 0), dorso=(0.0, 0.15, 0),
                    cadera=(0.3, -0.06, 0.15), cadera2=(-0.02, -0.06, 0.15), pecho=(0.38, -0.1, 0.15),
                    lado=(0.0, 0.03, 0.17), cabeza_top=(0.68, 0.13, 0)),
        extra_modo="dorso",
    )


def nutria():
    # Nutria europea: cuerpo largo, bajo y flexible (largo ≈ 3,5 veces el alto),
    # cuello grueso casi tan ancho como la cabeza, lomo arqueado con la grupa
    # algo más alta; cabeza plana y ancha de hocico romo, almohadillas de los
    # bigotes abultadas, trufa oscura, ojos pequeños en lo alto, orejas
    # diminutas y redondas. Patas cortas con pies anchos palmeados. Cola ≈ 2/3
    # del cuerpo, gruesa en la base y afilada, algo aplanada. Color: pardo
    # chocolate (más oscuro en el lomo), vientre algo más claro y garganta,
    # mejillas y labio superior crema.
    pardo, lomo_c, panza = "634430", "3e2a1c", "8c6c50"
    crema, trufa, bigote = "d6c2a0", "2a2220", "e0d8c8"

    # bigotes: tubos finos desde la almohadilla, hacia atrás-fuera (los dos lados)
    def bigotes():
        out = []
        for s in (1, -1):
            for dy, dx in ((0.03, -0.02), (0.01, 0.0), (-0.01, -0.03)):
                a = (0.98, 0.075 + dy, 0.07 * s)
                b = (0.86 + dx, 0.06 + dy * 2.2, 0.24 * s)
                out.append(tubo([a, b], [0.005, 0.002], bigote, lados=3, tapas=False))
        return out

    return dict(
        torso=[Elip((-0.05, 0.03, 0), (0.62, 0.16, 0.17), pardo, suave=0),
               Elip((0.3, 0.0, 0), (0.3, 0.165, 0.175), pardo, suave=0.14),           # pecho
               Elip((-0.42, 0.06, 0), (0.28, 0.18, 0.18), pardo, rot=(0, 0, -6), suave=0.14),  # grupa alta
               Elip((-0.05, -0.05, 0), (0.5, 0.1, 0.15), pardo, suave=0.12),          # vientre
               Cono((0.35, 0.02, 0), (0.58, 0.05, 0), 0.16, 0.14, pardo, suave=0.12)],
        # cuello grueso + cráneo plano y ancho + hocico romo con almohadillas
        cabeza=[Cono((0.5, 0.04, 0), (0.74, 0.08, 0), 0.15, 0.125, pardo, suave=0),
                Elip((0.8, 0.105, 0), (0.15, 0.095, 0.14), pardo, suave=0.1),         # cráneo plano y ancho
                Elip((0.92, 0.075, 0), (0.08, 0.06, 0.1), pardo, suave=0.08),        # hocico romo
                *[Elip((0.95, 0.065, 0.042 * s), (0.055, 0.042, 0.05), pardo, suave=0.05) for s in (1, -1)],
                Elip((0.86, 0.025, 0), (0.1, 0.035, 0.07), pardo, suave=0.05),       # barbilla
                Elip((1.0, 0.095, 0), (0.025, 0.022, 0.035), trufa, suave=0.02),     # trufa
                *[Elip((0.72, 0.175, 0.118 * s), (0.032, 0.034, 0.022), pardo, rot=(0, 25 * s, 0), suave=0.03)
                  for s in (1, -1)],                                                  # orejas diminutas
                *ojos((0.895, 0.137, 0.105), 0.019, iris="1e1410", dir=(0.4, 0.35, 1)),
                *bigotes()],
        # pata corta y robusta + pie ancho palmeado
        pata=[*cadena([(0, 0.03, 0), (-0.02, -0.1, 0.01), (0.01, -0.18, 0.02), (0.03, -0.2, 0.025)],
                      [0.075, 0.05, 0.04, 0.038], pardo),
              Elip((0.065, -0.215, 0.025), (0.085, 0.022, 0.065), pardo, suave=0.04)],      # pie ancho palmeado
        cola=[*cadena([(-0.6, 0.06, 0), (-0.8, 0.03, 0), (-1.0, -0.02, 0), (-1.18, -0.08, 0), (-1.32, -0.13, 0)],
                      [0.12, 0.095, 0.07, 0.045, 0.02], pardo, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.08, lomo_c, 0.12, 0.85), vientre(-0.08, panza, 0.08),
                   Capa(Elip((0.5, -0.13, 0), (0.16, 0.06, 0.6)), aclarar(panza, 0.25), 0.06, 0.7),   # pecho claro
                   Pelaje(dir=(-1, -0.25, 0), largo=0.2, ancho=0.035, fuerza=0.34)],
            cabeza=[lomo(0.16, lomo_c, 0.06, 0.6),
                    Capa(Plano((0.6, 0.01, 0), (-0.13, 1, 0)), crema, 0.04),           # garganta
                    Capa(Elip((0.92, 0.045, 0), (0.1, 0.028, 0.6), rot=(0, 0, -6)), crema, 0.025, 0.85),  # labio sup. y mejillas
                    Capa(Elip((1.005, 0.095, 0), (0.03, 0.027, 0.04)), trufa, 0.01),
                    Capa(Elip((0.93, 0.045, 0), (0.08, 0.005, 0.6), rot=(0, 0, -5)), trufa, 0.008, 0.6),  # boca
                    *borde_ojo((0.895, 0.137, 0.105), 0.016),
                    Pelaje(dir=(-1, -0.2, 0), largo=0.14, ancho=0.035, fuerza=0.24, region=Plano((0.88, 0, 0), (1, 0, 0)))],
            patas=[Capa(Plano((0, -0.15, 0), (0, 1, 0)), lomo_c, 0.08, 0.6),
                   *[Capa(Elip((0.08, -0.21, 0.025 + dz), (0.06, 0.03, 0.004)), oscurecer(lomo_c, 0.7), 0.01, 0.6)
                     for dz in (-0.03, 0.0, 0.03)],                                       # dedos
                   Pelaje(dir=(0, -1, 0), largo=0.12, ancho=0.035, fuerza=0.2)],
            cola=[lomo(0.0, lomo_c, 0.1, 0.7), vientre(-0.1, pardo, 0.1),
                  Pelaje(dir=(-1, -0.25, 0), largo=0.2, ancho=0.035, fuerza=0.3)]),
        anclas=dict(cabeza=(0.5, 0.04, 0), cola=(-0.62, 0.07, 0), dorso=(-0.05, 0.2, 0),
                    cadera=(0.36, -0.06, 0.13), cadera2=(-0.05, -0.06, 0.13), pecho=(0.45, -0.1, 0.14),
                    lado=(0.0, 0.03, 0.17), cabeza_top=(0.8, 0.2, 0)),
        extra_modo="dorso",
    )


# Por nombre (columna `animal` del CSV), no por id: así reordenar el bestiario no los descoloca.
MODELOS = {"Águila": aguila, "Cobra real": cobra_real, "Delfín": delfin,
           "Rata topo": rata_topo, "Halcón peregrino": halcon, "Topo": topo,
           "Fénec": fenec, "Escorpión": escorpion, "Pingüino emperador": pinguino,
           "Lobo": lobo,
           "León": leon,
           "Zorro ártico": zorro_artico,
           "Tortuga caimán": tortuga_caiman,
           "Armadillo": armadillo,
           "Abeja": abeja,
           "Cuervo": cuervo,
           "Pez piedra": pez_piedra,
           "Liebre": liebre,
           "Ajolote": ajolote,
           "Nutria": nutria}

# --------------------------------------------------------------------------
# Maniquí procedural para el resto del bestiario
# --------------------------------------------------------------------------

def maniqui(r):
    base = TYPE_RGB.get(r["tipo1"].strip(), (200, 200, 200))
    acc = TYPE_RGB.get(r["tipo2"].strip(), oscurecer(base, 0.65))
    claro = aclarar(base, 0.45)
    loc = r["locomocion"].strip()
    tiene_cola = r["cola"].strip().lower() in ("sí", "si")
    tx = r["extra"].strip().lower()
    rasgo = r.get("rasgo", "").strip().lower()

    s = dict(anclas={}, extra=[], extra_modo="dorso", pintura={})
    if loc == "2 patas":
        s["torso"] = [Elip((0, 0, 0), (0.45, 0.36, 0.3), base, rot=(0, 0, 20), suave=0),
                      Elip((0.15, -0.05, 0), (0.28, 0.26, 0.25), base, rot=(0, 0, 20), suave=0.1)]
        hc = (0.52, 0.4, 0)
        s["anclas"].update(cabeza=(0.4, 0.28, 0), cola=(-0.38, -0.08, 0), cadera2=(0, -0.2, 0.14))
        s["pata"] = [tubo([(0, 0, 0), (0, -0.22, 0), (0.02, -0.42, 0)], [0.05, 0.042, 0.036], acc, lados=5),
                     B((0.06, -0.43, 0), (0.08, 0.02, 0.05), acc)]
    elif loc in ("6 patas", "8 patas"):
        s["torso"] = [Elip((0.15, 0, 0), (0.3, 0.2, 0.24), base, suave=0),
                      Elip((-0.35, 0.03, 0), (0.38, 0.24, 0.28), acc, suave=0.06)]
        hc = (0.55, 0.02, 0)
        s["anclas"].update(cabeza=(0.42, 0.0, 0), cola=(-0.72, 0.03, 0), cadera=(0.3, -0.08, 0.16))
        s["pata"] = [tubo([(0, 0, 0), (0, 0.08, 0.3), (0, -0.3, 0.45)], [0.035, 0.03, 0.015],
                          oscurecer(base, 0.6), lados=4)]
    elif loc == "Aletas":
        s["torso"] = [Elip((0, 0, 0), (0.9, 0.32, 0.26), base, suave=0),
                      Cono((-0.3, 0, 0), (-0.85, 0.02, 0), 0.25, 0.1, base, suave=0.2)]
        hc = (0.85, 0.0, 0)
        s["anclas"].update(cabeza=(0.72, 0.0, 0), cola=(-0.82, 0.0, 0), cadera2=(0.35, -0.15, 0.2))
        s["pata"] = [L([(0, 0, 0), (0.12, 0, 0.02), (-0.1, -0.15, 0.3), (-0.25, -0.12, 0.25)], 0.04, acc, curva=0.01)]
    elif loc == "Sin patas":
        s["torso"] = [Cono((0.9, 0.02, 0), (0.0, 0.0, 0), 0.14, 0.17, base, suave=0),
                      Cono((0.0, 0.0, 0), (-1.0, 0.0, 0), 0.17, 0.08, base, suave=0.1)]
        hc = (1.12, 0.06, 0)
        s["anclas"].update(cabeza=(1.0, 0.03, 0), cola=(-1.0, 0.0, 0), cadera2=(0.4, -0.12, 0.12))
        s["pata"] = []
    elif loc == "Tentáculos":
        s["torso"] = [Elip((0, 0.1, 0), (0.5, 0.42, 0.42), base, rot=(0, 0, 90), suave=0)]
        hc = (0.36, -0.15, 0)
        s["anclas"].update(cabeza=(0.3, -0.15, 0), cola=(-0.4, 0, 0), cadera2=(0.0, -0.32, 0.22))
        s["pata"] = [tubo([(0, 0, 0), (0.05, -0.3, 0.1), (0.15, -0.55, 0.22)], [0.07, 0.05, 0.015], acc, lados=4)]
    else:  # 4 patas
        s["torso"] = [Elip((0, 0, 0), (0.7, 0.33, 0.3), base, suave=0),
                      Elip((0.35, 0.02, 0), (0.32, 0.31, 0.28), base, suave=0.12)]
        hc = (0.82, 0.2, 0)
        s["anclas"].update(cabeza=(0.62, 0.12, 0), cola=(-0.68, 0.08, 0), cadera=(0.42, -0.12, 0.2),
                           cadera2=(0, -0.12, 0.2))
        s["pata"] = [tubo([(0, 0, 0), (0, -0.24, 0), (0.02, -0.45, 0)], [0.08, 0.065, 0.055], base, lados=6),
                     B((0.04, -0.46, 0), (0.07, 0.02, 0.06), acc)]
    s["pintura"]["torso"] = [vientre(-0.1, claro, 0.1)]

    s["cabeza"] = [Elip(hc, (0.24, 0.2, 0.2), base, suave=0),
                   Elip(add(hc, (0.17, -0.05, 0)), (0.13, 0.1, 0.12), base, suave=0.08),
                   *ojos(add(hc, (0.15, 0.08, 0.13)), 0.025)]
    s["pintura"]["cabeza"] = [vientre(hc[1] - 0.06, claro, 0.06)]
    top = add(hc, (0, 0.18, 0))
    s["anclas"]["cabeza_top"] = top

    if tiene_cola:
        t0 = s["anclas"]["cola"]
        s["cola"] = [tubo([t0, add(t0, (-0.22, 0.03, 0)), add(t0, (-0.45, 0.06, 0))], [0.09, 0.06, 0.025], base, lados=6)]
        if loc == "Aletas":
            t1 = add(t0, (-0.4, 0.05, 0))
            s["cola"].append(L([t1, add(t1, (-0.25, 0.3, 0)), add(t1, (-0.12, 0, 0)), add(t1, (-0.25, -0.3, 0))],
                               0.04, acc))
    else:
        s["cola"] = []

    # EXTRA: solo alas o pinzas (columna `extra`).
    if tx == "alas":
        s["extra"] = [L([(0.2, 0.15, 0.2), (0.0, 0.45, 0.9), (-0.3, 0.38, 0.85), (-0.3, 0.12, 0.2)], 0.04, acc, curva=0.02)]
        s["anclas"]["lado"] = (0, 0.15, 0.2)
        s["extra_modo"] = "lado+par"
    elif tx == "pinzas":
        p = (0.45, -0.1, 0.18)
        s["extra"] = [tubo([p, add(p, (0.2, -0.05, 0.15))], [0.05, 0.04], acc, lados=5),
                      E(add(p, (0.27, -0.06, 0.18)), (0.1, 0.05, 0.06), acc, seg=6, anillos=4)]
        s["anclas"]["pecho"] = p
        s["extra_modo"] = "pecho+par"

    # Rasgo propio (columna `rasgo`): se modela en la ranura donde vive. Torso
    # y cabeza no se reflejan: los rasgos de par llevan sus dos lados.
    def par(f):
        return [f(1), f(-1)]

    def zs(p, lado):
        return (p[0], p[1], p[2] * lado)

    t = top
    if "aleta dorsal" in rasgo:
        s["torso"].append(L([(0.15, 0.28, 0), (-0.1, 0.62, 0), (-0.22, 0.6, 0), (-0.25, 0.28, 0)], 0.05, acc))
    elif "aletas pectorales" in rasgo:
        s["torso"] += par(lambda k: L([zs(q, k) for q in ((0.4, -0.1, 0.22), (0.1, -0.3, 0.7),
                                                         (-0.05, -0.28, 0.65), (0.15, -0.12, 0.22))],
                                      0.04, acc, curva=0.02))
    elif "caparazón" in rasgo or "joroba" in rasgo:
        s["torso"].append(Elip((0, 0.18, 0), (0.6, 0.28, 0.36), acc, suave=0.05))
    elif "aguijón" in rasgo:
        a = s["anclas"]["cola"]
        s["torso"].append(C(add(a, (0.05, 0, 0)), add(a, (-0.25, -0.05, 0)), 0.06, 0.005, NEGRO))
    elif any(k in rasgo for k in ("espina", "púa", "escama", "capucha")):
        s["torso"] += [C((x, 0.25, 0), (x - 0.05, 0.45, 0), 0.06, 0.005, acc) for x in (0.3, 0.05, -0.2)]
    elif "cuerno" == rasgo or "trompa" in rasgo:
        s["cabeza"].append(C(add(t, (0.1, -0.05, 0)), add(t, (0.25, 0.25, 0)), 0.06, 0.008, "f0ebe1"))
    elif "colmillo" in rasgo or "mandíbula" in rasgo:
        s["cabeza"] += par(lambda k: C(zs(add(t, (0.12, -0.18, 0.08)), k), zs(add(t, (0.34, -0.36, 0.12)), k),
                                       0.035, 0.005, "f0ebe1"))
    elif any(k in rasgo for k in ("oreja", "branquia", "martillo")):
        s["cabeza"] += par(lambda k: L([zs(add(t, q), k) for q in ((-0.05, -0.02, 0.06), (0.05, -0.02, 0.1),
                                                                  (0.0, 0.22, 0.28), (-0.08, 0.05, 0.2))],
                                       0.04, acc, curva=0.015))
    elif "cuerno" in rasgo or "cornamenta" in rasgo:
        s["cabeza"] += par(lambda k: C(zs(add(t, (0, -0.02, 0.08)), k), zs(add(t, (0.08, 0.3, 0.18)), k),
                                       0.04, 0.005, "f0ebe1"))
    elif "melena" in rasgo:
        s["cabeza"].append(Elip(add(top, (-0.08, -0.18, 0)), (0.18, 0.32, 0.3), acc, suave=0.05))
    elif "espada" in rasgo:
        s["cabeza"].append(C(add(hc, (0.25, -0.03, 0)), add(hc, (0.8, -0.03, 0)), 0.045, 0.005, acc))
    elif any(k in rasgo for k in ("garra", "espolón", "brazo")) and s["pata"]:
        pie = (0.06, -0.44, 0) if loc != "2 patas" else (0.08, -0.42, 0)
        s["pata"].append(C(pie, add(pie, (0.12, -0.03, 0)), 0.03, 0.005, "f0ebe1"))
    # TODO: colas especiales (prensil, plana, anillada...) y cuello largo usan la forma genérica.
    return s

# --------------------------------------------------------------------------
# Empaquetado
# --------------------------------------------------------------------------

def bbox(ps):
    lo = [min(p[k] for p in ps) for k in range(3)]
    hi = [max(p[k] for p in ps) for k in range(3)]
    return lo, hi


def orientar(ps, ns, ts):
    """Orienta cada triángulo antihorario visto desde fuera (normal geométrica
    en el sentido de las normales de vértice). El GU usa esto para el culling."""
    out = []
    for (a, b, c) in ts:
        gn = cross(sub(ps[b], ps[a]), sub(ps[c], ps[a]))
        nm = add(add(ns[a], ns[b]), ns[c])
        out.append((a, c, b) if dot(gn, nm) < 0 else (a, b, c))
    return out


def swizzle(data, ancho_bytes, alto):
    """Swizzle de textura PSP: bloques de 16 bytes x 8 filas, en orden de filas."""
    out = bytearray(len(data))
    i = 0
    for by in range(alto // 8):
        for bx in range(ancho_bytes // 16):
            for y in range(8):
                src = (by * 8 + y) * ancho_bytes + bx * 16
                out[i:i + 16] = data[src:src + 16]
                i += 16
    return bytes(out)


def alinear16(b):
    return b + b"\0" * ((-len(b)) % 16)


def abgr(rgb):
    r, g, b = rgb
    return (0xFF << 24) | (b << 16) | (g << 8) | r  # 0xAABBGGRR


def generar(fn):
    """Ejecuta la descripción dos veces: modelo normal y versión para el casco."""
    M.CASCO = False
    spec = fn()
    M.CASCO = True
    try:
        casco = fn()
    finally:
        M.CASCO = False
    return spec, casco


def presupuestos(nombre, spec, locomocion):
    if nombre == "patas":
        p = PRESUPUESTO_PATAS // COPIAS_PATA[locomocion]
    elif nombre == "extra" and spec.get("extra_modo", "").endswith("+par"):
        p = 100
    else:
        p = spec.get("presupuesto", {}).get(nombre, PRESUPUESTO[nombre])
        if isinstance(p, tuple):               # (malla, casco): rasgos finos en la silueta
            return p
    return p, int(p * FRACCION_CASCO)


def construir(spec, spec_casco, locomocion):
    # 1) Piezas en coordenadas absolutas (SDF malladas + ojos + explícitas).
    #    La oclusión ambiental de cada pieza tiene en cuenta las formas SDF del
    #    resto del animal (todas en coordenadas absolutas, salvo la pata).
    sdf_de = {}
    for nombre in ("torso", "cabeza", "cola", "extra"):
        fs = [e for e in spec.get(nombre, []) if isinstance(e, M.Forma)]
        if fs:
            sdf_de[nombre] = (lambda q, fs=fs: M.sdf(fs, q))
    # Densidad de malla uniforme: área por triángulo según el tamaño del torso.
    cajas = [f.caja() for f in spec.get("torso", []) if isinstance(f, M.Forma)]
    largo = max((max(c[1][k] for c in cajas) - min(c[0][k] for c in cajas)) for k in range(3)) if cajas else 2.0
    area_tri = M.DENSIDAD * largo * largo
    crudas = {}
    for nombre in PARTES:
        clave = "pata" if nombre == "patas" else nombre
        pres, pres_c = presupuestos(nombre, spec, locomocion)
        otros = [f for n, f in sdf_de.items() if n != nombre] if nombre != "patas" else []
        crudas[nombre] = M.pieza(spec.get(clave, []), spec.get("pintura", {}).get(nombre, []),
                                 pres, pres_c, spec_casco.get(clave, []), otros,
                                 area_tri=None if nombre == "torso" else area_tri,
                                 foco=spec.get("foco", {}).get(nombre))

    # 2) Normalizar: la mayor dimensión del torso mide 1 unidad de modelo.
    lo, hi = bbox([v[0] for v in crudas["torso"]["vs"]])
    esc = 1.0 / max(hi[k] - lo[k] for k in range(3))
    cx, cy, cz = ((lo[k] + hi[k]) / 2 for k in range(3))
    hx, hy, hz = ((hi[k] - lo[k]) / 2 for k in range(3))

    # 3) Anclajes (absolutos) con valores por defecto a partir del torso.
    a = dict(cabeza=(cx + 0.9 * hx, cy + 0.3 * hy, 0), cola=(cx - 0.95 * hx, cy, 0),
             dorso=(cx, cy + 0.9 * hy, 0), lado=(cx, cy + 0.3 * hy, 0.8 * hz),
             pecho=(cx + 0.6 * hx, cy - 0.4 * hy, 0.4 * hz),
             cadera=(cx + 0.6 * hx, lo[1] + 0.3 * 2 * hy, 0.55 * hz),
             cadera2=(cx, lo[1] + 0.3 * 2 * hy, 0.45 * hz))
    a.update(spec.get("anclas", {}))
    if "cabeza_top" not in a:
        clo, chi = bbox([v[0] for v in crudas["cabeza"]["vs"]])
        a["cabeza_top"] = ((clo[0] + chi[0]) / 2, chi[1], 0)

    modo_txt = spec.get("extra_modo", "dorso")
    ubic = modo_txt.split("+")[0]
    extra_modo = EXTRA_UBIC[ubic] | (EXTRA_PAR if modo_txt.endswith("+par") else 0)
    ancla_extra = a["cabeza_top"] if ubic == "cabeza" else a[ubic]
    origen = {"torso": (0.0, 0.0, 0.0), "cabeza": a["cabeza"], "cola": a["cola"],
              "extra": ancla_extra, "patas": (0.0, 0.0, 0.0)}  # la pata ya es local

    # 4) Piezas y cascos en su espacio local, normalizados y orientados.
    locales, cascos = [], {}
    for nombre in PARTES:
        cr = crudas[nombre]
        o = origen[nombre]
        ps = [mul(sub(v[0], o), esc) for v in cr["vs"]]
        ns = [v[1] for v in cr["vs"]]
        locales.append(dict(
            nombre=nombre, ps=ps, ns=ns, cs=[v[2] for v in cr["vs"]], tags=[v[3] for v in cr["vs"]],
            ts=orientar(ps, ns, cr["ts"]), ojos=cr["ojos"],
            color=(lambda p, base=None, o=o, f=cr["color"]: f(add(mul(p, 1.0 / esc), o), base))))
        cvs, cts = cr["casco"]
        cps = [mul(sub(p, o), esc) for (p, _) in cvs]
        cns = [n for (_, n) in cvs]
        cts = orientar(cps, cns, cts)
        cascos[nombre] = ([add(p, mul(n, GROSOR_CONTORNO)) for p, n in zip(cps, cns)], cts)

    # 5) Atlas: UV por vértice (duplicando en bordes de carta) y textura pintada.
    tw = th = 1 << TEX_LOG2
    piezas, img = M.texturizar(locales, tw)
    paleta, indices = M.cuantizar(img, 256)

    anclas_norm = []
    for nombre in ANCLAS:
        p = a[nombre]
        if nombre == "cabeza_top":
            p = sub(p, a["cabeza"])        # en espacio de la cabeza
        anclas_norm += list(mul(p, esc))

    # 6) Cuantizar a int16 con una escala común (quant).
    coords = [c for ps, _, _, _, _ in piezas.values() for p in ps for c in p]
    coords += [c for ps, _ in cascos.values() for p in ps for c in p]
    quant = max((abs(c) for c in coords), default=1.0) * 1.001
    q = lambda c: max(-32767, min(32767, int(round(c / quant * 32767))))
    qn = lambda c: max(-127, min(127, int(round(c * 127))))
    qu = lambda u: max(0, min(32767, int(round(u * 32768))))

    vbytes, ibytes, hvbytes, hibytes, partes = [], [], [], [], []
    vbase = ibase = hvbase = hibase = 0
    tris = {}
    for nombre in PARTES:
        ps, ns, cs, uvs, ts = piezas[nombre]
        for p, n, rgb, uv in zip(ps, ns, cs, uvs):
            vbytes.append(VTX.pack(qu(uv[0]), qu(uv[1]), abgr(rgb), qn(n[0]), qn(n[1]), qn(n[2]),
                                   q(p[0]), q(p[1]), q(p[2])))
        idx = [i + vbase for t in ts for i in t]
        ibytes += [struct.pack("<H", i) for i in idx]

        hv, ht = cascos[nombre] if ps else ([], [])
        for p in hv:
            hvbytes.append(HVTX.pack(q(p[0]), q(p[1]), q(p[2])))
        hidx = [i + hvbase for t in ht for i in t]
        hibytes += [struct.pack("<H", i) for i in hidx]

        lo2, hi2 = bbox(ps) if ps else ([0.0] * 3, [0.0] * 3)
        partes.append(PART.pack(ibase, len(idx), hibase, len(hidx), *lo2, *hi2))
        tris[nombre] = (len(ts), len(ht) if ps else 0)
        vbase += len(ps); ibase += len(idx)
        hvbase += len(hv); hibase += len(hidx)
    assert vbase < 65536 and ibase < 65536 and hvbase < 65536 and hibase < 65536

    # 7) Textura T8 con swizzle + CLUT de 256 colores.
    tex = swizzle(bytes(indices), tw, th)
    paleta = paleta + [(0, 0, 0)] * (256 - len(paleta))
    clut = struct.pack("<256I", *[abgr(c) for c in paleta])

    # 8) Secciones alineadas a 16 B tras la cabecera.
    datos = [b"".join(vbytes), b"".join(ibytes), b"".join(hvbytes), b"".join(hibytes), tex, clut]
    cuentas = [vbase, ibase, hvbase, hibase, tw * th, 256]
    secs, cuerpo, off = [], b"", HEADER_SIZE
    for dd, c in zip(datos, cuentas):
        dd = alinear16(dd)
        secs += [off, c]
        cuerpo += dd
        off += len(dd)

    cab = (HDR.pack(MESH_MAGIC, VERSION, STRIDE, locomocion, extra_modo, TEX_LOG2, TEX_LOG2, quant)
           + ANCHORS.pack(*anclas_norm) + SECCIONES.pack(*secs) + b"".join(partes))
    assert len(cab) == HEADER_SIZE
    return cab + cuerpo, tris

# --------------------------------------------------------------------------
# Orquestación: caché + multiproceso
# --------------------------------------------------------------------------

def _codigo_comun():
    """Código del que dependen TODOS los modelos (sin las descripciones a mano)."""
    src = Path(__file__).read_text(encoding="utf-8")
    for fn in MODELOS.values():
        src = src.replace(inspect.getsource(fn), "")
    # registrar un animal nuevo en MODELOS no debe invalidar la caché de los demás
    ini = src.find("MODELOS = {")
    if ini >= 0:
        src = src[:ini] + src[src.find("}", ini) + 1:]
    return src + Path(M.__file__).read_text(encoding="utf-8")


def _clave(fila, comun):
    h = hashlib.sha1(comun.encode())
    fn = MODELOS.get(fila["animal"].strip())
    if fn:
        h.update(inspect.getsource(fn).encode())
        for aux in (ave, vientre, lomo, borde_ojo):          # plantillas compartidas
            h.update(inspect.getsource(aux).encode())
    h.update(repr(sorted(fila.items())).encode())
    return h.hexdigest()[:16]


def _trabajo(args):
    cid, fila, clave, usar_cache = args
    cache = CACHE / f"{cid}-{clave}.bin"
    if usar_cache and cache.exists():
        return cid, cache.read_bytes(), None, True
    loc = LOCOMOCION[fila["locomocion"].strip()]
    fn = MODELOS.get(fila["animal"].strip()) or (lambda: maniqui(fila))
    spec, casco = generar(fn)
    blob, tris = construir(spec, casco, loc)
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(blob)
    return cid, blob, tris, False


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    usar_cache = "--sin-cache" not in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    with open(DATA / "bestiario.csv", newline="", encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    if args:
        quiero = {int(a) for a in args}
        filas = [r for r in filas if int(r["id"]) in quiero]
    comun = _codigo_comun()
    nombres = {r["animal"].strip() for r in filas}
    if not args:
        sin_fila = sorted(set(MODELOS) - nombres)
        if sin_fila:
            sys.exit(f"ERROR: MODELOS sin animal en bestiario.csv: {sin_fila}")
    tareas = [(int(r["id"]), r, _clave(r, comun), usar_cache) for r in filas]
    por_id = {int(r["id"]): r["animal"].strip() for r in filas}

    t0 = time.time()
    with multiprocessing.Pool() as pool:
        res = pool.map(_trabajo, tareas, chunksize=1)
    max_size, nuevos = 0, 0
    for cid, blob, tris, de_cache in sorted(res, key=lambda r: r[0]):
        destino = OUT / f"{cid}.bin"
        if not destino.exists() or destino.read_bytes() != blob:
            destino.write_bytes(blob)
        max_size = max(max_size, len(blob))
        if not de_cache:
            nuevos += 1
            fn = MODELOS.get(por_id[cid])
            if fn:
                desc = ", ".join(f"{k}{' (por copia)' if k == 'patas' else ''} {a}+{b}"
                                 for k, (a, b) in tris.items() if a)
                print(f"  #{cid:3d} {fn.__name__}: {desc}")
    print(f"Modelos: {len(res)} ({nuevos} generados, {len(res) - nuevos} de caché) en "
          f"{time.time() - t0:.1f}s; mayor {max_size} B")


if __name__ == "__main__":
    main()
