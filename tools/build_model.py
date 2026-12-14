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
VERSION = 4
STRIDE = 20
HDR = struct.Struct("<IHHBBBBf")          # 16 B
ANCHORS = struct.Struct("<24f")           # 8 anclajes x 3 = 96 B
SECCIONES = struct.Struct("<12I")         # 6 x (off, count) = 48 B
PART = struct.Struct("<HHHH6f")           # 32 B
NECK = struct.Struct("<4f")               # radios de la junta torso-cabeza + 2 reservados = 16 B
VTX = struct.Struct("<HHIbbbxhhhxx")      # u, v, color(ABGR), normal int8, pos int16 = 20 B
HVTX = struct.Struct("<hhh")              # casco: solo posición = 6 B (stride que deduce el GE)
HEADER_SIZE = HDR.size + ANCHORS.size + SECCIONES.size + 5 * PART.size + NECK.size
assert HEADER_SIZE == 336 and VTX.size == STRIDE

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
    # Delfín mular, según fotos: tronco fusiforme, melón abombado con pliegue
    # neto sobre el pico y boca entreabierta que sonríe, con la lengua rosada y
    # el filo de dientes claro. Dorsal falciforme, pectorales largas y caudal
    # horizontal, más oscuras. Capa dorsal gris pizarra con reflejos, flancos
    # gris perla y garganta y vientre blancos; franja tenue del ojo al pico.
    gris, oscuro, capa, claro = "a3abb2", "5f676f", "59626b", "f3f0ec"
    aleta, boca, lengua, brillo = "4e565f", "33262a", "c9787c", "c3ccd3"

    def lamina_aleta(raiz, eje, cuerda, perfil):
        """Contorno de aleta: `perfil` = [(s, t)] con s a lo largo de `eje` y t
        a lo largo de `cuerda` (ambos vectores unitarios), desde `raiz`."""
        return [add(raiz, add(mul(eje, s), mul(cuerda, t))) for s, t in perfil]

    def contrasombra():
        """La misma en torso, cabeza y cola, para que no se note la junta."""
        return [lomo(0.09, capa, 0.09, 0.95),
                Capa(Elip((-0.05, 0.12, 0), (0.6, 0.1, 0.8), rot=(0, 0, -6)), capa, 0.1, 0.6),
                vientre(-0.045, claro, 0.06),
                Capa(Elip((-0.6, -0.08, 0), (0.5, 0.075, 0.8), rot=(0, 0, 10)), gris, 0.07, 0.85),
                # reflejos del agua en el lomo
                Capa(Elip((0.62, 0.2, 0), (0.34, 0.016, 0.8), rot=(0, 0, -7)), brillo, 0.05, 0.55),
                Capa(Elip((-0.25, 0.17, 0), (0.36, 0.014, 0.8), rot=(0, 0, 3)), brillo, 0.05, 0.4),
                # franja del ojo a la pectoral
                Capa(Elip((0.95, -0.07, 0), (0.28, 0.022, 0.8), rot=(0, 0, 14)), oscuro, 0.045, 0.45)]

    eje = norm((-0.5, -0.42, 0.76))
    cuerda = norm(sub((1.0, 0.0, 0.0), mul(eje, dot((1.0, 0.0, 0.0), eje))))
    pectoral = lamina_aleta((0, 0, 0), eje, cuerda,
                            [(-0.03, 0.12), (0.14, 0.115), (0.3, 0.07), (0.44, 0.01), (0.54, -0.08),
                             (0.4, -0.095), (0.22, -0.115), (0.05, -0.12), (-0.03, -0.12)])
    cara = cross(cuerda, eje)
    cara = cara if cara[1] > 0 else mul(cara, -1.0)        # normal de la cara de arriba
    ojo = (1.17, -0.012, 0.172)
    return dict(
        torso=[Elip((0.2, 0.0, 0), (0.65, 0.31, 0.28), gris, suave=0),
               Elip((0.6, -0.01, 0), (0.5, 0.28, 0.275), gris, suave=0.2),
               Elip((-0.3, 0.05, 0), (0.62, 0.22, 0.18), gris, suave=0.25),
               Elip((0.2, -0.07, 0), (0.5, 0.25, 0.24), gris, suave=0.15),
               Elip((-0.76, 0.06, 0), (0.42, 0.15, 0.09), gris, suave=0.15),
               # dorsal falciforme
               Lamina([(0.36, 0.22, 0), (0.22, 0.37, 0), (0.06, 0.51, 0), (-0.1, 0.62, 0),
                       (-0.3, 0.68, 0), (-0.22, 0.54, 0), (-0.16, 0.4, 0), (-0.18, 0.22, 0)],
                      0.06, aleta, agudos=(4,), suave=0.04)],
        cabeza=[Cono((0.74, -0.01, 0), (1.16, 0.005, 0), 0.28, 0.185, gris, suave=0),
                Elip((1.22, 0.05, 0), (0.185, 0.15, 0.158), gris, suave=0.05),            # melón
                Elip((1.14, -0.085, 0), (0.25, 0.115, 0.155), gris, suave=0.07),          # garganta
                elip_entre((1.24, -0.03, 0), (1.76, -0.035, 0), 0.09, 0.056, gris, suave=0.025),    # pico superior
                # mandíbula y lengua explícitas: con carta de textura propia, o la
                # cara de arriba se pintaría encima de la del pico superior
                tubo([(1.16, -0.115, 0), (1.36, -0.142, 0), (1.54, -0.172, 0), (1.66, -0.192, 0), (1.7, -0.197, 0)],
                     [0.085, 0.072, 0.06, 0.044, 0.016], claro, lados=8, aplanar=0.6),
                tubo([(1.28, -0.088, 0), (1.45, -0.112, 0), (1.58, -0.14, 0)], [0.042, 0.04, 0.016], lengua, lados=6, aplanar=0.6),
                *ojos(ojo, 0.034, iris="3a2a22", dir=(0.35, 0.05, 1))],
        pata=[Lamina(pectoral, 0.05, aleta, agudos=(4,), curva=0.01)],
        cola=[elip_entre((-0.55, 0.06, 0), (-1.25, 0.065, 0), 0.105, 0.165, gris, suave=0),
              elip_entre((-1.0, 0.065, 0), (-1.42, 0.065, 0), 0.055, 0.085, gris, suave=0.08),
              Lamina([(-1.24, 0.065, 0), (-1.38, 0.065, 0.19), (-1.53, 0.065, 0.37), (-1.73, 0.065, 0.5),
                      (-1.7, 0.065, 0.33), (-1.65, 0.065, 0.14), (-1.68, 0.065, 0),
                      (-1.65, 0.065, -0.14), (-1.7, 0.065, -0.33), (-1.73, 0.065, -0.5),
                      (-1.53, 0.065, -0.37), (-1.38, 0.065, -0.19)],
                     0.05, aleta, agudos=(3, 6, 9), curva=0.01, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=[*contrasombra(),
                   Capa(Plano((0, 0.34, 0), (0, -1, 0)), aleta, 0.08, 0.9),
                   Moteado(escala=0.12, fuerza=0.06)],
            cabeza=[*contrasombra(),
                    Capa(Elip((1.3, 0.1, 0), (0.12, 0.07, 0.07)), brillo, 0.08, 0.6),                 # brillo del melón
                    Capa(Elip((1.55, 0.02, 0), (0.22, 0.035, 0.2)), oscuro, 0.03, 0.7),               # pico por arriba
                    Capa(Elip((1.36, 0.005, 0), (0.028, 0.06, 0.2), rot=(0, 0, 20)), capa, 0.03, 0.8),  # pliegue del melón
                    Capa(Elip((1.25, 0.005, 0), (0.12, 0.018, 0.8), rot=(0, 0, -4)), oscuro, 0.03, 0.6),  # franja ojo-pico
                    Capa(Elip((1.52, -0.063, 0), (0.2, 0.012, 0.2)), "f1ead8", 0.012, 0.9),              # dientes
                    Capa(Elip((1.44, -0.118, 0), (0.2, 0.022, 0.044), rot=(0, 0, -9)), boca, 0.014, 0.9),  # fondo de la boca
                    Capa(Elip((1.27, -0.075, 0), (0.055, 0.01, 0.8), rot=(0, 0, -24)), boca, 0.012, 0.9),  # comisura
                    Capa(Elip((1.45, -0.2, 0), (0.34, 0.045, 0.2), rot=(0, 0, -10)), "c3c6c8", 0.04, 0.8),
                    *borde_ojo(ojo, 0.028, "23282d", alto=0.85),
                    Capa(Elip((1.02, 0.25, 0), (0.016, 0.04, 0.035)), boca, 0.012, 0.9),                 # espiráculo
                    Moteado(escala=0.12, fuerza=0.05)],
            patas=[Capa(Plano((0, 0, 0), cara), aclarar(aleta, 0.5), 0.006),
                   Moteado(escala=0.1, fuerza=0.08)],
            cola=[*contrasombra(), Capa(Plano((-1.36, 0, 0), (1, 0, 0)), aleta, 0.14, 0.95),
                  Moteado(escala=0.12, fuerza=0.06)]),
        anclas=dict(cabeza=(0.8, 0.0, 0), cola=(-0.86, 0.06, 0), dorso=(0.08, 0.29, 0),
                    cadera2=(0.62, -0.17, 0.2), lado=(0.1, 0.05, 0.27), cadera=(0.55, -0.2, 0.18),
                    pecho=(0.62, -0.2, 0.18), cabeza_top=(1.05, 0.25, 0)),
        foco=dict(cabeza=(Elip((1.42, -0.04, 0), (0.36, 0.17, 0.17)), 5.0)),
        presupuesto=dict(cabeza=(400, 180)),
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
        extra_modo="lado+par", plumas_ala=plumas_ala, giro_extra=(30, 20),
    )


def aguila():
    # Águila calva, según fotos: cuerpo erguido y ancho de pecho, calzas grandes
    # y tarso corto amarillo con garras negras. Cabeza blanca de coronilla plana
    # y CEJA saliente que cae hacia el pico (la mirada fiera), ojo amarillo
    # pálido hundido debajo; pico enorme, alto y ganchudo, con la comisura
    # amarilla hasta debajo del ojo; el blanco acaba en plumas en punta sobre el
    # pecho. Alas anchas con cinco primarias abiertas en dedos; cola blanca.
    # De la plantilla `ave` usa los dedos y la geometría del ala.
    blanco, sombra, oscuro, borde = "f6f3ec", "c3bfb8", "38271c", "8c6a4a"
    amarillo, cera, punta, remera = "ecb41e", "f6cc48", "d9962a", "2a1e18"
    geo = {}

    def marcas(g):
        geo.update(g)
        return {}

    out = ave(oscuro, oscuro, blanco, amarillo, amarillo, oscuro, remera, garras="17171a", marcas=marcas)
    W, span = geo["W"], geo["span"]

    A = 46.0                                       # inclinación del cuerpo
    ca, sa = math.cos(math.radians(A)), math.sin(math.radians(A))

    def eje(t, n):
        """Punto a `t` a lo largo del cuerpo y `n` hacia el lomo."""
        return (t * ca - n * sa, t * sa + n * ca, 0.0)

    out["torso"] = [Elip(eje(0, 0), (0.46, 0.27, 0.26), oscuro, rot=(0, 0, A), suave=0),
                    Elip(eje(0.15, -0.07), (0.29, 0.25, 0.255), oscuro, rot=(0, 0, A + 8), suave=0.14),  # pecho
                    Elip(eje(-0.2, -0.05), (0.28, 0.21, 0.22), oscuro, rot=(0, 0, A - 6), suave=0.12),   # vientre
                    Elip(eje(0.1, 0.1), (0.32, 0.14, 0.285), oscuro, rot=(0, 0, A - 6), suave=0.12),     # hombros
                    Cono(eje(-0.3, 0.03), eje(-0.5, 0.05), 0.17, 0.09, oscuro, suave=0.1)]               # rabadilla

    ojo = (0.568, 0.556, 0.1)
    culmen = [(0.6, 0.566, 0), (0.695, 0.574, 0), (0.78, 0.548, 0), (0.825, 0.49, 0), (0.828, 0.43, 0)]
    out["cabeza"] = [
        Cono((0.2, 0.24, 0), (0.4, 0.49, 0), 0.205, 0.16, blanco, suave=0),                  # cuello
        Elip((0.455, 0.56, 0), (0.165, 0.112, 0.13), blanco, rot=(0, 0, -6), suave=0.07),    # coronilla plana
        Elip((0.5, 0.49, 0), (0.125, 0.1, 0.122), blanco, suave=0.06),                       # mejillas
        # ceja: cresta que baja hacia el pico y tapa el ojo por arriba
        *[elip_entre((0.46, 0.612, 0.1 * s), (0.64, 0.578, 0.062 * s), 0.024, 0.03, blanco, suave=0.02) for s in (1, -1)],
        *[Cono(culmen[i], culmen[i + 1], r0, r1, amarillo, suave=0.02 if i == 0 else 0.015)  # maxila
          for i, (r0, r1) in enumerate(((0.06, 0.061), (0.061, 0.047), (0.047, 0.029), (0.029, 0.013)))],
        elip_entre((0.57, 0.482, 0), (0.765, 0.488, 0), 0.034, 0.042, amarillo, suave=0.012),  # mandíbula
        # gola: plumas blancas en punta que caen sobre el pecho
        *[Cono((0.33 + 0.1 * math.cos(a), 0.36, 0.13 * math.sin(a)),
               (0.31 + 0.17 * math.cos(a), 0.2 + 0.03 * (1 - math.cos(a)), 0.215 * math.sin(a)), 0.1, 0.03, blanco, suave=0.05)
          for a in (math.radians(d) for d in (0, 36, -36, 74, -74, 112, -112))],
        *ojos(ojo, 0.031, iris="f2dd78", dir=(0.75, -0.05, 1))]

    garras = garras_rapaz()
    # calza amplia hasta casi el pie, y tarso grueso y corto
    out["pata"] = [Elip((0.0, -0.08, 0), (0.135, 0.19, 0.11), oscuro, rot=(0, 0, -8), suave=0),
                   Cono((0.02, -0.16, 0), (0.035, -0.3, 0), 0.1, 0.068, oscuro, suave=0.05),
                   Cono((0.035, -0.28, 0), (0.04, -0.395, 0), 0.046, 0.04, amarillo, suave=0.015),
                   *out["pata"][2:],
                   # garras gruesas: las de la plantilla se pierden en la rejilla
                   *[Cono(p, q, 0.026, 0.01, "17171a", suave=0.008) for p, q in garras]]

    # cola ancha y redondeada
    ang = math.radians(180 + 36)
    u = (math.cos(ang), math.sin(ang), 0.0)
    R, lc = eje(-0.42, 0.04), 0.6

    def C2(l, z):
        return add(R, (u[0] * l, u[1] * l, z))

    perfil = [(0.0, 0.08), (0.35 * lc, 0.14), (0.75 * lc, 0.2), (0.93 * lc, 0.17), (lc, 0.0)]
    perfil += [(l, -z) for l, z in reversed(perfil[:-1])]
    out["cola"] = [Elip(C2(0.08, 0), (0.16, 0.08, 0.11), blanco, rot=(0, 0, 36), suave=0),
                   Lamina([C2(l, z) for l, z in perfil], 0.045, blanco, curva=-0.012, suave=0.06)]

    # ala: brazo ancho y mano con cinco primarias en dedos
    contorno = [(0.1, 0.0), (0.16, 0.22), (0.16, 0.45), (0.15, 0.68), (0.13, 0.98), (0.07, 1.04), (0.035, 0.74),
                (0.02, 1.1), (-0.055, 1.16), (-0.085, 0.76), (-0.115, 1.11), (-0.2, 1.15), (-0.205, 0.75),
                (-0.26, 1.03), (-0.345, 1.05), (-0.32, 0.71), (-0.4, 0.88), (-0.49, 0.86),
                (-0.47, 0.58), (-0.52, 0.46), (-0.51, 0.26), (-0.43, 0.06), (-0.34, 0.0)]
    out["extra"] = [Lamina([W(a, b) for a, b in contorno], 0.05, oscuro, agudos=tuple(range(4, 18)), suave=0),
                    *[Cono(W(*p), W(*q), r0, r1, oscuro, suave=0.04)                         # borde de ataque
                      for p, q, r0, r1 in (((0.04, 0.02), (0.1, 0.3), 0.05, 0.04), ((0.1, 0.3), (0.07, 0.66), 0.04, 0.026))]]

    pin = out["pintura"]
    pin["torso"] = [Moteado(escala=0.16, fuerza=0.5, col="5a3f2c"),
                    Plumas(dir=(-ca, -sa, 0), tam=(0.11, 0.085), fuerza=0.75, borde=borde)]
    pin["cabeza"] = [Capa(Elip((0.4, 0.5, 0), (1, 1, 1)), blanco, 0.01),
                     Moteado(escala=0.12, fuerza=0.3, col=sombra, region=Plano((0, 0.55, 0), (0, 1, 0))),
                     Pelaje(dir=(-0.75, -1, 0), largo=0.14, ancho=0.036, fuerza=0.3, region=Plano((0.57, 0, 0), (1, 0, 0))),
                     # sombra entre el ojo y el pico, y bajo la ceja
                     *[Capa(Elip((0.59, 0.55, 0.09 * s), (0.055, 0.032, 0.05), rot=(0, 0, -12)), "8d8578", 0.025, 0.8)
                       for s in (1, -1)],
                     *[Capa(Elip((0.555, 0.588, 0.1 * s), (0.07, 0.009, 0.06), rot=(0, 0, -13)), "4a4038", 0.012, 0.8)
                       for s in (1, -1)],
                     *borde_ojo(ojo, 0.021, "2a2018", alto=0.9, fuerza=0.85),
                     # pico, cera más clara, narina y boca
                     Capa(Elip((0.755, 0.5, 0), (0.14, 0.16, 0.1)), amarillo, 0.012),
                     Capa(Elip((0.635, 0.57, 0), (0.035, 0.06, 0.09)), cera, 0.02, 0.9),
                     Capa(Elip((0.84, 0.43, 0), (0.06, 0.06, 0.1)), punta, 0.05, 0.8),
                     Capa(Elip((0.6, 0.502, 0), (0.07, 0.019, 0.3), rot=(0, 0, 6)), cera, 0.009),     # comisura
                     Capa(Elip((0.67, 0.506, 0), (0.11, 0.006, 0.3), rot=(0, 0, 2)), "5a3210", 0.009, 0.9),
                     Capa(Elip((0.655, 0.578, 0), (0.014, 0.009, 0.3), rot=(0, 0, 30)), "4a2c10", 0.007, 0.9)]
    pin["patas"] = [Plumas(dir=(0, -1, 0), tam=(0.09, 0.07), fuerza=0.6, borde=borde, region=Plano((0, -0.29, 0), (0, -1, 0))),
                    Capa(Elip((0.04, -0.43, 0), (0.12, 0.125, 0.15)), amarillo, 0.015),
                    Escamas(tam=0.045, fuerza=0.35, region=Elip((0.04, -0.41, 0), (0.1, 0.1, 0.12))),
                    *[Capa(elip_entre(p, q, 0.034, 0.034, "17171a"), "17171a", 0.008) for p, q in garras]]
    pin["cola"] = [Capa(Elip(R, (2, 2, 2)), blanco, 0.01),
                   Plumas(dir=u, tam=(0.5, 0.08), fuerza=0.4, borde=sombra, centro=R, lat=(0, 0, 1)),
                   Moteado(escala=0.1, fuerza=0.3, col=sombra)]
    pin["extra"] = [Capa(Plano(W(-0.14, 0.5), (1, 0, 0)), "4d3a2d", 0.08, 0.85),              # remeras
                    Capa(Plano(W(0, 0.6), mul(span, -1)), "5e4a3c", 0.1, 0.8),                # base clara de las primarias
                    Capa(Plano(W(0, 0.84), mul(span, -1)), remera, 0.12),                     # puntas oscuras
                    *out.pop("plumas_ala")(borde, 0.75)]
    out["anclas"].update(cabeza=(0.27, 0.32, 0), cola=R, cadera2=(0.02, -0.24, 0.14), cabeza_top=(0.46, 0.67, 0))
    out["foco"] = dict(cabeza=(Elip((0.66, 0.53, 0), (0.22, 0.14, 0.16)), 6.0))
    out["presupuesto"] = dict(cabeza=(400, 180), extra=(150, 70))
    return out


class Barras:
    """Barrado de rapaz: franjas irregulares cada `paso` perpendiculares a `dir`
    (medidas desde `o`). A partir de la distancia `motas` se rompen en motas, y
    se apagan hacia `fin`."""
    def __init__(self, o, dir, paso, col, fuerza=0.8, region=None, motas=None, fin=None):
        self.o, self.dir, self.paso, self.col = o, norm(dir), paso, M.color(col)
        self.fuerza, self.region, self.motas, self.fin = fuerza, region, motas, fin

    def aplicar(self, p, rgb):
        if self.region is not None and self.region.d(p) > 0:
            return rgb
        q = (p[0], p[1], abs(p[2]))
        t = dot(sub(p, self.o), self.dir)
        fase = (t + 0.035 * (M.ruido(q, 0.1) - 0.5)) / self.paso
        k = max(0.0, 1.0 - abs(fase - math.floor(fase) - 0.5) / 0.3) * self.fuerza
        if self.motas is not None and t > self.motas:
            k *= max(0.0, min(1.0, 5.0 * M.ruido(q, 0.045) - 2.6))
            k *= max(0.0, 1.0 - (t - self.motas) / (self.fin - self.motas))
        return mezclar(rgb, self.col, min(1.0, 1.5 * k))


def garras_rapaz():
    """Ejes (base, punta) de las cuatro garras de una pata de `ave`, que salen
    demasiado finas para la rejilla: se refuerzan con conos."""
    return [((0.22, -0.445, 0.03), (0.295, -0.475, 0.04)), ((0.15, -0.445, 0.14), (0.19, -0.475, 0.205)),
            ((0.15, -0.445, -0.11), (0.19, -0.475, -0.17)), ((-0.11, -0.445, -0.01), (-0.18, -0.475, -0.015))]


def halcon():
    # Halcón peregrino, según fotos: erguido, ancho de hombros y más menudo que
    # el águila. Cabeza redonda con capucha casi negra y BIGOTERA ancha que baja
    # del ojo, mejilla blanca detrás; ojo enorme y negro con anillo amarillo;
    # pico corto, azulado, de cera amarilla. Garganta y pecho melocotón con
    # motas que se vuelven barras en vientre y calzas; dorso pizarra; alas en
    # punta y cola barradas. De la plantilla `ave` usa alas y dedos.
    pizarra, filo, capucha, barra = "454e5e", "7f8b9f", "24252c", "33313a"
    pecho, blanco, amarillo = "ecd3b8", "f5eee2", "f2c62c"
    pico_c, pico_b = "566579", "a5b4bf"

    geo = {}

    def marcas(g):
        geo.update(g)
        return {}

    out = ave(pizarra, pizarra, capucha, pico_c, "efc22e", "3a414e", "23252c", garras="17171a", ala="aguda",
              marcas=marcas)
    W, span = geo["W"], geo["span"]

    A = 48.0                                       # inclinación del cuerpo
    ca, sa = math.cos(math.radians(A)), math.sin(math.radians(A))
    largo, dorsal = (ca, sa, 0.0), (-sa, ca, 0.0)

    def eje(t, n):
        """Punto a `t` a lo largo del cuerpo y `n` hacia el lomo."""
        return (t * ca - n * sa, t * sa + n * ca, 0.0)

    out["torso"] = [Elip(eje(0, 0), (0.45, 0.25, 0.245), pizarra, rot=(0, 0, A), suave=0),
                    Elip(eje(0.15, -0.07), (0.28, 0.235, 0.245), pizarra, rot=(0, 0, A + 8), suave=0.14),  # pecho
                    Elip(eje(-0.2, -0.05), (0.27, 0.19, 0.2), pizarra, rot=(0, 0, A - 6), suave=0.12),     # vientre
                    Elip(eje(0.1, 0.1), (0.31, 0.13, 0.275), pizarra, rot=(0, 0, A - 6), suave=0.12),      # hombros
                    Cono(eje(-0.3, 0.03), eje(-0.5, 0.05), 0.15, 0.08, pizarra, suave=0.1)]                # rabadilla

    ojo = (0.54, 0.563, 0.112)
    culmen = [(0.595, 0.565, 0), (0.66, 0.566, 0), (0.703, 0.536, 0), (0.722, 0.488, 0), (0.716, 0.45, 0)]
    out["cabeza"] = [
        Cono((0.2, 0.24, 0), (0.4, 0.49, 0), 0.2, 0.16, capucha, suave=0),                   # cuello
        Elip((0.46, 0.565, 0), (0.15, 0.13, 0.137), capucha, suave=0.07),                    # cráneo redondo
        Elip((0.5, 0.495, 0), (0.115, 0.1, 0.125), capucha, suave=0.06),                     # mejillas
        *[elip_entre((0.49, 0.622, 0.092 * s), (0.62, 0.592, 0.06 * s), 0.018, 0.024, capucha, suave=0.02) for s in (1, -1)],
        *[Cono(culmen[i], culmen[i + 1], r0, r1, pico_c, suave=0.025 if i == 0 else 0.012)   # maxila
          for i, (r0, r1) in enumerate(((0.054, 0.05), (0.05, 0.038), (0.038, 0.023), (0.023, 0.012)))],
        elip_entre((0.565, 0.493, 0), (0.685, 0.492, 0), 0.03, 0.037, pico_c, suave=0.012),  # mandíbula
        *ojos(ojo, 0.034, iris="1c110c", dir=(0.75, 0.05, 1))]

    garras = garras_rapaz()
    out["pata"] = [Elip((0.0, -0.08, 0), (0.12, 0.18, 0.1), pecho, rot=(0, 0, -8), suave=0),
                   Cono((0.02, -0.15, 0), (0.035, -0.27, 0), 0.088, 0.056, pecho, suave=0.05),
                   Cono((0.035, -0.26, 0), (0.04, -0.395, 0), 0.04, 0.035, amarillo, suave=0.015),
                   *out["pata"][2:],
                   *[Cono(p, q, 0.026, 0.01, "17171a", suave=0.008) for p, q in garras]]

    ang = math.radians(180 + 38)
    u = (math.cos(ang), math.sin(ang), 0.0)
    R, lc = eje(-0.41, 0.04), 0.62

    def C2(l, z):
        return add(R, (u[0] * l, u[1] * l, z))

    perfil = [(0.0, 0.07), (0.4 * lc, 0.11), (0.85 * lc, 0.135), (0.97 * lc, 0.1), (lc, 0.0)]
    perfil += [(l, -z) for l, z in reversed(perfil[:-1])]
    out["cola"] = [Elip(C2(0.08, 0), (0.15, 0.07, 0.095), pizarra, rot=(0, 0, 38), suave=0),
                   Lamina([C2(l, z) for l, z in perfil], 0.045, pizarra, curva=-0.012, suave=0.06)]

    ventral = Plano(eje(0, 0.0), dorsal)
    lomo_r = Plano(eje(0, 0.0), mul(dorsal, -1))
    pin = out["pintura"]
    pin["torso"] = [Plumas(dir=mul(largo, -1), tam=(0.1, 0.08), fuerza=0.65, borde=filo, region=lomo_r),
                    Capa(ventral, pecho, 0.035),
                    Capa(Elip(eje(-0.3, -0.15), (0.3, 0.2, 0.6), rot=(0, 0, A)), blanco, 0.12, 0.7),
                    Barras(eje(0, 0), largo, 0.066, barra, 0.75, region=ventral, motas=0.06, fin=0.42)]
    pin["cabeza"] = [
        Moteado(escala=0.08, fuerza=0.35, col="4a4c58"),
        Capa(Elip((0.44, 0.31, 0), (0.24, 0.17, 0.6), rot=(0, 0, 8)), pecho, 0.03),          # garganta y pecho alto
        Capa(Elip((0.43, 0.455, 0), (0.062, 0.1, 0.6), rot=(0, 0, 12)), blanco, 0.016),   # mejilla
        Capa(Elip((0.64, 0.43, 0), (0.1, 0.075, 0.075)), blanco, 0.02),                      # barbilla
        *[Capa(Elip((0.54, 0.46, 0.12 * s), (0.042, 0.125, 0.07), rot=(0, 0, -6)), capucha, 0.014) for s in (1, -1)],
        # anillo ocular
        *[Capa(Elip((ojo[0], ojo[1], ojo[2] * s), (0.046, 0.045, 0.055)), amarillo, 0.007) for s in (1, -1)],
        # pico: base clara, punta oscura, cera amarilla con narina y comisura
        Capa(Elip((0.7, 0.5, 0), (0.085, 0.11, 0.08)), pico_c, 0.01),
        Capa(Elip((0.665, 0.52, 0), (0.035, 0.05, 0.08)), pico_b, 0.025, 0.8),
        Capa(Elip((0.722, 0.455, 0), (0.04, 0.045, 0.08)), "1d2028", 0.03),
        Capa(Elip((0.636, 0.565, 0), (0.024, 0.055, 0.062)), amarillo, 0.01),
        Capa(Elip((0.625, 0.506, 0), (0.03, 0.01, 0.3), rot=(0, 0, 8)), amarillo, 0.007),
        Capa(Elip((0.635, 0.572, 0), (0.011, 0.01, 0.3)), "4a3410", 0.006)]
    pin["patas"] = [Barras((0, 0, 0), (0, -1, 0), 0.06, barra, 0.7, region=Plano((0, -0.27, 0), (0, -1, 0))),
                    Capa(Elip((0.04, -0.41, 0), (0.12, 0.135, 0.15)), amarillo, 0.012),
                    Escamas(tam=0.045, fuerza=0.3, region=Elip((0.04, -0.4, 0), (0.1, 0.1, 0.12))),
                    *[Capa(elip_entre(p, q, 0.034, 0.034, "17171a"), "17171a", 0.008) for p, q in garras]]
    pin["cola"] = [Barras(R, u, 0.095, "23242b", 0.75), Capa(Plano(C2(0.93 * lc, 0), mul(u, -1)), "d8ccb8", 0.02, 0.9)]
    pin["extra"] = [Capa(Plano(W(0, 0.78), mul(span, -1)), "23252c", 0.14, 0.9),             # punta oscura
                    *out.pop("plumas_ala")(filo, 0.6),
                    Barras(W(0, 0), span, 0.085, "b3a68e", 0.42, region=Plano(W(-0.06, 0), (1, 0, 0)))]
    out["anclas"].update(cabeza=(0.27, 0.32, 0), cola=R, cadera2=(0.02, -0.24, 0.13), cabeza_top=(0.46, 0.69, 0))
    out["foco"] = dict(cabeza=(Elip((0.63, 0.53, 0), (0.17, 0.14, 0.16)), 6.0))
    out["presupuesto"] = dict(cabeza=(400, 170))
    return out


def topo():
    # Topo europeo: cuerpo corto, macizo y bajo, sin cuello marcado; hombros muy
    # anchos (músculos de cavar) y ancas redondas. Cabeza en cuña de mejillas
    # llenas y hocico largo, móvil y rosado, algo respingón. Manos-pala enormes,
    # apoyadas en el suelo, con cinco GARRAS largas y claras; cola corta en
    # maza. Pelaje de terciopelo gris pizarra con brillo frío, vientre pardo;
    # ojos diminutos casi tapados por el pelo.
    piel, lomo_c, panza, brillo = "3b3a41", "27262c", "5f5550", "666573"
    rosa, rosa_osc, una = "e09a92", "a8625f", "f0e6cf"

    # Mano-pala, en local de la pata: plana sobre el suelo, con las garras hacia
    # delante y fuera. La pata se replica: las traseras también.
    n_palma = norm((0.1, 1.0, 0.04))
    u = norm((0.88, 0.0, 0.48))                       # dirección de las garras
    u = norm(sub(u, mul(n_palma, dot(u, n_palma))))
    v = cross(n_palma, u)                              # transversal de la palma
    cm = (0.12, -0.155, 0.18)                           # centro de la mano

    def pm(a, b, c=0.0):
        return add(cm, add(add(mul(u, a), mul(v, b)), mul(n_palma, c)))

    palma = [pm(-0.1, -0.06), pm(-0.02, -0.125), pm(0.09, -0.135), pm(0.13, -0.06), pm(0.14, 0.0),
             pm(0.13, 0.06), pm(0.09, 0.135), pm(-0.02, 0.125), pm(-0.1, 0.06)]
    # garras en abanico, la central más larga
    garras = [Cono(pm(0.1 - abs(b) * 0.25, b), pm(0.1 - abs(b) * 0.25 + l, b * 1.45), 0.032, 0.013, una, suave=0.012)
              for b, l in ((-0.11, 0.1), (-0.055, 0.14), (0.0, 0.155), (0.055, 0.14), (0.11, 0.1))]
    ojo = (0.835, 0.03, 0.088)
    return dict(
        torso=[Elip((-0.1, 0.04, 0), (0.54, 0.29, 0.31), piel, suave=0),
               Elip((-0.38, 0.03, 0), (0.28, 0.27, 0.29), piel, suave=0.14),     # ancas redondas
               Elip((0.24, -0.01, 0), (0.32, 0.28, 0.34), piel, suave=0.14),     # hombros anchos
               Cono((0.34, -0.02, 0), (0.6, -0.03, 0), 0.26, 0.17, piel, suave=0.12),
               Elip((-0.04, -0.13, 0), (0.46, 0.15, 0.26), piel, suave=0.1)],    # vientre plano
        cabeza=[Cono((0.48, -0.025, 0), (0.72, -0.03, 0), 0.23, 0.15, piel, suave=0),
                Elip((0.74, -0.015, 0), (0.15, 0.115, 0.125), piel, suave=0.08),      # cráneo
                *[Elip((0.79, -0.075, 0.06 * s), (0.1, 0.066, 0.066), piel, suave=0.05) for s in (1, -1)],  # mejillas
                Cono((0.86, -0.05, 0), (1.02, -0.035, 0), 0.07, 0.044, rosa, suave=0.05),   # hocico
                Elip((1.055, -0.025, 0), (0.034, 0.038, 0.048), rosa, suave=0.02),    # disco de la nariz
                Elip((0.89, -0.118, 0), (0.085, 0.028, 0.045), piel, suave=0.025),    # mandíbula
                *ojos(ojo, 0.015, iris="17171b", dir=(0.45, 0.25, 1))],
        pata=[*cadena([(0.0, 0.07, 0.0), (0.0, -0.04, 0.11), pm(-0.06, 0.0, 0.02)], [0.12, 0.095, 0.07], piel),
              Lamina(palma, 0.045 if M.CASCO else 0.085, rosa, suave=0.04),
              *([] if M.CASCO else garras)],        # casco fino y sin garras: asomaría entre ellas
        # cola corta en maza, algo levantada
        cola=[*cadena([(-0.58, 0.07, 0), (-0.7, 0.12, 0), (-0.82, 0.2, 0)], [0.036, 0.052, 0.034], piel,
                      suave=0.05)],
        extra=[],
        pintura=dict(
            torso=[vientre(-0.14, panza, 0.12), lomo(0.2, lomo_c, 0.14, 0.7),
                   # brillo de terciopelo: franja fría en el flanco alto
                   Capa(Elip((-0.05, 0.16, 0), (0.6, 0.07, 0.6), rot=(0, 0, -4)), brillo, 0.1, 0.55),
                   Moteado(escala=0.15, fuerza=0.35, col=brillo),
                   Pelaje(dir=(-1, -0.55, 0), largo=0.13, ancho=0.036, fuerza=0.34)],
            cabeza=[vientre(-0.1, panza, 0.08), lomo(0.09, lomo_c, 0.08, 0.6),
                    Moteado(escala=0.1, fuerza=0.35, col=brillo),
                    Pelaje(dir=(-1, -0.4, 0), largo=0.12, ancho=0.035, fuerza=0.3, region=Plano((0.9, 0, 0), (1, 0, 0))),
                    # el hocico pasa del pelo a la piel rosada
                    Capa(Plano((0.93, 0, 0), (-1, 0, 0)), rosa, 0.05),
                    Moteado(escala=0.04, fuerza=0.3, col=rosa_osc, region=Plano((0.95, 0, 0), (-1, 0, 0))),
                    *[Capa(Elip((1.085, -0.028, 0.02 * s), (0.03, 0.014, 0.01)), "6e3a3a", 0.006) for s in (1, -1)],  # narinas
                    Capa(Elip((0.9, -0.098, 0), (0.09, 0.006, 0.6), rot=(0, 0, 8)), "1c181c", 0.009, 0.8),   # boca
                    # claro de pelo en torno al ojo
                    *[Capa(Elip((ojo[0], ojo[1], ojo[2] * s), (0.034, 0.028, 0.05)), brillo, 0.014, 0.8) for s in (1, -1)]],
            patas=[Capa(Plano(pm(-0.05, 0.0), u), piel, 0.04),                         # pelo de la muñeca
                   Moteado(escala=0.05, fuerza=0.3, col=rosa_osc),
                   Capa(Plano(pm(0.125, 0.0), mul(u, -1)), una, 0.02)],                # garras
            cola=[Capa(Elip((-0.84, 0.21, 0), (0.06, 0.06, 0.06)), brillo, 0.04, 0.6),
                  Pelaje(dir=(-1, -0.25, 0), largo=0.1, ancho=0.035, fuerza=0.35)]),
        anclas=dict(cabeza=(0.56, -0.03, 0), cola=(-0.6, 0.07, 0), dorso=(-0.1, 0.32, 0),
                    pecho=(0.42, -0.14, 0.24), cadera=(0.38, -0.17, 0.22), cadera2=(-0.1, -0.17, 0.22),
                    lado=(-0.05, 0.04, 0.32), cabeza_top=(0.74, 0.11, 0)),
        foco=dict(cabeza=(Elip((0.93, -0.04, 0), (0.2, 0.13, 0.14)), 5.0)),
        presupuesto=dict(cabeza=(340, 130)),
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
    # Pingüino emperador, según foto: erguido y esbelto, con los hombros más
    # estrechos que el vientre y el cuello fundido con el cuerpo; cabeza pequeña,
    # pico largo, fino y curvado; aletas largas, hasta la cadera, algo separadas;
    # muslos claros sobre pies negros con garras y cola corta que toca el suelo.
    # Color: cabeza negra, nuca y lomo azul plateado con ribete negro hacia el
    # frente blanco, mancha auricular naranja que se une al dorado del pecho y
    # franja naranja en la mandíbula.
    negro, lomo_c, plata, blanco = "17181d", "4d5a6e", "8f9aa9", "f5f4ef"
    oreja, dorado, placa, pie = "f2a024", "f6c445", "e8893c", "2a292c"

    def z_aleta(y):
        return 0.245 + (0.4 - y) * 0.27

    ojo = (0.15, 0.915, 0.103)
    return dict(
        torso=[Elip((0, -0.1, 0), (0.64, 0.32, 0.3), lomo_c, rot=(0, 0, 90), suave=0),
               Elip((0.05, -0.34, 0), (0.38, 0.32, 0.31), lomo_c, rot=(0, 0, 90), suave=0.14),   # vientre
               Elip((0.04, 0.22, 0), (0.34, 0.26, 0.25), lomo_c, rot=(0, 0, 90), suave=0.14),    # pecho
               Cono((0.02, 0.38, 0), (0.03, 0.55, 0), 0.19, 0.12, lomo_c, suave=0.12),            # base del cuello
               *[Elip((0.06, -0.68, 0.13 * s), (0.13, 0.13, 0.11), blanco, suave=0.06) for s in (1, -1)]],  # muslos
        cabeza=[Cono((0.02, 0.5, 0), (0.05, 0.8, 0), 0.178, 0.128, negro, suave=0),
                Elip((0.07, 0.885, 0), (0.142, 0.118, 0.116), negro, suave=0.08),
                Elip((0.16, 0.885, 0), (0.085, 0.062, 0.068), negro, suave=0.05),                # cara
                Cono((0.22, 0.886, 0), (0.37, 0.876, 0), 0.04, 0.028, negro, suave=0.03),       # pico
                Cono((0.37, 0.876, 0), (0.49, 0.838, 0), 0.028, 0.016, negro, suave=0.015),
                *ojos(ojo, 0.02, iris="7a5230", dir=(0.4, 0.1, 1))],
        # UN pie en local: muslo claro, tarso, planta y tres dedos con garra
        pata=[*cadena([(0, 0.05, 0), (0.02, -0.07, 0)], [0.1, 0.062], pie),
              Elip((0.07, -0.115, 0), (0.1, 0.034, 0.07), pie, suave=0.04),
              *[Cono((0.1, -0.12, dz), (0.235, -0.13, dz * 1.7), 0.03, 0.017, pie, suave=0.02)
                for dz in (-0.05, 0.0, 0.05)]],
        # cola rígida en cuña que toca el suelo
        cola=[Elip((-0.2, -0.62, 0), (0.08, 0.06, 0.08), lomo_c, suave=0),
              Lamina([(-0.16, -0.6, 0.08), (-0.32, -0.79, 0.07), (-0.38, -0.86, 0.0),
                      (-0.32, -0.79, -0.07), (-0.16, -0.6, -0.08)], 0.05, negro, agudos=(2,), suave=0.05)],
        # aleta (+Z; se refleja): borde de ataque convexo y punta redondeada
        extra=[Lamina([(x, y, z_aleta(y)) for x, y in (
                   (0.06, 0.4), (0.125, 0.2), (0.12, -0.06), (0.06, -0.31), (-0.01, -0.43),
                   (-0.065, -0.36), (-0.09, -0.1), (-0.1, 0.14), (-0.07, 0.37))],
                      0.05, lomo_c, curva=0.012)],
        pintura=dict(
            # de delante a atrás: frente blanco, dorado, ribete negro y lomo
            torso=[Capa(Plano((-1, 0, 0), (-1, 0, 0)), blanco, 0.01),
                   Capa(Elip((0.22, 0.62, 0), (0.4, 0.4, 0.6)), "f8e6ac", 0.24, 0.9),
                   Capa(Elip((0.2, 0.66, 0), (0.3, 0.27, 0.6)), dorado, 0.2),
                   Pelaje(dir=(0, -1, 0), largo=0.09, ancho=0.035, fuerza=0.07),
                   Capa(Plano((0.07, 0, 0), (1, -0.1, 0)), negro, 0.025),
                   Capa(Plano((0.02, 0, 0), (1, -0.1, 0)), lomo_c, 0.03),
                   Capa(Elip((-0.22, 0.52, 0), (0.22, 0.26, 0.6)), plata, 0.14, 0.9),              # nuca plateada
                   Plumas(dir=(0, -1, 0), tam=(0.07, 0.06), fuerza=0.3, radio=0.3, region=Plano((0.0, 0, 0), (1, 0, 0)))],
            cabeza=[Capa(Elip((-0.16, 0.56, 0), (0.2, 0.24, 0.6)), "a3aebc", 0.06),              # nuca
                    Capa(Elip((0.2, 0.6, 0), (0.14, 0.15, 0.6)), "ffd256", 0.035),                   # garganta
                    # mancha auricular en coma, unida al dorado
                    Capa(Elip((-0.005, 0.835, 0), (0.05, 0.07, 0.6), rot=(0, 0, 8)), oreja, 0.016),
                    Capa(Elip((0.015, 0.74, 0), (0.042, 0.09, 0.6), rot=(0, 0, 18)), oreja, 0.016),
                    Capa(Elip((0.07, 0.655, 0), (0.05, 0.07, 0.6), rot=(0, 0, 42)), oreja, 0.025),
                    Moteado(escala=0.05, fuerza=0.12),
                    # cerco algo más claro: el ojo se pierde sobre el negro
                    *[Capa(Elip((ojo[0], ojo[1], ojo[2] * s), (0.034, 0.03, 0.05)), "4a4a50", 0.014, 0.8) for s in (1, -1)],
                    Capa(Elip((0.35, 0.858, 0), (0.12, 0.014, 0.6), rot=(0, 0, -11)), placa, 0.008)],  # mandíbula
            cola=[Moteado(escala=0.06, fuerza=0.08)],
            patas=[Capa(Plano((0, -0.035, 0), (0, -1, 0)), blanco, 0.03, 0.95),                    # muslo
                   Escamas(tam=0.045, fuerza=0.4, region=Plano((0, -0.06, 0), (0, 1, 0))),
                   Capa(Elip((0.25, -0.13, 0), (0.028, 0.04, 0.2)), "0c0c0e", 0.01)],              # garras
            # las dos caras comparten la carta ±Z: el envés no se puede pintar aparte
            extra=[Plumas(dir=(0, -1, 0), tam=(0.06, 0.05), fuerza=0.3, lat=(1, 0, 0)),
                   Capa(Elip((0.0, -0.45, 0.47), (0.12, 0.12, 0.12)), negro, 0.08, 0.7),           # punta
                   Capa(elip_entre((0.14, 0.2, z_aleta(0.2)), (0.1, -0.25, z_aleta(-0.25)), 0.02, 0.06, negro), negro, 0.02, 0.6)]),
        anclas=dict(cabeza=(0.03, 0.58, 0), cola=(-0.18, -0.62, 0), dorso=(-0.3, 0.1, 0),
                    lado=(0.0, 0.36, 0.25), cadera2=(0.06, -0.74, 0.14), cadera=(0.15, -0.6, 0.14),
                    pecho=(0.27, 0.1, 0.14), cabeza_top=(0.07, 1.0, 0)),
        extra_modo="lado+par",
        foco=dict(cabeza=(Elip((0.3, 0.87, 0), (0.26, 0.12, 0.15)), 7.0)),
        presupuesto=dict(cabeza=(360, 150)),
    )


def fenec():
    # Fénec, según foto: zorro diminuto de cuerpo compacto y patas finas, con
    # una cabeza grande para su cuerpo, ancha por el pelo blanco de las mejillas
    # y de hocico muy corto; ojos grandes casi negros y orejas ENORMES, anchas,
    # de punta redonda y muy abiertas; cola tupida y baja. Color: naranja arena
    # con el lomo pardo, vientre, pecho, cara y patas blancos, cejas claras bajo
    # una frente naranja con vetas oscuras, lagrimal naranja, oreja tostada con
    # borde blanco y punta de la cola negra.
    arena, naranja, pardo, blanco = "deb27c", "c98645", "7c5838", "f8f1e6"
    tostado, negro, iris = "d69c62", NEGRO, "26160e"

    # Oreja: base B (lado +Z), eje A (arriba y muy afuera), normal N (abre hacia
    # delante), ancho W. La de -Z, reflejada.
    B = (0.6, 0.435, 0.105)
    A = norm((-0.1, 0.82, 0.57))
    N = norm(sub((1.0, 0.0, 0.3), mul(A, dot((1.0, 0.0, 0.3), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.095, -0.04), (-0.125, 0.08), (-0.122, 0.2), (-0.095, 0.32), (-0.055, 0.42), (0.0, 0.46),
                    (0.055, 0.42), (0.095, 0.32), (0.122, 0.2), (0.125, 0.08), (0.095, -0.04)]

    def lam_oreja(s, k=1.0, fuera=0.0, grosor=0.055):
        """Oreja; con `k` y `fuera`, la región de su cara interior."""
        pts = [add(add(B, mul(N, fuera)), add(mul(W, t * k), mul(A, 0.2 + (h - 0.2) * k))) for t, h in perfil_oreja]
        return Lamina([(x, y, z * s) for x, y, z in pts], grosor, arena, suave=0.03)

    ojo = (0.768, 0.36, 0.087)
    return dict(
        torso=[Elip((0, 0.04, 0), (0.43, 0.2, 0.19), arena, suave=0),
               Elip((0.26, 0.01, 0), (0.24, 0.24, 0.21), arena, suave=0.12),       # pecho
               Elip((0.36, -0.03, 0), (0.13, 0.18, 0.16), arena, suave=0.08),      # pechera
               Elip((-0.28, 0.05, 0), (0.24, 0.22, 0.2), arena, suave=0.12),       # ancas
               *[Elip((-0.3, -0.06, 0.1 * s), (0.15, 0.17, 0.09), arena, suave=0.08) for s in (1, -1)]],  # muslos
        cabeza=[Cono((0.34, 0.08, 0), (0.56, 0.28, 0), 0.17, 0.14, arena, suave=0),   # cuello
                Elip((0.47, 0.15, 0), (0.12, 0.17, 0.16), arena, rot=(0, 0, 30), suave=0.08),  # gorguera
                Elip((0.645, 0.365, 0), (0.145, 0.13, 0.155), arena, suave=0.07),    # cráneo ancho
                *[Elip((0.65, 0.285, 0.11 * s), (0.08, 0.095, 0.08), arena, rot=(0, 0, 15), suave=0.05)  # mejillas
                  for s in (1, -1)],
                Cono((0.75, 0.31, 0), (0.865, 0.282, 0), 0.07, 0.037, blanco, suave=0.045),  # hocico corto
                *[Elip((0.865, 0.266, 0.018 * s), (0.036, 0.028, 0.026), blanco, suave=0.02)  # belfos
                  for s in (1, -1)],
                Elip((0.8, 0.238, 0), (0.075, 0.026, 0.04), blanco, suave=0.03),     # mandíbula
                Elip((0.902, 0.292, 0), (0.02, 0.019, 0.026), negro, suave=0.012),   # trufa
                lam_oreja(1), lam_oreja(-1),
                *ojos(ojo, 0.032, iris=iris, dir=(0.85, 0.06, 1))],
        pata=[*cadena([(0, 0.04, 0), (0.0, -0.22, 0), (-0.012, -0.42, 0)], [0.085, 0.05, 0.04], arena),
              Elip((0.035, -0.445, 0), (0.065, 0.034, 0.05), blanco, suave=0.04)],
        cola=[*cadena([(-0.44, 0.09, 0), (-0.6, 0.02, 0), (-0.78, -0.1, 0), (-0.94, -0.21, 0), (-1.06, -0.28, 0)],
                      [0.055, 0.09, 0.12, 0.1, 0.045], arena, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.1, naranja, 0.16, 0.9), lomo(0.18, pardo, 0.12, 0.6),
                   Capa(Elip((-0.2, 0.06, 0), (0.07, 0.17, 0.6), rot=(0, 0, 22)), pardo, 0.09, 0.45),   # franja del flanco
                   Capa(Elip((-0.16, -0.08, 0), (0.06, 0.07, 0.6)), naranja, 0.06, 0.8),                # mancha del ijar
                   vientre(-0.1, blanco, 0.09),
                   Capa(Elip((0.48, -0.06, 0), (0.12, 0.2, 0.6)), blanco, 0.08, 0.95),                  # pecho
                   Pelaje(dir=(-1, -0.45, 0), largo=0.2, ancho=0.037, fuerza=0.28)],
            cabeza=[Capa(Elip((0.47, 0.3, 0), (0.12, 0.14, 0.6)), naranja, 0.08, 0.7),     # nuca
                    Capa(Plano((0.5, 0.17, 0), (-0.3, 1, 0)), blanco, 0.06),               # garganta
                    Capa(Elip((0.7, 0.28, 0), (0.13, 0.09, 0.6)), blanco, 0.035),          # mejillas
                    Capa(Elip((0.7, 0.47, 0), (0.09, 0.045, 0.14)), naranja, 0.04, 0.9),   # frente
                    Capa(Elip((0.82, 0.335, 0), (0.1, 0.03, 0.026)), blanco, 0.025, 0.9),  # caña
                    Pelaje(dir=(-1, -0.4, 0), largo=0.13, ancho=0.035, fuerza=0.16, region=Plano((0.74, 0, 0), (1, 0, 0))),
                    # vetas oscuras de la frente
                    *[Capa(Elip((0.7, 0.475, dz), (0.045, 0.03, 0.005)), pardo, 0.01, 0.7) for dz in (-0.085, -0.035, 0.035, 0.085)],
                    *[Capa(Elip((0.765, 0.418, 0.075 * s), (0.04, 0.016, 0.035)), blanco, 0.02, 0.9) for s in (1, -1)],  # cejas
                    # oreja: borde blanco e interior tostado
                    *[Capa(lam_oreja(s, k=1.05, fuera=0.03, grosor=0.05), blanco, 0.01) for s in (1, -1)],
                    *[Capa(lam_oreja(s, k=0.66, fuera=0.03, grosor=0.05), tostado, 0.035, 0.9) for s in (1, -1)],
                    # lagrimal: del ojo al hocico, y rabillo
                    *[Capa(Elip((0.82, 0.318, 0.05 * s), (0.045, 0.013, 0.03), rot=(0, 0, -38)), naranja, 0.014, 0.95) for s in (1, -1)],
                    Capa(Elip((0.715, 0.36, 0), (0.03, 0.012, 0.6), rot=(0, 0, -10)), naranja, 0.018, 0.7),
                    *borde_ojo(ojo, 0.024, "2a1a10", alto=0.8, fuerza=0.8),
                    Capa(Elip((0.835, 0.253, 0), (0.06, 0.005, 0.6), rot=(0, 0, -4)), pardo, 0.009, 0.85),  # boca
                    Capa(Elip((0.908, 0.293, 0), (0.027, 0.026, 0.034)), negro, 0.008)],      # trufa
            patas=[Capa(Plano((0.02, 0, 0), (-1, -0.12, 0)), blanco, 0.05, 0.9),              # blanco por delante
                   Capa(Plano((0, -0.3, 0), (0, 1, 0)), blanco, 0.14, 0.95),
                   Pelaje(dir=(0, -1, 0), largo=0.14, ancho=0.035, fuerza=0.14),
                   *[Capa(Elip((0.095, -0.455, dz), (0.02, 0.022, 0.004)), pardo, 0.007, 0.7) for dz in (-0.017, 0.017)]],
            cola=[Capa(Plano((0, -0.5, 0), (0, -1, 0)), naranja, 0.05, 0.6),
                  lomo(0.06, pardo, 0.12, 0.5),
                  Capa(Elip((-1.09, -0.3, 0), (0.12, 0.12, 0.13)), negro, 0.06),              # punta negra
                  Pelaje(dir=(-1, -0.6, 0), largo=0.24, ancho=0.04, fuerza=0.32)]),
        anclas=dict(cabeza=(0.44, 0.17, 0), cola=(-0.46, 0.08, 0), dorso=(0, 0.24, 0),
                    cadera=(0.32, -0.1, 0.13), cadera2=(0.0, -0.1, 0.13), pecho=(0.38, -0.15, 0.14),
                    lado=(0, 0.05, 0.2), cabeza_top=(0.63, 0.48, 0)),
        foco=dict(cabeza=(Elip((0.8, 0.32, 0), (0.15, 0.16, 0.18)), 7.0)),
        presupuesto=dict(cabeza=(400, 200)),
    )


def escorpion():
    # Escorpión emperador, según fotos: negro azulado y brillante, robusto.
    # Abdomen de placas solapadas que se levanta hacia la cola; cola gruesa y
    # segmentada, arqueada hacia delante, con la vesícula rojiza y el aguijón
    # negro en garfio. Pinzas ENORMES, de mano abombada y granulosa, con los
    # dedos curvos y abiertos. Patas recias de puntas rojizas, quelíceros
    # ocres y membrana parda en los costados. El negro puro se perdería sobre
    # los fondos oscuros: la base es pizarra y el brillo va pintado.
    negro, brillo, junta = "383c43", "9ba4ad", "121317"
    mano_c, grano, membrana = "403b3f", "8b8286", "8b775a"
    vesic, aguijon, pie, quel = "a04c26", "140e0a", "7a3f26", "80643a"

    def inclinado(i):
        """Centro e inclinación del terguito `i`: el abdomen sube hacia la cola."""
        t = i / 6.0
        return (0.02 - 0.128 * i, 0.02 + 0.2 * t ** 2.2, 0), -32.0 * t ** 1.4

    anchos = [0.28, 0.315, 0.33, 0.33, 0.31, 0.275, 0.215]
    altos = [0.135, 0.145, 0.15, 0.15, 0.145, 0.135, 0.12]
    tergos, pint_tergos = [], []
    for i in range(7):
        c, ang = inclinado(i)
        arriba = M.rotar((0, 1, 0), (0, 0, ang))
        tergos.append(Elip(c, (0.096, altos[i], anchos[i]), negro, rot=(0, 0, ang), suave=0.018))
        pint_tergos += [Capa(Elip(add(c, add(mul(arriba, altos[i]), M.rotar((0.015, 0, 0), (0, 0, ang)))), (0.026, 0.06, anchos[i] * 0.62),
                                  rot=(0, 0, ang)), brillo, 0.045, 0.75),
                        Capa(Elip(add(c, M.rotar((-0.064, 0, 0), (0, 0, ang))), (0.012, 0.4, 0.6), rot=(0, 0, ang)), junta, 0.022, 0.9)]

    # Metasoma: 5 segmentos que suben y se arquean hacia delante.
    p = (-0.79, 0.27, 0)
    pts = [p]
    for lg, ang in ((0.19, 122), (0.2, 102), (0.215, 78), (0.235, 48), (0.28, 12)):
        p = add(p, M.rotar((lg, 0, 0), (0, 0, ang)))
        pts.append(p)
    grosor = [0.1, 0.095, 0.092, 0.088, 0.08]
    cola, pint_cola = [], []
    for i in range(5):
        a, b = pts[i], pts[i + 1]
        d = norm(sub(b, a))
        fuera = (-d[1], d[0], 0.0)                              # dorso del segmento
        c = M.lerp(a, b, 0.5)
        cola.append(elip_entre(sub(a, mul(d, 0.035)), add(b, mul(d, 0.035)), grosor[i], grosor[i] * 0.95, negro,
                               suave=0.0 if i == 0 else 0.012))
        rz = math.degrees(math.atan2(d[1], d[0]))
        pint_cola += [Capa(Elip(add(c, mul(fuera, s * grosor[i])), (0.07, 0.04, 0.03), rot=(0, 0, rz)), brillo, 0.035, 0.7) for s in (1, -1)]
        pint_cola += [Capa(Elip(add(c, (0, 0, 0.09)), (0.065, 0.02, 0.09), rot=(0, 0, rz)), brillo, 0.035, 0.55),
                      Capa(Elip(b, (0.013, 0.16, 0.16), rot=(0, 0, rz)), junta, 0.02, 0.9)]
    v = add(pts[5], (0.1, -0.03, 0))
    cola += [Elip(v, (0.12, 0.092, 0.088), vesic, rot=(0, 0, -20), suave=0.02),
             Cono(add(v, (0.04, -0.025, 0)), add(v, (0.13, -0.085, 0)), 0.062, 0.03, vesic, suave=0.04),
             # acúleo explícito: en la rejilla SDF perdería la punta
             tubo([add(v, d) for d in ((0.09, -0.065, 0), (0.132, -0.088, 0), (0.165, -0.135, 0),
                                       (0.165, -0.2, 0), (0.135, -0.25, 0))],
                  [0.029, 0.029, 0.024, 0.014, 0.002], aguijon, lados=5, tapas=False)]

    # Pinza (+Z; el montaje la refleja): brazo recio, mano abombada y dos dedos.
    hombro, codo, muneca = (0.5, 0.0, 0.2), (0.62, 0.1, 0.46), (0.83, 0.07, 0.56)
    mano = (1.05, 0.06, 0.54)
    fijo = [(1.18, 0.04, 0.65), (1.4, 0.05, 0.64), (1.58, 0.04, 0.5)]
    movil = [(1.18, 0.06, 0.44), (1.37, 0.05, 0.36), (1.54, 0.04, 0.37)]
    pinza = [*cadena([hombro, codo, muneca], [0.062, 0.072, 0.06], negro, suave=0.03),
             Elip(mano, (0.24, 0.155, 0.2), mano_c, rot=(0, 8, 0), suave=0.035),
             *cadena(fijo, [0.085, 0.056, 0.014], negro, suave=0.03),
             *cadena(movil, [0.078, 0.05, 0.014], negro, suave=0.03)]

    return dict(
        torso=[Elip((0.3, 0.02, 0), (0.3, 0.14, 0.275), negro, suave=0), *tergos],
        cabeza=[Elip((0.56, 0.025, 0), (0.18, 0.12, 0.225), negro, suave=0),                       # frente del caparazón
                *[Elip((0.66, 0.03, 0.11 * s), (0.1, 0.085, 0.09), negro, suave=0.03) for s in (1, -1)],  # lóbulos
                Elip((0.55, 0.125, 0), (0.075, 0.05, 0.065), negro, suave=0.03),                   # tubérculo ocular
                *[Elip((0.77, -0.01, 0.052 * s), (0.07, 0.048, 0.045), quel, suave=0.02) for s in (1, -1)],  # quelíceros
                *ojos((0.585, 0.155, 0.045), 0.022, iris="4a2c16", dir=(0.5, 0.6, 0.6))],
        pata=[*cadena([(0, 0, 0), (0.0, 0.16, 0.22), (0.0, 0.1, 0.43), (0.0, -0.24, 0.56)],
                      [0.055, 0.05, 0.04, 0.015], negro, suave=0.02)],
        cola=cola,
        extra=pinza,
        pintura=dict(
            torso=[Capa(Elip((0.36, 0.17, 0), (0.16, 0.05, 0.13)), brillo, 0.07, 0.65),
                   Moteado(escala=0.07, fuerza=0.15),
                   *pint_tergos,
                   Capa(Elip((0.36, 0.17, 0), (0.25, 0.06, 0.008)), junta, 0.02, 0.8),              # surco central
                   Capa(Elip((0.13, 0.0, 0), (0.012, 0.4, 0.6)), junta, 0.022, 0.9),
                   Capa(Elip((-0.3, -0.035, 0), (0.45, 0.028, 0.6), rot=(0, 0, -8)), membrana, 0.03, 0.85),
                   vientre(-0.09, "4a4038", 0.04)],
            cabeza=[*[Capa(Elip((0.64, 0.12, 0.12 * s), (0.07, 0.03, 0.05)), brillo, 0.05, 0.75) for s in (1, -1)],
                    Moteado(escala=0.06, fuerza=0.15),
                    Capa(Elip((0.7, 0.1, 0), (0.1, 0.07, 0.012)), junta, 0.02, 0.8),
                    Capa(Elip((0.81, -0.01, 0), (0.07, 0.06, 0.1)), quel, 0.02),
                    Capa(Elip((0.8, -0.01, 0), (0.12, 0.08, 0.007)), junta, 0.012, 0.9),
                    Capa(Elip((0.87, -0.03, 0), (0.03, 0.05, 0.12)), "4a2818", 0.03),
                    *[Capa(Elip((0.585, 0.15, 0.045 * s), (0.037, 0.033, 0.034)), brillo, 0.015, 0.8) for s in (1, -1)]],
            cola=[*pint_cola, Moteado(escala=0.06, fuerza=0.12),
                  Capa(Elip(v, (0.15, 0.115, 0.11), rot=(0, 0, -20)), vesic, 0.02),
                  Capa(Elip(add(v, (-0.01, 0.07, 0)), (0.06, 0.04, 0.05)), "d08048", 0.05, 0.8),
                  Capa(Plano(add(v, (0.105, -0.05, 0)), (-0.8, 0.45, 0)), aguijon, 0.04)],
            patas=[Capa(Elip((0, 0.18, 0.32), (0.03, 0.06, 0.1), rot=(12, 0, 0)), brillo, 0.04, 0.6),
                   Capa(Elip((0, 0.12, 0.44), (0.08, 0.03, 0.02)), junta, 0.02, 0.8),
                   Capa(Plano((0, -0.08, 0), (0, 1, 0)), pie, 0.1, 0.9)],
            extra=[Capa(Elip(mano, (0.24, 0.19, 0.22), rot=(0, 8, 0)), mano_c, 0.04),
                   Capa(Elip(add(mano, (-0.02, 0.15, 0)), (0.14, 0.06, 0.1)), grano, 0.08, 0.7),
                   Escamas(tam=0.042, fuerza=0.6, junta=junta, irregular=0.8, region=Elip(mano, (0.25, 0.2, 0.23), rot=(0, 8, 0))),
                   Capa(Elip((0.7, 0.16, 0.5), (0.1, 0.03, 0.035), rot=(0, -25, -8)), brillo, 0.04, 0.7),
                   *[Capa(Elip(muneca, (0.018, 0.1, 0.1), rot=(0, 20, 0)), "a89a84", 0.02, 0.8)],
                   *[Capa(Elip(add(c, (0, 0.045, 0)), (0.08, 0.02, 0.018), rot=(0, r, 0)), brillo, 0.03, 0.7)
                     for c, r in ((fijo[1], 18), (movil[1], 8))],
                   Capa(Plano((1.53, 0, 0), (-1, 0, 0)), junta, 0.06, 0.8)]),
        anclas=dict(cabeza=(0.52, 0.02, 0), cola=(-0.79, 0.27, 0), dorso=(-0.2, 0.16, 0),
                    lado=(-0.15, 0.06, 0.3), pecho=(0.5, 0.0, 0.2),
                    cadera=(0.3, -0.05, 0.2), cadera2=(-0.1, -0.05, 0.25),
                    cabeza_top=(0.57, 0.16, 0)),
        extra_modo="pecho+par",
        presupuesto=dict(extra=(150, 56), cola=(230, 80)),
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


class Placas:
    """Placas anchas en fila (escudos ventrales, bandas de coraza): una junta
    oscura cada `paso` a lo largo de `dir` y, justo antes, el filo claro de la
    placa que monta encima. `arco` curva las juntas con la distancia al eje Z.
    `cortes` = (ancho, radio) parte cada fila en placas alrededor del eje X."""
    def __init__(self, o, dir, paso, junta, filo=None, fuerza=0.8, region=None, arco=0.0, cortes=None):
        self.cortes = cortes
        self.o, self.dir, self.paso, self.junta = o, norm(dir), paso, M.color(junta)
        self.filo, self.fuerza, self.region, self.arco = filo and M.color(filo), fuerza, region, arco

    def aplicar(self, p, rgb):
        if self.region is not None and self.region.d(p) > 0:
            return rgb
        t = dot(sub(p, self.o), self.dir) + self.arco * p[2] * p[2]
        f = t / self.paso - math.floor(t / self.paso)             # 0 = recién pasada la junta
        ancho = 0.017 / self.paso
        if self.filo:
            rgb = mezclar(rgb, self.filo, self.fuerza * max(0.0, min(1.0, (f - 0.45) / 0.4)))
        if self.cortes:
            g = math.atan2(abs(p[2]), p[1] - self.o[1]) * self.cortes[1] / self.cortes[0]
            g = abs(g - math.floor(g) - 0.5) * self.cortes[0]
            rgb = mezclar(rgb, self.junta, 0.6 * self.fuerza * max(0.0, 1.0 - g / 0.016))
        return mezclar(rgb, self.junta, self.fuerza * max(0.0, 1.0 - max(0.0, min(f, 1.0 - f) - ancho * 0.5) / ancho))


def cobra_real():
    # Cobra erguida en amenaza, según fotos: cuerpo grueso que se levanta del
    # suelo y se ensancha en una capucha larga, más ancha en el tercio superior.
    # De frente, franja dorada de escudos ventrales anchos con juntas finas y, a
    # los lados, escamas pizarra sobre fondo dorado; por detrás, escamas pardas
    # con el dibujo de "anteojos". Cabeza ancha y aplanada de placas grandes,
    # ojo oscuro bajo una ceja marcada y labio amarillento.
    pardo, junta, oscuro = "8c7b58", "3a3324", "4a4230"
    oro, marfil, seda = "dba84e", "efdcae", "8a5f28"
    placa, labio = "9a8764", "e0b868"

    AMP = 0.2                                        # amplitud de la S del suelo
    x0, x1 = -0.5, 0.26

    def z_s(x):
        return AMP * math.sin(2 * math.pi * (x - x0) / (x1 - x0))

    xs = [x0 + (x1 - x0) * i / 8 for i in range(9)]
    suelo = [(x, -0.012 * (1 - i / 8), z_s(x)) for i, x in enumerate(xs)]
    # El cuello se dobla hacia delante dentro del torso: cualquier cabeza se
    # engancha así a un cuello ya horizontal, como en los demás animales.
    subida = [(0.39, 0.06, 0), (0.465, 0.23, 0), (0.48, 0.43, 0), (0.465, 0.65, 0), (0.455, 0.86, 0),
              (0.468, 0.93, 0), (0.52, 0.968, 0)]
    cuerpo = cadena(suelo + subida, [0.082, 0.088, 0.094, 0.098, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.096, 0.088, 0.074, 0.062,
                                     0.062, 0.06], pardo, suave=0.05)

    # Capucha: dos mitades ahuecadas hacia delante. Acaba bajo la curva del
    # cuello para enmarcar la cabeza por detrás sin atravesarla.
    def hx(y, z):
        return 0.452 + 0.3 * abs(z) + 0.05 * max(0.0, 0.65 - y)

    contorno = [(0.925, 0.0), (0.915, 0.085), (0.87, 0.17), (0.79, 0.228), (0.69, 0.232), (0.57, 0.2),
                (0.45, 0.145), (0.33, 0.09), (0.28, 0.0)]

    def lam_capucha(s, dx=0.0, grosor=0.055):
        return Lamina([(hx(y, z) + dx, y, z * s) for y, z in contorno], grosor, pardo, curva=0.008, suave=0.05)

    franja = Elip((0.655, 0.42, 0), (0.175, 0.78, 0.108))           # escudos ventrales

    def anteojos():
        """Dibujo del dorso de la capucha: dos anillos unidos por una V."""
        capas = []
        for r, col in ((0.036, "1d1813"), (0.018, marfil)):
            capas += [Capa(elip_entre((0.43, 0.735, 0.1 * s), (0.39, 0.6, 0.0), r * 1.3, r * 1.3, col), col, 0.014) for s in (1, -1)]
        for r, col in ((0.078, "1d1813"), (0.058, marfil), (0.034, "1d1813")):
            capas += [Capa(Elip((0.435, 0.765, 0.108 * s), (0.055, r, r)), col, 0.014) for s in (1, -1)]
        return capas

    ojo = (0.685, 1.0, 0.079)
    return dict(
        torso=[*cuerpo, lam_capucha(1), lam_capucha(-1)],
        cabeza=[*cadena([(0.5, 0.962, 0), (0.56, 0.976, 0)], [0.062, 0.064], placa, suave=0.05),
                Elip((0.6, 0.99, 0), (0.135, 0.06, 0.094), placa, suave=0.05),                     # cráneo plano
                *[Elip((0.565, 0.965, 0.055 * s), (0.09, 0.05, 0.058), placa, suave=0.04) for s in (1, -1)],  # quijadas
                Elip((0.72, 0.977, 0), (0.092, 0.05, 0.074), placa, rot=(0, 0, -6), suave=0.04),   # hocico romo
                Elip((0.65, 0.937, 0), (0.145, 0.03, 0.074), placa, suave=0.025),                  # mandíbula
                *[elip_entre((0.625, 1.03, 0.07 * s), (0.735, 1.018, 0.058 * s), 0.02, 0.018, placa, suave=0.02) for s in (1, -1)],
                *ojos(ojo, 0.027, iris="5a3414", dir=(0.5, 0.05, 1))],
        pata=[],
        cola=[*cadena([(-0.46, -0.012, 0), (-0.6, -0.018, -0.14), (-0.75, -0.028, -0.17), (-0.88, -0.044, -0.08),
                       (-0.95, -0.06, 0.06), (-0.92, -0.075, 0.18)],
                      [0.082, 0.076, 0.062, 0.046, 0.03, 0.014], pardo, suave=0.05)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.03, oscuro, 0.08, 0.35),
                   # cara delantera de la capucha, dorada entre escamas pizarra
                   *[Capa(lam_capucha(s, 0.035, 0.035), "a88446", 0.03) for s in (1, -1)],
                   Escamas(tam=0.054, fuerza=0.62, junta=junta, irregular=0.25),
                   *[Capa(Elip((0.52, 0.64, 0.235 * s), (0.2, 0.4, 0.07)), oscuro, 0.08, 0.45) for s in (1, -1)],
                   *anteojos(),
                   Capa(franja, oro, 0.025),
                   Capa(Elip((0.6, 0.6, 0), (0.12, 0.1, 0.1)), marfil, 0.1, 0.75),
                   Placas((0, 0, 0), (0, 1, 0), 0.062, seda, marfil, 0.65, region=franja, arco=-1.5),
                   vientre(-0.055, oro, 0.03)],
            cabeza=[Capa(Elip((0.62, 1.05, 0), (0.2, 0.035, 0.6)), "6f614b", 0.04, 0.8),            # coronilla
                    Escamas(tam=0.066, fuerza=0.6, junta=junta, irregular=0.4, region=Plano((0.765, 0, 0), (1, 0, 0))),
                    Capa(Elip((0.67, 0.928, 0), (0.17, 0.03, 0.6), rot=(0, 0, 2)), labio, 0.016),   # labio y mentón
                    Capa(Elip((0.58, 0.82, 0), (0.1, 0.12, 0.6)), oro, 0.025),                      # garganta
                    Placas((0, 0, 0), (0, 1, 0), 0.062, seda, marfil, 0.5, region=Elip((0.6, 0.8, 0), (0.11, 0.1, 0.6)), arco=-1.5),
                    Capa(Elip((0.685, 0.953, 0), (0.135, 0.006, 0.6), rot=(0, 0, 3)), "2a1d12", 0.009, 0.9),  # boca
                    *[Capa(Elip((0.8, 0.988, 0.036 * s), (0.02, 0.009, 0.011)), "1e1812", 0.008) for s in (1, -1)],  # narinas
                    *borde_ojo(ojo, 0.02, "1c1710", alto=0.9)],
            cola=[lomo(0.0, oscuro, 0.08, 0.35),
                  Escamas(tam=0.054, fuerza=0.62, junta=junta, irregular=0.25),
                  vientre(-0.07, oro, 0.025),
                  Capa(Plano((-0.82, 0, 0), (1, 0, 0)), oscuro, 0.2, 0.6)]),
        anclas=dict(cabeza=(0.52, 0.968, 0), cola=(-0.46, -0.012, 0), dorso=(-0.12, 0.09, 0),
                    lado=(0.28, 0.05, 0.09), pecho=(0.43, 0.2, 0.07),
                    cadera=(0.28, -0.03, 0.12), cadera2=(-0.12, -0.03, 0.1),
                    cabeza_top=(0.6, 1.045, 0)),
        foco=dict(cabeza=(Elip((0.7, 0.98, 0), (0.15, 0.1, 0.13)), 4.0)),
        presupuesto=dict(cabeza=(380, 150), torso=(640, 200)),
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
    # Armadillo de seis bandas, según fotos: coraza en cúpula continua, ancha y
    # baja, color arena: escudo escapular de placas, siete bandas de placas
    # rectangulares con juntas oscuras y escudo pélvico; el borde cae como una
    # falda. Cabeza grande, ancha y en cuña, con un escudo de placas que llega
    # casi a la nariz y hace de visera sobre los ojos; orejas cortas y redondas
    # a los lados; cara pardo rojiza y hocico romo con narinas. Patas fuertes y
    # rojizas de uñas largas. Cola cónica anillada.
    coraza, claro, oscuro = "b99872", "d8c39e", "4a3a2c"
    cara, rojizo, rosa = "6a4436", "a4604a", "cf7a60"
    nariz, una = "57504f", "7d6c5e"

    # Oreja: base B (lado +Z), eje A, normal N (abre hacia delante y fuera).
    B = (0.965, 0.14, 0.2)
    A = norm((-0.2, 0.68, 0.7))
    N = norm(sub((1.0, 0.0, 0.35), mul(A, dot((1.0, 0.0, 0.35), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.05, -0.03), (-0.078, 0.07), (-0.07, 0.15), (-0.03, 0.195), (0.03, 0.195),
                    (0.07, 0.15), (0.078, 0.07), (0.05, -0.03)]

    def lam_oreja(s, k=1.0, fuera=0.0, grosor=0.05):
        pts = [add(add(B, mul(N, fuera)), add(mul(W, t * k), mul(A, 0.09 + (h - 0.09) * k))) for t, h in perfil_oreja]
        return Lamina([(x, y, z * s) for x, y, z in pts], grosor, rojizo, suave=0.025)

    eje_cola = [(-0.78, 0.0, 0), (-1.02, -0.09, 0), (-1.26, -0.19, 0), (-1.48, -0.26, 0)]
    dir_cola = norm(sub(eje_cola[-1], eje_cola[0]))
    ojo = (1.215, 0.018, 0.17)
    unas = [((0.12, -0.232, 0.02 + dz), (0.255, -0.262, 0.02 + 1.35 * dz)) for dz in (-0.052, 0.0, 0.052)]
    x_banda, paso = 0.34, 0.1                       # primera junta y ancho de banda
    zona_bandas = Elip((x_banda - 3.5 * paso, 0.2, 0), (3.5 * paso, 5.0, 5.0))

    return dict(
        torso=[Elip((-0.03, 0.05, 0), (0.82, 0.37, 0.46), coraza, suave=0),               # cúpula
               Elip((-0.36, 0.06, 0), (0.47, 0.36, 0.47), coraza, suave=0.1),             # escudo pélvico
               Elip((0.4, 0.03, 0), (0.4, 0.34, 0.45), coraza, suave=0.1),                # escudo escapular
               Elip((-0.03, -0.14, 0), (0.83, 0.08, 0.49), coraza, suave=0.06),           # falda
               Elip((0.0, -0.17, 0), (0.64, 0.16, 0.32), cara, suave=0.08)],              # vientre
        cabeza=[Cono((0.7, -0.02, 0), (0.95, 0.02, 0), 0.22, 0.2, cara, suave=0),
                Elip((1.0, 0.03, 0), (0.21, 0.16, 0.2), cara, suave=0.06),                         # cráneo
                Elip((1.08, -0.05, 0), (0.19, 0.1, 0.165), cara, suave=0.05),                      # mejillas
                Cono((1.17, -0.015, 0), (1.43, -0.105, 0), 0.125, 0.074, cara, suave=0.06),        # hocico en cuña
                Elip((1.47, -0.1, 0), (0.05, 0.056, 0.066), nariz, suave=0.03),                    # trufa
                Elip((1.08, 0.12, 0), (0.34, 0.07, 0.215), coraza, rot=(0, 0, -23), suave=0.018),  # escudo
                lam_oreja(1), lam_oreja(-1),
                *ojos(ojo, 0.042, iris="2a1810", dir=(0.6, 0.05, 1))],
        pata=[*cadena([(0, 0.04, 0), (0.0, -0.1, 0.015), (0.03, -0.205, 0.02)], [0.115, 0.085, 0.07], rojizo),
              Elip((0.08, -0.228, 0.02), (0.085, 0.036, 0.08), rojizo, suave=0.04),
              *[Cono(p, q, 0.032, 0.013, una, suave=0.012) for p, q in unas]],
        cola=[*cadena(eje_cola, [0.125, 0.092, 0.06, 0.028], coraza, suave=0.05)],
        extra=[],
        pintura=dict(
            torso=[Capa(Elip((0.0, 0.5, 0), (0.9, 0.25, 0.5)), "a5855a", 0.2, 0.5),
                   Capa(Plano((0, -0.03, 0), (0, 1, 0)), "b87a55", 0.2, 0.55),            # bajos rojizos
                   *[Escamas(tam=0.088, fuerza=0.6, junta=oscuro, irregular=0.45, region=reg)
                     for reg in (Plano((x_banda, 0, 0), (-1, 0, 0)), Plano((x_banda - 7 * paso, 0, 0), (1, 0, 0)))],
                   Placas((x_banda, 0, 0), (-1, 0, 0), paso, oscuro, claro, 0.75, region=zona_bandas, cortes=(0.085, 0.42)),
                   *[Capa(Elip((x, 0, 0), (0.011, 5, 5)), oscuro, 0.012, 0.8) for x in (x_banda, x_banda - 7 * paso)],
                   Capa(Elip((0, -0.185, 0), (0.95, 0.03, 0.6)), claro, 0.03, 0.6),       # cerdas claras del borde
                   vientre(-0.2, cara, 0.025)],
            cabeza=[Capa(Elip((1.2, -0.13, 0), (0.26, 0.05, 0.6)), rojizo, 0.05, 0.6),
                    Pelaje(dir=(-1, -0.5, 0), largo=0.11, ancho=0.035, fuerza=0.3, region=Plano((1.36, 0, 0), (1, 0, 0))),
                    # escudo: filo claro y placas
                    Capa(Elip((1.08, 0.135, 0), (0.36, 0.074, 0.24), rot=(0, 0, -23)), claro, 0.012),
                    Capa(Elip((1.05, 0.2, 0), (0.32, 0.1, 0.18), rot=(0, 0, -23)), coraza, 0.05),
                    Escamas(tam=0.08, fuerza=0.65, junta=oscuro, irregular=0.5,
                            region=Elip((1.08, 0.14, 0), (0.355, 0.08, 0.235), rot=(0, 0, -23))),
                    # hocico oscuro, narinas y boca
                    Capa(Elip((1.485, -0.1, 0), (0.07, 0.085, 0.1)), nariz, 0.04),
                    *[Capa(Elip((1.52, -0.095, 0.028 * s), (0.03, 0.016, 0.014)), "17110f", 0.009) for s in (1, -1)],
                    Capa(Elip((1.35, -0.145, 0), (0.14, 0.007, 0.6), rot=(0, 0, -14)), "2a1a15", 0.01, 0.85),
                    # ojo con cerco rojizo
                    *[Capa(Elip((ojo[0], ojo[1] - 0.008, ojo[2] * s), (0.07, 0.054, 0.06)), rojizo, 0.018, 0.9) for s in (1, -1)],
                    *borde_ojo(ojo, 0.031, "1e120e", alto=0.9),
                    *[Capa(lam_oreja(s, fuera=0.0, grosor=0.07), "7a4a3a", 0.012) for s in (1, -1)],
                    *[Capa(lam_oreja(s, k=0.72, fuera=0.026, grosor=0.036), rosa, 0.018) for s in (1, -1)]],
            patas=[Capa(Plano((0, -0.08, 0), (0, -1, 0)), cara, 0.1, 0.8),
                   Escamas(tam=0.05, fuerza=0.45, junta=cara, region=Plano((0, -0.1, 0), (0, 1, 0))),
                   *[Capa(elip_entre(p, q, 0.036, 0.034, una), una, 0.01) for p, q in unas]],
            cola=[Escamas(tam=0.055, fuerza=0.4),
                  Placas(eje_cola[0], dir_cola, 0.085, oscuro, claro, 0.7)]),
        anclas=dict(cabeza=(0.8, 0.0, 0), cola=(-0.82, 0.0, 0), dorso=(0, 0.42, 0),
                    cadera=(0.46, -0.16, 0.3), cadera2=(0.0, -0.16, 0.3), pecho=(0.62, -0.14, 0.3),
                    lado=(0, 0.06, 0.45), cabeza_top=(1.0, 0.22, 0)),
        extra_modo="dorso",
        foco=dict(cabeza=(Elip((1.28, 0.0, 0), (0.26, 0.16, 0.2)), 4.0)),
        presupuesto=dict(cabeza=(400, 180)),
    )


def abeja():
    # Abeja melífera (obrera): cabeza triangular de frente con ojos compuestos
    # grandes, antenas acodadas, tórax peludo leonado, cintura (pecíolo) y
    # abdomen con bandas ámbar y negras que acaba en el aguijón (rasgo, en el
    # TORSO). 6 patas finas y dos pares de alas membranosas claras (extra).
    pelo, pelo_osc, ambar, negro = "c2924a", "4a3420", "e0a032", "231a12"
    cara, ojo_c, pata_c, ala_c, vena = "a07c48", "2c1a1c", "4a3422", "b4bec4", "5a4430"
    crema, reflejo, mandib = "f0d9a0", "c4b6c6", "b0682c"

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
             Elip((0.48, 0.07, 0), (0.1, 0.22, 0.23), pelo, suave=0.04),             # gola de pelo
             Elip((0.0, -0.02, 0), (0.08, 0.08, 0.08), pelo_osc, suave=0.05),        # pecíolo
             *tergos,
             # aguijón: espina fina y oscura (explícita: el SDF la redondearía)
             tubo([add(punta, d) for d in ((0.03, 0.0, 0), (-0.08, -0.025, 0), (-0.22, -0.07, 0))],
                  [0.028, 0.016, 0.002], "120e0a", lados=5, tapas=False)]

    # Cabeza (hipognata: la cara mira delante-abajo): triangular de frente, con
    # los ojos compuestos a los lados, mandíbulas, lengua y antenas acodadas.
    def antena(z):
        return tubo([(0.85, 0.09, 0.045 * z), (0.92, 0.27, 0.1 * z), (1.04, 0.32, 0.17 * z),
                     (1.16, 0.25, 0.22 * z)], [0.026, 0.023, 0.022, 0.018], negro, lados=4, tapas=False)

    def en_ojos(radios, col, *resto, dx=0.0, dy=0.0, dz=0.0):
        """Capa igual en los dos ojos (desplazada del centro)."""
        return [Capa(Elip((0.755 + dx, 0.07 + dy, (0.16 + dz) * s), radios, rot=(0, 0, -12)), col, *resto) for s in (1, -1)]

    cabeza = [Elip((0.715, 0.05, 0), (0.14, 0.21, 0.19), cara, rot=(0, 0, -12), suave=0),
              Elip((0.8, -0.07, 0), (0.08, 0.13, 0.11), cara, rot=(0, 0, -12), suave=0.05),    # clípeo
              *[Elip((0.755, 0.07, 0.16 * s), (0.11, 0.18, 0.09), ojo_c, rot=(0, 0, -12), suave=0.012) for s in (1, -1)],
              *[Elip((0.825, -0.195, 0.036 * s), (0.05, 0.04, 0.04), mandib, suave=0.02) for s in (1, -1)],  # mandíbulas
              Cono((0.8, -0.2, 0), (0.76, -0.31, 0), 0.028, 0.015, mandib, suave=0.02),        # lengua
              antena(1), antena(-1)]

    # Pata (local): coxa-fémur que sale hacia fuera, tibia que baja y tarso.
    pata = [*cadena([(0, 0, 0), (0.02, 0.04, 0.2), (0.0, -0.18, 0.32), (-0.03, -0.34, 0.37)],
                    [0.046, 0.042, 0.034, 0.015], pata_c, suave=0.02)]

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
                   negro, 0.03) for i in range(0, 5)]
    return dict(
        torso=torso, cabeza=cabeza, pata=pata, cola=[], extra=extra,
        pintura=dict(
            torso=[Capa(Plano((-0.02, 0, 0), (1, 0, 0)), ambar, 0.06),                   # abdomen ámbar
                   *bandas,
                   Capa(Plano(eje_abd(-0.74), (1, 0, 0)), negro, 0.05),                  # punta oscura
                   Capa(Elip((0.3, -0.12, 0), (0.3, 0.14, 0.4)), pelo_osc, 0.1, 0.8),    # pecho oscuro
                   Capa(Elip((0.0, -0.02, 0), (0.07, 0.1, 0.1)), pelo_osc, 0.03),
                   Capa(Elip((0.5, 0.1, 0), (0.07, 0.3, 0.4)), crema, 0.08, 0.5),        # gola clara
                   Moteado(escala=0.12, fuerza=0.4, col="8a5f2c", region=Plano((0.04, 0, 0), (-1, 0, 0))),
                   Pelaje(dir=(-0.7, -1, 0), largo=0.13, ancho=0.037, fuerza=0.36, region=Plano((0.04, 0, 0), (-1, 0, 0))),
                   Moteado(escala=0.05, fuerza=0.1)],
            cabeza=[Pelaje(dir=(0.2, 1, 0), largo=0.12, ancho=0.035, fuerza=0.3),
                    Capa(Elip((0.64, 0.2, 0), (0.12, 0.1, 0.14)), pelo, 0.05, 0.8),            # coronilla peluda
                    Capa(Elip((0.86, 0.04, 0), (0.08, 0.1, 0.055)), crema, 0.03, 0.9),         # pelo claro entre los ojos
                    Capa(Elip((0.88, -0.1, 0), (0.07, 0.075, 0.07)), pelo_osc, 0.025, 0.85),   # clípeo
                    Capa(Elip((0.82, -0.24, 0), (0.08, 0.075, 0.09)), mandib, 0.02, 0.9),
                    # ojos: facetas, degradado cálido abajo y reflejo arriba
                    *en_ojos((0.115, 0.185, 0.1), ojo_c, 0.012),
                    *en_ojos((0.06, 0.08, 0.1), "6a3a2c", 0.06, 0.7, dy=-0.08),
                    *[Escamas(tam=0.036, fuerza=0.45, region=Elip((0.755, 0.07, 0.17 * s), (0.11, 0.18, 0.1), rot=(0, 0, -12)))
                      for s in (1, -1)],
                    *en_ojos((0.04, 0.045, 0.09), reflejo, 0.04, 0.7, dx=0.02, dy=0.08, dz=0.03),
                    *[Capa(Elip((0.79, 0.215, z), (0.03, 0.016, 0.014)), negro, 0.008)         # ocelos
                      for z in (0.0, 0.04, -0.04)]],
            patas=[Capa(Plano((0, -0.2, 0), (0, 1, 0)), "8a6234", 0.05, 0.85),             # tarsos
                   Moteado(escala=0.04, fuerza=0.12)],
            extra=[*venas, Capa(Plano(W(0, 0.85), mul(span, -1)), aclarar(ala_c, 0.3), 0.1, 0.6),
                   Moteado(escala=0.06, fuerza=0.05)]),
        anclas=dict(cabeza=(0.58, 0.06, 0), cola=(-0.9, -0.22, 0), dorso=(0.3, 0.3, 0),
                    lado=O, pecho=(0.5, -0.1, 0.15),
                    cadera=(0.3, -0.1, 0.15), cadera2=(0.3, -0.1, 0.16),
                    cabeza_top=(0.72, 0.26, 0)),
        extra_modo="lado+par",
        foco=dict(cabeza=(Elip((0.8, 0.0, 0), (0.16, 0.34, 0.26)), 4.0)),
        presupuesto=dict(cabeza=(400, 160)),
    )


def cuervo():
    # Cuervo grande, según foto: cuerpo erguido y lleno, cabeza lisa cuya frente
    # baja sin escalón hasta un pico tan largo como ella, alto, curvo y con
    # gancho; cerdas sobre la base del pico y barba de plumas lacias en la
    # garganta; cola en cuña. Negro con brillo azul violáceo en garganta, hombros
    # y alas; garras claras. De la plantilla `ave` usa patas y alas.
    negro, pico_c, brillo, violeta = "2a2a31", "222227", "3d4760", "463f58"
    filo, reflejo = "565f7a", "6c6e78"
    out = ave(negro, negro, negro, pico_c, "26262c", negro, "1e1e26",
              garras="b5a68c", iris="3a2618", ala="ancha", calza=negro, cere=negro,
              pico_punta=pico_c, remeras="20202a")

    A = 48.0                                       # inclinación del cuerpo
    ca, sa = math.cos(math.radians(A)), math.sin(math.radians(A))

    def eje(t, n):
        """Punto a `t` a lo largo del cuerpo y `n` hacia el lomo."""
        return (t * ca - n * sa, t * sa + n * ca, 0.0)

    out["torso"] = [Elip(eje(0, 0), (0.46, 0.25, 0.24), negro, rot=(0, 0, A), suave=0),
                    Elip(eje(0.14, -0.07), (0.28, 0.23, 0.225), negro, rot=(0, 0, A + 8), suave=0.14),   # pecho
                    Elip(eje(-0.2, -0.05), (0.28, 0.2, 0.21), negro, rot=(0, 0, A - 6), suave=0.12),     # vientre
                    Elip(eje(0.08, 0.11), (0.32, 0.13, 0.25), negro, rot=(0, 0, A - 6), suave=0.12),     # hombros
                    Cono(eje(-0.3, 0.03), eje(-0.5, 0.05), 0.16, 0.085, negro, suave=0.1)]               # rabadilla

    ojo = (0.567, 0.578, 0.094)
    culmen = [(0.6, 0.563, 0), (0.71, 0.566, 0), (0.805, 0.54, 0), (0.87, 0.495, 0), (0.892, 0.46, 0)]
    out["cabeza"] = [Cono((0.2, 0.24, 0), (0.38, 0.5, 0), 0.195, 0.15, negro, suave=0),                  # cuello
                     Elip((0.455, 0.56, 0), (0.165, 0.122, 0.125), negro, rot=(0, 0, -8), suave=0.07),   # cráneo
                     Elip((0.55, 0.56, 0), (0.1, 0.078, 0.084), negro, suave=0.05),                      # frente
                     *[Cono(culmen[i], culmen[i + 1], r0, r1, pico_c, suave=0.03 if i == 0 else 0.015)   # maxila
                       for i, (r0, r1) in enumerate(((0.063, 0.058), (0.058, 0.043), (0.043, 0.026), (0.026, 0.014)))],
                     elip_entre((0.58, 0.503, 0), (0.825, 0.487, 0), 0.037, 0.034, pico_c, suave=0.015),  # mandíbula
                     elip_entre((0.56, 0.607, 0), (0.71, 0.61, 0), 0.026, 0.036, negro, suave=0.025),    # cerdas
                     # barba: bulto lacio que acaba en mechones
                     Elip((0.43, 0.37, 0), (0.1, 0.17, 0.125), negro, rot=(0, 0, 14), suave=0.05),
                     *[Cono((0.47, 0.34, z), (0.5 - abs(z) * 0.5, 0.2, z * 1.3), 0.05, 0.016, negro, suave=0.03)
                       for z in (0.0, 0.075, -0.075)],
                     *ojos(ojo, 0.024, iris="4a3020", dir=(0.5, 0.08, 1))]

    # cola en cuña: las rectrices centrales, más largas
    ang = math.radians(180 + 36)
    u = (math.cos(ang), math.sin(ang), 0.0)
    R, lc = eje(-0.42, 0.04), 0.66

    def C2(l, z):
        return add(R, (u[0] * l, u[1] * l, z))

    perfil = [(0.0, 0.07), (0.3 * lc, 0.11), (0.6 * lc, 0.15), (0.78 * lc, 0.15), (0.9 * lc, 0.1),
              (lc, 0.0), (0.9 * lc, -0.1), (0.78 * lc, -0.15), (0.6 * lc, -0.15), (0.3 * lc, -0.11),
              (0.0, -0.07)]
    out["cola"] = [Elip(C2(0.08, 0), (0.16, 0.075, 0.1), negro, rot=(0, 0, 36), suave=0),
                   Lamina([C2(l, z) for l, z in perfil], 0.045, negro, agudos=(5,), curva=-0.012, suave=0.06)]

    pin = out["pintura"]
    pin["torso"] = [Capa(Elip(eje(0.3, 0.0), (0.22, 0.4, 0.6), rot=(0, 0, A)), brillo, 0.2, 0.6),        # hombros y pecho
                    Moteado(escala=0.14, fuerza=0.6, col=violeta),
                    Plumas(dir=(-ca, -sa, 0), tam=(0.13, 0.075), fuerza=0.5, borde=filo)]
    pin["cabeza"] = [Capa(Elip((0.45, 0.33, 0), (0.12, 0.17, 0.6)), brillo, 0.1, 0.75),                  # garganta
                     Moteado(escala=0.12, fuerza=0.5, col=violeta, region=Plano((0.56, 0, 0), (1, 0, 0))),
                     Pelaje(dir=(-0.55, -1, 0), largo=0.15, ancho=0.037, fuerza=0.5, region=Plano((0.6, 0, 0), (1, 0, 0))),
                     # pico: lomo con reflejo, corte de la boca claro
                     Capa(Elip((0.8, 0.5, 0), (0.18, 0.12, 0.3)), pico_c, 0.02),
                     Capa(Elip((0.765, 0.59, 0), (0.1, 0.02, 0.3), rot=(0, 0, -12)), reflejo, 0.025, 0.85),
                     Capa(Elip((0.73, 0.51, 0), (0.12, 0.006, 0.3), rot=(0, 0, -5)), "0c0c0f", 0.01),
                     Capa(Elip((0.71, 0.492, 0), (0.09, 0.009, 0.3), rot=(0, 0, -3)), reflejo, 0.012, 0.6),
                     # cerco del ojo, para que no se pierda en el negro
                     *[Capa(Elip((ojo[0], ojo[1], ojo[2] * s), (0.042, 0.036, 0.05)), "5d6170", 0.014, 0.85) for s in (1, -1)]]
    pin["cola"] = [Plumas(dir=u, tam=(0.5, 0.07), fuerza=0.6, borde=filo, centro=R, lat=(0, 0, 1)),
                   Moteado(escala=0.05, fuerza=0.1)]
    pin["extra"] = [Capa(Plano((0, 0.6, 0), (0, -1, 0)), brillo, 0.2, 0.6),                # coberteras con brillo
                    Moteado(escala=0.16, fuerza=0.5, col=violeta),
                    *out.pop("plumas_ala")(filo, 0.7)]
    pin["patas"] = [Plumas(dir=(0, -1, 0), tam=(0.08, 0.06), fuerza=0.4, borde=filo, region=Plano((0, -0.2, 0), (0, -1, 0))),
                    Escamas(tam=0.045, fuerza=0.5, region=Plano((0, -0.2, 0), (0, 1, 0)))]
    out["anclas"].update(cabeza=(0.27, 0.32, 0), cola=R, cadera2=(0.02, -0.26, 0.12), cabeza_top=(0.46, 0.67, 0))
    out["foco"] = dict(cabeza=(Elip((0.73, 0.54, 0), (0.25, 0.14, 0.15)), 6.0))
    out["presupuesto"] = dict(cabeza=(400, 160))
    return out


class Radios:
    """Radios de una aleta en abanico: surcos oscuros cada `paso` grados desde
    `centro` (eje central `eje`, transversal `lat`), con el lomo del radio claro.
    `bandas` = (ancho, color) añade franjas a distancia constante del centro."""
    def __init__(self, centro, eje, lat, paso, surco, claro, fuerza=0.6, bandas=None):
        self.centro, self.eje, self.lat, self.paso = centro, norm(eje), norm(lat), paso
        self.surco, self.claro, self.fuerza, self.bandas = M.color(surco), M.color(claro), fuerza, bandas

    def aplicar(self, p, rgb):
        v = sub(p, self.centro)
        a, b = dot(v, self.eje), dot(v, self.lat)
        r = math.hypot(a, b)
        if self.bandas:
            f = (r + 0.03 * (M.ruido(p, 0.1) - 0.5)) / self.bandas[0]
            k = max(0.0, min(1.0, 2.5 * (0.75 - 2.0 * abs(f - math.floor(f) - 0.5))))
            rgb = mezclar(rgb, M.color(self.bandas[1]), 0.7 * k)
        f = math.degrees(math.atan2(b, a)) / self.paso
        f = 2.0 * abs(f - math.floor(f) - 0.5)                    # 0 = lomo del radio, 1 = surco
        rgb = mezclar(rgb, self.claro, self.fuerza * 0.6 * max(0.0, 1.0 - f / 0.6))
        return mezclar(rgb, self.surco, self.fuerza * max(0.0, (f - 0.55) / 0.45))


def pez_piedra():
    # Pez piedra, según fotos: una roca con aletas. Cuerpo alto y jorobado tras
    # una cabeza enorme y cúbica, cubierta de bultos, que se afila hacia la
    # cola; boca ancha de comisuras caídas en lo alto de un frente casi
    # vertical y ojos pequeños bajo crestas. Dorsal corrida a lo largo del lomo
    # con el filo dentado, pectorales enormes en abanico de borde ondulado y
    # caudal en abanico con bandas. Camuflaje gris oliva con musgo, ocres y
    # algún parche óxido; todo áspero, de puntas claras y grietas oscuras.
    base, claro, grieta = "77705a", "c4bca0", "26251e"
    musgo, oxido, ocre, boca = "4c5636", "8f5238", "97805a", "1f1a17"

    def roca(tam=0.075):
        """Piel de roca: manchas de camuflaje y, encima, bultos con grietas."""
        return [Moteado(escala=0.3, fuerza=1.6, col=musgo, octavas=1), Moteado(escala=0.21, fuerza=0.8, col=ocre, octavas=1),
                Moteado(escala=0.15, fuerza=0.9, col="3d382c", octavas=1),
                Escamas(tam=tam, fuerza=0.62, junta=grieta, irregular=0.95),
                Moteado(escala=0.06, fuerza=0.55, col=claro, octavas=1)]

    bultos = ((0.5, 0.2, 0.27, 0.085), (0.22, 0.24, 0.26, 0.08), (-0.1, 0.18, 0.22, 0.07),
              (0.38, 0.0, 0.35, 0.085), (0.05, 0.05, 0.31, 0.08), (-0.35, 0.07, 0.19, 0.06))
    verrugas = [Elip((x, y, z * s), (r, r * 0.85, r * 0.75), base, suave=0.04) for x, y, z, r in bultos for s in (1, -1)]

    # dorsal corrida: puntas y valles siguiendo el lomo
    def lomo_y(x):
        return 0.33 - 0.22 * max(0.0, 0.25 - x) ** 1.5

    puntas = [(0.62 - 0.155 * i, h) for i, h in enumerate((0.24, 0.33, 0.37, 0.36, 0.33, 0.29, 0.25, 0.2, 0.15))]
    cresta, agudos = [(0.72, 0.2, 0)], []
    for x, h in puntas:
        cresta.append((x, lomo_y(x) + h, 0))
        agudos.append(len(cresta) - 1)
        cresta.append((x - 0.095, lomo_y(x - 0.09) + 0.55 * h, 0))
    cresta += [(-0.76, 0.02, 0), (-0.2, 0.08, 0), (0.4, 0.15, 0)]

    # pectoral (local): eje hacia fuera y algo atrás, borde ondulado
    eje = norm((-0.45, -0.2, 0.87))
    cuerda = norm(sub((1.0, 0.0, 0.0), mul(eje, dot((1.0, 0.0, 0.0), eje))))
    aleta = [add(mul(eje, 0.0), mul(cuerda, 0.15))]
    for i in range(13):
        a = math.radians(66 - 12.0 * i)
        r = (0.66 if i % 2 == 0 else 0.58) * (1.0 - 0.1 * abs(i - 6) / 6)
        aleta.append(add(mul(eje, r * math.cos(a) + 0.02), mul(cuerda, r * math.sin(a))))
    aleta.append(mul(cuerda, -0.15))

    # caudal en abanico
    caudal = [(-0.92, 0.1, 0)]
    for i in range(9):
        a = math.radians(52 - 13.0 * i)
        r = 0.46 if i % 2 == 0 else 0.42
        caudal.append((-0.95 - r * math.cos(a), 0.04 + r * math.sin(a), 0))
    caudal.append((-0.92, -0.02, 0))

    ojo = (1.1, 0.225, 0.262)
    relieve = ((0.86, -0.06, 0.34, 0.085), (1.02, -0.14, 0.32, 0.08), (1.16, -0.05, 0.28, 0.07), (0.92, 0.12, 0.31, 0.075),
               (1.13, -0.22, 0.17, 0.075), (0.9, -0.22, 0.25, 0.08), (1.2, 0.18, 0.1, 0.06), (0.9, 0.3, 0.13, 0.075))
    return dict(
        torso=[Elip((0.2, 0.02, 0), (0.68, 0.33, 0.34), base, suave=0),
               Elip((0.36, -0.09, 0), (0.5, 0.22, 0.38), base, suave=0.14),       # vientre apoyado
               Elip((0.42, 0.14, 0), (0.4, 0.22, 0.27), base, suave=0.14),        # joroba
               Cono((-0.15, 0.02, 0), (-0.78, 0.03, 0), 0.25, 0.11, base, suave=0.22),
               *verrugas, Lamina(cresta, 0.1, base, agudos=tuple(agudos), borde=0.6, suave=0.05)],
        cabeza=[Elip((0.8, 0.02, 0), (0.3, 0.32, 0.33), base, suave=0),
                Elip((1.0, 0.06, 0), (0.27, 0.23, 0.36), base, suave=0.1),        # cráneo cúbico
                Elip((0.98, -0.14, 0), (0.28, 0.15, 0.36), base, suave=0.08),     # mejillas
                elip_entre((1.04, -0.27, 0), (1.27, 0.12, 0), 0.28, 0.13, base, suave=0.07),  # mandíbula alzada
                *[elip_entre((0.92, 0.27, 0.17 * s), (1.2, 0.26, 0.2 * s), 0.06, 0.06, base, suave=0.06) for s in (1, -1)],  # crestas
                *[Elip((x, y, z * s), (r, r * 0.9, r * 0.85), base, suave=0.03) for x, y, z, r in relieve for s in (1, -1)],
                *ojos(ojo, 0.04, iris="8a6a34", dir=(0.6, 0.35, 0.8))],
        pata=[Lamina(aleta, 0.07, base, curva=0.02, suave=0.04)],
        cola=[*cadena([(-0.7, 0.03, 0), (-0.9, 0.04, 0), (-1.02, 0.04, 0)], [0.125, 0.095, 0.07], base),
              Lamina(caudal, 0.07, base, suave=0.06),
              Lamina([(-0.7, -0.04, 0), (-0.74, -0.2, 0), (-0.88, -0.2, 0), (-0.97, -0.03, 0)], 0.055, base, suave=0.04)],  # anal
        extra=[],
        pintura=dict(
            torso=[*roca(),
                   Capa(Elip((0.1, 0.1, 0), (0.13, 0.08, 0.8), rot=(0, 0, 25)), oxido, 0.08, 0.5),
                   Capa(Elip((-0.42, 0.04, 0), (0.12, 0.06, 0.8), rot=(0, 0, 15)), oxido, 0.08, 0.45),
                   vientre(-0.22, claro, 0.1),
                   # dorsal: grietas en los valles y puntas claras
                   *[Capa(Elip((x - 0.08, lomo_y(x) + 0.5 * h, 0), (0.014, 0.6 * h, 0.07), rot=(0, 0, 12)), grieta, 0.025, 0.7) for x, h in puntas],
                   *[Capa(Elip((x, lomo_y(x) + h, 0), (0.05, 0.05, 0.1)), claro, 0.04, 0.8) for x, h in puntas]],
            cabeza=[*roca(),
                    Capa(Elip((0.98, -0.02, 0), (0.09, 0.07, 0.8)), oxido, 0.07, 0.5),
                    # boca: arco de comisuras caídas, con el labio claro debajo
                    *[Capa(Elip((1.28, 0.02, 0.12 * s), (0.2, 0.035, 0.18), rot=(28 * s, 0, 0)), claro, 0.05, 0.5) for s in (1, -1)],
                    *[Capa(Elip((1.28, 0.065, 0.11 * s), (0.2, 0.02, 0.17), rot=(28 * s, 0, 0)), boca, 0.02) for s in (1, -1)],
                    Capa(Elip((1.28, 0.105, 0), (0.2, 0.022, 0.09)), boca, 0.02),
                    *borde_ojo(ojo, 0.032, "1a1813", alto=1.0)],
            patas=[Moteado(escala=0.2, fuerza=0.8, col=musgo), Moteado(escala=0.06, fuerza=0.4, col=claro, octavas=1),
                   Radios(mul(eje, -0.08), eje, cuerda, 13.0, grieta, claro, 0.7, bandas=(0.2, "4e4d33")),
                   Capa(Elip((0, 0, 0), (0.14, 0.14, 0.14)), base, 0.08, 0.7)],
            cola=[*roca(0.07),
                  Radios((-0.86, 0.04, 0), (-1, 0, 0), (0, 1, 0), 14.0, grieta, claro, 0.6, bandas=(0.15, "4a4a33"))]),
        anclas=dict(cabeza=(0.7, 0.0, 0), cola=(-0.72, 0.03, 0), dorso=(0.1, 0.32, 0),
                    cadera2=(0.46, -0.14, 0.3), lado=(0.1, 0.05, 0.31), cadera=(0.5, -0.2, 0.24),
                    pecho=(0.6, -0.2, 0.24), cabeza_top=(1.0, 0.29, 0)),
        foco=dict(cabeza=(Elip((1.15, 0.1, 0), (0.22, 0.25, 0.35)), 3.0)),
        presupuesto=dict(cabeza=(400, 170), torso=(640, 200), cola=(200, 70)),
    )


def liebre():
    # Liebre europea, según fotos: alzada y esbelta, de pecho alto, lomo
    # arqueado y ANCAS muy potentes; patas largas de pie alargado. Cabeza de
    # perfil convexo y hocico romo, ojos grandes, laterales y ámbar con pupila
    # negra y cerco claro; orejas larguísimas, anchas a media altura, abiertas
    # hacia delante: interior salmón oscuro, franja blanca en el borde interno y
    # punta negra. Pelaje entrecano: pardo leonado con motas negras en el lomo,
    # pecho rojizo y vientre blanco; cola negra por arriba y blanca debajo.
    pardo, lomo_c, leon, blanco = "a3805a", "4a3826", "bd8a58", "f1ebe0"
    gris, negro, salmon = "c4b296", NEGRO, "a8694e"

    # Oreja: base B (lado +Z), eje A (arriba, algo atrás y fuera), normal N (abre
    # hacia delante y fuera), ancho W. La de -Z, reflejada.
    B = (0.595, 0.43, 0.062)
    A = norm((-0.2, 0.93, 0.27))
    N = norm(sub((1.0, 0.0, 0.75), mul(A, dot((1.0, 0.0, 0.75), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.045, -0.04), (-0.068, 0.1), (-0.092, 0.26), (-0.092, 0.4), (-0.074, 0.51), (-0.035, 0.57), (0.035, 0.57),
                    (0.074, 0.51), (0.092, 0.4), (0.092, 0.26), (0.068, 0.1), (0.045, -0.04)]

    def lam_oreja(s, k=1.0, fuera=0.0, lado=0.0, grosor=0.05):
        """Oreja; con `k`, `fuera` y `lado`, regiones de su cara interior."""
        pts = [add(add(B, mul(N, fuera)), add(mul(W, t * k + lado), mul(A, 0.28 + (h - 0.28) * (0.5 + 0.5 * k))))
               for t, h in perfil_oreja]
        return Lamina([(x, y, z * s) for x, y, z in pts], grosor, pardo, suave=0.025)

    punta = add(B, mul(A, 0.58))
    dentro = -1.0 if W[2] > 0 else 1.0             # hacia el borde interno de la oreja
    ojo = (0.72, 0.36, 0.108)
    return dict(
        torso=[Elip((-0.02, 0.1, 0), (0.5, 0.19, 0.165), pardo, rot=(0, 0, -3), suave=0),                 # tronco
               Elip((0.28, 0.03, 0), (0.23, 0.23, 0.17), pardo, suave=0.12),               # pecho
               Elip((-0.3, 0.12, 0), (0.3, 0.26, 0.2), pardo, rot=(0, 0, 14), suave=0.14),  # ancas altas
               *[Elip((-0.34, -0.02, 0.115 * s), (0.23, 0.23, 0.1), pardo, rot=(0, 0, 20), suave=0.07)  # muslos
                 for s in (1, -1)],
               Cono((0.34, 0.08, 0), (0.46, 0.2, 0), 0.16, 0.125, pardo, suave=0.1)],
        cabeza=[Cono((0.4, 0.12, 0), (0.575, 0.31, 0), 0.142, 0.112, pardo, suave=0),      # cuello
                Elip((0.645, 0.355, 0), (0.165, 0.135, 0.124), pardo, rot=(0, 0, -12), suave=0.07),  # cráneo
                Elip((0.69, 0.28, 0), (0.135, 0.105, 0.118), pardo, suave=0.06),            # mejillas
                Elip((0.8, 0.285, 0), (0.115, 0.09, 0.082), pardo, rot=(0, 0, -22), suave=0.05),   # caña convexa
                *[Elip((0.865, 0.24, 0.034 * s), (0.052, 0.054, 0.048), pardo, suave=0.025) for s in (1, -1)],  # belfos
                Elip((0.81, 0.195, 0), (0.06, 0.026, 0.042), pardo, suave=0.03),           # mandíbula
                lam_oreja(1), lam_oreja(-1),
                *ojos(ojo, 0.043, iris="cf8a30", dir=(0.5, 0.08, 1))],
        pata=[*cadena([(0, 0.06, 0), (0.015, -0.18, 0), (-0.03, -0.37, 0), (0.0, -0.46, 0)],
                      [0.095, 0.052, 0.036, 0.034], pardo),
              Elip((0.075, -0.478, 0), (0.125, 0.032, 0.048), pardo, suave=0.04)],
        cola=[*cadena([(-0.58, 0.12, 0), (-0.68, 0.16, 0)], [0.055, 0.065], pardo, suave=0.04),
              Elip((-0.71, 0.17, 0), (0.08, 0.09, 0.075), blanco, rot=(0, 0, 30), suave=0.05)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.16, "7d6142", 0.14, 0.8),
                   Capa(Elip((-0.42, 0.05, 0), (0.2, 0.2, 0.6)), gris, 0.14, 0.5),              # ancas grisáceas
                   Capa(Elip((0.42, 0.0, 0), (0.2, 0.22, 0.6)), leon, 0.1, 0.9),                # pecho rojizo
                   vientre(-0.12, blanco, 0.06),
                   Pelaje(dir=(-1, -0.55, 0), largo=0.12, ancho=0.035, fuerza=0.34),
                   Moteado(escala=0.055, fuerza=1.0, col=lomo_c, octavas=1, region=Plano((0.0, 0.14, 0), (0.1, -1, 0)))],  # motas
            cabeza=[lomo(0.4, "7d6142", 0.08, 0.7),
                    Capa(Elip((0.42, 0.1, 0), (0.16, 0.16, 0.6)), leon, 0.08, 0.8),              # cuello
                    Capa(Plano((0.66, 0.185, 0), (-0.25, 1, 0)), blanco, 0.04),                  # garganta
                    Capa(Elip((0.8, 0.26, 0), (0.09, 0.035, 0.6), rot=(0, 0, -15)), gris, 0.03, 0.75),  # mejilla clara
                    Pelaje(dir=(-1, -0.5, 0), largo=0.1, ancho=0.035, fuerza=0.28, region=Plano((0.84, 0, 0), (1, 0, 0))),
                    Moteado(escala=0.05, fuerza=0.6, col=lomo_c, octavas=1, region=Plano((0, 0.4, 0), (0, -1, 0))),
                    # ojo: cerco claro, sobre todo detrás
                    *[Capa(Elip((ojo[0] - 0.006, ojo[1], ojo[2] * s), (0.066, 0.056, 0.06)), "e6d6ba", 0.018, 0.9) for s in (1, -1)],
                    *borde_ojo(ojo, 0.028, "1e1510", alto=0.9),
                    # hocico: trufa en Y y labio partido
                    Capa(Elip((0.875, 0.235, 0), (0.05, 0.035, 0.06)), blanco, 0.02, 0.75),
                    Capa(Elip((0.918, 0.272, 0), (0.032, 0.02, 0.032)), "3a2a26", 0.01),
                    Capa(Elip((0.915, 0.24, 0), (0.04, 0.034, 0.005)), "3a2a26", 0.008, 0.9),
                    Capa(Elip((0.84, 0.212, 0), (0.05, 0.005, 0.6), rot=(0, 0, 10)), "4a362c", 0.008, 0.8),
                    # oreja: dorso pardo, interior salmón, franja blanca y punta negra
                    *[Capa(lam_oreja(s, k=0.8, fuera=0.024, grosor=0.034), salmon, 0.018, 0.95) for s in (1, -1)],
                    *[Capa(lam_oreja(s, k=0.3, fuera=0.024, lado=0.052 * dentro, grosor=0.034), blanco, 0.016, 0.95) for s in (1, -1)],
                    *[Capa(Elip((punta[0], punta[1], punta[2] * s), (0.1, 0.11, 0.1)), negro, 0.025) for s in (1, -1)]],
            patas=[Capa(Plano((0, -0.15, 0), (0, 1, 0)), leon, 0.14, 0.85),
                   Capa(Plano((-0.03, 0, 0), (1, 0.0, 0)), gris, 0.04, 0.5),
                   Pelaje(dir=(0, -1, 0), largo=0.14, ancho=0.035, fuerza=0.22),
                   *[Capa(Elip((0.185, -0.485, dz), (0.03, 0.03, 0.004)), lomo_c, 0.007, 0.8) for dz in (-0.016, 0.016)]],
            cola=[Capa(Plano((-0.7, 0.215, 0), (0.15, -1, 0)), negro, 0.025, 0.95),
                  Pelaje(dir=(-1, -0.25, 0), largo=0.1, ancho=0.035, fuerza=0.15)]),
        anclas=dict(cabeza=(0.44, 0.16, 0), cola=(-0.58, 0.12, 0), dorso=(0, 0.24, 0),
                    cadera=(0.32, -0.08, 0.12), cadera2=(0.0, -0.08, 0.13), pecho=(0.38, -0.1, 0.13),
                    lado=(0, 0.06, 0.18), cabeza_top=(0.62, 0.46, 0)),
        foco=dict(cabeza=(Elip((0.8, 0.31, 0), (0.15, 0.15, 0.16)), 6.0)),
        presupuesto=dict(cabeza=(400, 190)),
    )


class Pecas:
    """Pecas sueltas de tamaño `tam` y color `col` dentro de `region`."""
    def __init__(self, tam, col, region, cantidad=0.3, fuerza=0.8):
        self.tam, self.col, self.region, self.cantidad, self.fuerza = tam, M.color(col), region, cantidad, fuerza

    def aplicar(self, p, rgb):
        d = self.region.d(p)
        if d > 0:
            return rgb
        n = M.ruido((p[0] + 3.1, p[1], abs(p[2])), self.tam)
        k = max(0.0, min(1.0, (n - 1.0 + self.cantidad) / 0.1)) * min(1.0, -d / 0.03)
        return mezclar(rgb, self.col, self.fuerza * k)


def ajolote():
    # Ajolote leucístico, según fotos: blanco rosado, con cabeza grande, ancha y
    # chata, boca larguísima que sonríe, mentón amarillento y pecas oscuras en
    # la coronilla; ojos pequeños de iris azul. Tres pares de branquias
    # plumosas: tallo lila grueso y flecos frambuesa. Flancos con surcos
    # costales, patas finas y abiertas con cuatro dedos largos, y cola plana de
    # aleta alta, casi transparente, con el núcleo rosado.
    piel, rosa, panza = "f1e1da", "e6b4ac", "faf0ea"
    fleco, tallo, aleta = "cc4468", "b48ac0", "dcd3d9"
    surco, boca, peca = "cf958c", "94525a", "5d5560"

    # Branquia: lámina explícita de borde en flecos, del tallo `b` a `t` (con
    # SDF, seis láminas finas se simplifican mal y el casco las une con velos).
    def branquia(b, t, ancho, s):
        b, t = (b[0], b[1], b[2] * s), (t[0], t[1], t[2] * s)
        u = norm(sub(t, b))
        w = norm(cross((0.0, 0.0, s), u))
        lg = math.dist(b, t)
        lado = [(0.42, 1.0), (0.4, 0.45), (0.86, 1.0), (0.78, 0.42)]
        izq = [add(add(b, mul(u, lg * f)), mul(w, a * ancho)) for f, a in lado]
        der = [add(add(b, mul(u, lg * f)), mul(w, -a * ancho)) for f, a in lado]
        return L([b, *izq, t, *der[::-1]], 0.026, fleco, curva=0.008 * s)

    ejes_br = (((0.54, 0.1, 0.17), (0.4, 0.46, 0.35), 0.085),
               ((0.52, 0.04, 0.21), (0.25, 0.23, 0.46), 0.08),
               ((0.52, -0.03, 0.21), (0.27, -0.03, 0.45), 0.07))
    gills = [branquia(b, t, a, s) for s in (1, -1) for b, t, a in ejes_br]
    pint_br = []
    for s in (1, -1):
        for b, t, a in ejes_br:
            bb, tt = (b[0], b[1], b[2] * s), (t[0], t[1], t[2] * s)
            u = norm(sub(tt, bb))
            w = norm(cross((0.0, 0.0, s), u))
            lg = math.dist(bb, tt)
            for f in (0.24, 0.38, 0.52, 0.66, 0.8):                # barbas en espiga
                c0 = add(bb, mul(u, lg * f))
                for sw in (1, -1):
                    c1 = add(add(c0, mul(u, lg * 0.16)), mul(w, sw * a * 1.1))
                    pint_br.append(Capa(elip_entre(c0, c1, 0.03, 0.009, fleco), "7c1f3c", 0.01, 0.75))
            pint_br.append(Capa(Cono(bb, M.lerp(bb, tt, 0.92), 0.026, 0.008, tallo), tallo, 0.012))

    palma = (0.05, -0.175, 0.2)
    dedos = [add(palma, (lg * math.cos(math.radians(a)), -0.012, lg * math.sin(math.radians(a))))
             for a, lg in ((84, 0.13), (38, 0.15), (-8, 0.15), (-54, 0.12))]
    ojo = (0.835, 0.078, 0.172)
    return dict(
        torso=[Elip((-0.02, 0.0, 0), (0.54, 0.155, 0.18), piel, suave=0),
               Elip((0.28, -0.01, 0), (0.26, 0.15, 0.19), piel, suave=0.14),
               Elip((-0.34, -0.005, 0), (0.26, 0.145, 0.17), piel, suave=0.14),
               Elip((0.0, -0.07, 0), (0.46, 0.1, 0.185), piel, suave=0.12),
               Cono((-0.4, 0.0, 0), (-0.62, 0.01, 0), 0.14, 0.1, piel, suave=0.12)],
        cabeza=[Elip((0.47, 0.0, 0), (0.12, 0.14, 0.18), piel, suave=0),
                Elip((0.68, 0.035, 0), (0.24, 0.142, 0.262), piel, suave=0.1),         # cráneo ancho
                Elip((0.87, 0.005, 0), (0.135, 0.098, 0.2), piel, suave=0.09),         # hocico romo
                Elip((0.74, -0.066, 0), (0.25, 0.072, 0.235), piel, suave=0.05),       # mandíbula
                *[Elip((0.82, 0.07, 0.14 * s), (0.065, 0.055, 0.05), piel, suave=0.05) for s in (1, -1)],  # órbitas
                *gills, *ojos(ojo, 0.032, iris="5d9fd6", dir=(0.55, 0.25, 1))],
        pata=[*cadena([(0, 0.0, 0), (0.01, 0.0, 0.14), (0.04, -0.16, 0.19)], [0.058, 0.044, 0.034], piel),
              Elip(palma, (0.05, 0.026, 0.05), piel, suave=0.03),
              # sin dedos en el casco: el contorno los uniría con una membrana negra
              *[Cono(palma, d, 0.028, 0.015, piel, suave=0.014) for d in dedos if not M.CASCO]],
        cola=[Elip((-0.56, 0.0, 0), (0.26, 0.14, 0.135), piel, suave=0),
              Elip((-0.92, 0.02, 0), (0.36, 0.07, 0.055), piel, suave=0.08),
              Lamina([(-0.36, 0.13, 0), (-0.52, 0.22, 0), (-0.75, 0.275, 0), (-1.0, 0.26, 0), (-1.24, 0.18, 0), (-1.46, 0.05, 0),
                      (-1.28, -0.08, 0), (-1.02, -0.15, 0), (-0.78, -0.15, 0), (-0.6, -0.07, 0)],
                     0.045, aleta, agudos=(5,), borde=0.6, suave=0.04)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.1, "efe6e2", 0.08, 0.7), vientre(-0.08, panza, 0.08),
                   Capa(Elip((0.0, 0.0, 0), (0.5, 0.075, 0.6)), rosa, 0.09, 0.4),
                   *[Capa(Elip((x, -0.015, 0), (0.011, 0.115, 0.6), rot=(0, 0, 6)), surco, 0.022, 0.75)
                     for x in [0.27 - 0.077 * i for i in range(8)]],
                   Capa(Elip((-0.1, 0.17, 0), (0.45, 0.06, 0.014)), surco, 0.02, 0.5),              # surco del lomo
                   Moteado(escala=0.05, fuerza=0.07)],
            cabeza=[vientre(-0.075, "f0d9a6", 0.05),
                    Capa(Elip((0.56, -0.01, 0), (0.1, 0.1, 0.6)), rosa, 0.09, 0.45),                # rubor en la base
                    Pecas(0.036, peca, Plano((0, 0.085, 0), (0.1, -1, 0)), cantidad=0.32, fuerza=0.65),
                    # sonrisa: de lado a lado por delante, subiendo en la comisura
                    Capa(Elip((0.86, -0.05, 0), (0.2, 0.011, 0.6), rot=(0, 0, 4)), boca, 0.012, 0.95),
                    Capa(Elip((0.625, -0.04, 0), (0.055, 0.009, 0.6), rot=(0, 0, -28)), boca, 0.012, 0.85),
                    *[Capa(Elip((1.0, 0.025, 0.05 * s), (0.03, 0.011, 0.012)), boca, 0.01, 0.8) for s in (1, -1)],  # narinas
                    *[Capa(Elip((ojo[0], ojo[1], ojo[2] * s), (0.052, 0.048, 0.05)), "d9a7b0", 0.014, 0.8) for s in (1, -1)],
                    *borde_ojo(ojo, 0.024, "4a4658", alto=0.8, fuerza=0.5),
                    *pint_br],
            patas=[Capa(Elip((0.02, -0.04, 0.15), (0.08, 0.06, 0.08)), rosa, 0.06, 0.35),
                   *[Capa(Elip(d, (0.05, 0.04, 0.05)), "c3aed2", 0.06, 0.8) for d in dedos]],
            cola=[Capa(Plano((0, 0.1, 0), (0, -1, 0)), aleta, 0.05), Capa(Plano((0, -0.065, 0), (0, 1, 0)), aleta, 0.05),
                  Capa(Plano((-1.2, 0, 0), (1, 0, 0)), aleta, 0.12),
                  Capa(Elip((-0.85, 0.02, 0), (0.36, 0.035, 0.3)), rosa, 0.04, 0.75),
                  *[Capa(Elip((x, 0.17 - 0.05 * max(0, -x - 0.9), 0), (0.007, 0.1, 0.3), rot=(0, 0, 25)), "aeb0c2", 0.02, 0.5)
                    for x in (-0.62, -0.74, -0.86, -0.98, -1.1)]]),
        anclas=dict(cabeza=(0.45, 0.0, 0), cola=(-0.48, 0.0, 0), dorso=(0.0, 0.15, 0),
                    cadera=(0.3, -0.05, 0.15), cadera2=(-0.02, -0.05, 0.16), pecho=(0.38, -0.1, 0.15),
                    lado=(0.0, 0.03, 0.18), cabeza_top=(0.68, 0.17, 0)),
        extra_modo="dorso",
        foco=dict(cabeza=(Elip((0.86, 0.02, 0), (0.16, 0.13, 0.22)), 3.0)),
        presupuesto=dict(cabeza=(440, 180)),
    )


def nutria():
    # Nutria, según foto: cuerpo largo y macizo de lomo redondo, cuello grueso y
    # ERGUIDO, del ancho de la cabeza; cabeza ancha y aplanada de hocico corto y
    # romo, con almohadillas de bigotes abultadas, trufa negra grande, ojos
    # redondos y orejas diminutas a los lados. Patas robustas de pies anchos con
    # uñas; cola gruesa en la base. Color: pardo grisáceo de pelo MOJADO (vetas
    # claras), más oscuro en patas y cola; hocico, mejillas y garganta crema.
    # Sin bigotes: tan finos, en la PSP parpadean.
    pardo, lomo_c, plata = "6f5a49", "4a3729", "a89683"
    crema, trufa, oscuro, una = "dccbb2", "1d1817", "3d2b1f", "b5764a"
    ojo = (0.79, 0.452, 0.095)
    dedos = [Cono((0.08, -0.268, 0.02 + dz * 0.7), (0.175 - abs(dz) * 0.5, -0.28, 0.02 + dz * 1.4), 0.026, 0.016,
                  pardo, suave=0.02) for dz in (-0.05, 0.0, 0.05)]
    return dict(
        torso=[Elip((-0.05, 0.03, 0), (0.52, 0.185, 0.185), pardo, suave=0),
               Elip((0.28, 0.02, 0), (0.25, 0.2, 0.19), pardo, suave=0.14),           # pecho
               Elip((-0.34, 0.05, 0), (0.28, 0.225, 0.21), pardo, suave=0.14),        # grupa redonda
               *[Elip((-0.38, -0.07, 0.11 * s), (0.17, 0.14, 0.1), pardo, suave=0.08) for s in (1, -1)],  # muslos
               Cono((0.34, 0.06, 0), (0.46, 0.17, 0), 0.18, 0.15, pardo, suave=0.12)],
        cabeza=[Cono((0.4, 0.1, 0), (0.62, 0.35, 0), 0.172, 0.138, pardo, suave=0),   # cuello erguido
                Elip((0.69, 0.415, 0), (0.15, 0.112, 0.15), pardo, suave=0.08),       # cráneo ancho
                *[Elip((0.74, 0.365, 0.078 * s), (0.085, 0.078, 0.078), pardo, suave=0.05) for s in (1, -1)],  # mejillas
                Elip((0.83, 0.39, 0), (0.07, 0.056, 0.085), pardo, suave=0.05),       # hocico romo
                *[Elip((0.86, 0.365, 0.042 * s), (0.052, 0.045, 0.05), pardo, suave=0.025) for s in (1, -1)],  # almohadillas
                Elip((0.82, 0.31, 0), (0.07, 0.032, 0.06), pardo, suave=0.03),        # barbilla
                Elip((0.903, 0.418, 0), (0.025, 0.027, 0.04), trufa, suave=0.012),    # trufa
                *[Elip((0.61, 0.46, 0.138 * s), (0.036, 0.042, 0.036), pardo, suave=0.03)
                  for s in (1, -1)],                                                  # orejas
                *ojos(ojo, 0.024, iris="2a1a12", dir=(0.75, 0.2, 1))],
        pata=[*cadena([(0, 0.05, 0), (-0.015, -0.13, 0.01), (0.005, -0.24, 0.02)], [0.095, 0.068, 0.05], pardo),
              Elip((0.055, -0.265, 0.02), (0.085, 0.026, 0.066), pardo, suave=0.04), *dedos],
        cola=[*cadena([(-0.52, 0.02, 0), (-0.74, -0.03, 0), (-0.95, -0.1, 0), (-1.13, -0.16, 0), (-1.27, -0.19, 0)],
                      [0.135, 0.1, 0.075, 0.05, 0.022], pardo, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.1, lomo_c, 0.14, 0.75), vientre(-0.1, plata, 0.1),
                   Capa(Elip((0.5, -0.02, 0), (0.12, 0.2, 0.6)), crema, 0.1, 0.65),             # pecho
                   Moteado(escala=0.12, fuerza=0.45, col=plata),
                   Pelaje(dir=(-1, -0.7, 0), largo=0.17, ancho=0.035, fuerza=0.42)],
            cabeza=[Capa(Elip((0.45, 0.36, 0), (0.17, 0.16, 0.6)), lomo_c, 0.1, 0.7),            # nuca
                    Moteado(escala=0.1, fuerza=0.4, col=plata),
                    Capa(Elip((0.66, 0.2, 0), (0.12, 0.14, 0.6), rot=(0, 0, -40)), crema, 0.07, 0.9),  # garganta
                    Capa(Elip((0.8, 0.34, 0), (0.13, 0.062, 0.6)), crema, 0.03, 0.95),           # mejillas y labio
                    Capa(Elip((0.8, 0.49, 0.06), (0.045, 0.014, 0.04)), plata, 0.018, 0.7),      # cejas
                    Capa(Elip((0.8, 0.49, -0.06), (0.045, 0.014, 0.04)), plata, 0.018, 0.7),
                    Pelaje(dir=(-0.8, -1, 0), largo=0.15, ancho=0.035, fuerza=0.36, region=Plano((0.74, 0, 0), (1, 0, 0))),
                    *[Capa(Elip((0.618, 0.463, 0.168 * s), (0.02, 0.024, 0.018)), oscuro, 0.012, 0.8) for s in (1, -1)],
                    *borde_ojo(ojo, 0.021, "1f1511"),
                    # trufa, surco y boca en «w», puntos de los bigotes
                    Capa(Elip((0.91, 0.419, 0), (0.034, 0.033, 0.047)), trufa, 0.008),
                    Capa(Elip((0.91, 0.37, 0), (0.04, 0.03, 0.005)), trufa, 0.008, 0.8),
                    Capa(Elip((0.86, 0.328, 0), (0.075, 0.007, 0.6), rot=(0, 0, 6)), oscuro, 0.009, 0.85),
                    *[Capa(Elip((0.87 - i * 0.025, 0.37 + (i % 2) * 0.016, 0), (0.005, 0.005, 0.6)), oscuro, 0.007, 0.6)
                      for i in range(3)]],
            patas=[Capa(Plano((0, -0.1, 0), (0, 1, 0)), oscuro, 0.16, 0.9),
                   # alto de la cadera (oculto): comparte carta con el empeine
                   Capa(Elip((0.1, 0.12, 0), (0.09, 0.11, 0.2)), oscuro, 0.02),
                   Pelaje(dir=(0, -1, 0), largo=0.13, ancho=0.035, fuerza=0.3),
                   Capa(Elip((0.185, -0.285, 0.02), (0.028, 0.03, 0.12)), una, 0.01)],            # uñas
            cola=[lomo(0.0, oscuro, 0.14, 0.75), Moteado(escala=0.1, fuerza=0.25, col=plata),
                  Pelaje(dir=(-1, -0.3, 0), largo=0.2, ancho=0.037, fuerza=0.38)]),
        anclas=dict(cabeza=(0.43, 0.14, 0), cola=(-0.56, 0.02, 0), dorso=(-0.05, 0.22, 0),
                    cadera=(0.3, -0.09, 0.13), cadera2=(-0.05, -0.09, 0.13), pecho=(0.4, -0.12, 0.14),
                    lado=(0.0, 0.04, 0.18), cabeza_top=(0.68, 0.52, 0)),
        extra_modo="dorso",
        foco=dict(cabeza=(Elip((0.75, 0.42, 0), (0.22, 0.15, 0.2)), 7.0)),
        presupuesto=dict(cabeza=(400, 220)),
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


def section_radius(ps, punto, slab=0.03, alcance=0.3):
    """Radio de la sección de una pieza en `punto`: corta en X y en Y y se queda
    con el corte más pequeño (un cuello vertical se corta en Y). Solo cuenta lo
    que queda a menos de `alcance` del punto, para no medir capuchas o alas."""
    mejor = None
    for k in (0, 1):
        o = 1 - k
        sec = [p for p in ps if abs(p[k] - punto[k]) < slab
               and math.hypot(p[o] - punto[o], p[2] - punto[2]) < alcance]
        if not sec:
            continue
        r = max((max(p[o] for p in sec) - min(p[o] for p in sec)) / 2, max(abs(p[2]) for p in sec))
        mejor = r if mejor is None else min(mejor, r)
    return mejor or 0.0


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
    else:
        # un extra de par va dos veces: su tope es por lado
        par = nombre == "extra" and spec.get("extra_modo", "").endswith("+par")
        p = spec.get("presupuesto", {}).get(nombre, 100 if par else PRESUPUESTO[nombre])
        if isinstance(p, tuple):               # (malla, casco): rasgos finos en la silueta
            return p
    return p, int(p * FRACCION_CASCO)


def girar_ala(v, abre, atras):
    """Gira un vector del ala +Z en torno al hombro: `atras` grados hacia la
    cola (en su plano) y `abre` grados hacia el costado."""
    ca, sa = math.cos(math.radians(atras)), math.sin(math.radians(atras))
    cb, sb = math.cos(math.radians(abre)), math.sin(math.radians(abre))
    x, y, z = v[0] * ca - v[1] * sa, v[0] * sa + v[1] * ca, v[2]
    return (x, y * cb - z * sb, y * sb + z * cb)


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

    # Radios de la junta torso-cabeza, para encoger cabezas ajenas (montaje.c).
    cuello = section_radius(locales[PARTES.index("torso")]["ps"], mul(a["cabeza"], esc))
    base_cabeza = section_radius(locales[PARTES.index("cabeza")]["ps"], (0.0, 0.0, 0.0))

    # 5) Atlas: UV por vértice (duplicando en bordes de carta) y textura pintada.
    tw = th = 1 << TEX_LOG2
    piezas, img = M.texturizar(locales, tw)
    paleta, indices = M.cuantizar(img, 256)

    # Las alas se mallan y pintan erguidas (en diagonal, la rejilla las
    # escalona) y se giran aquí, ya con sus UV.
    if "giro_extra" in spec:
        giro = spec["giro_extra"]
        ps, ns, cs, uvs, ts = piezas["extra"]
        piezas["extra"] = ([girar_ala(p, *giro) for p in ps], [girar_ala(n, *giro) for n in ns], cs, uvs, ts)
        cascos["extra"] = ([girar_ala(p, *giro) for p in cascos["extra"][0]], cascos["extra"][1])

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
           + ANCHORS.pack(*anclas_norm) + SECCIONES.pack(*secs) + b"".join(partes)
           + NECK.pack(cuello, base_cabeza, 0.0, 0.0))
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
        for aux in (ave, vientre, lomo, borde_ojo, garras_rapaz, Barras, Placas, Radios, Pecas, girar_ala):          # plantillas compartidas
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
