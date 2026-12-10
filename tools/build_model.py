#!/usr/bin/env python3
"""build_model.py — Genera los modelos POR PARTES del bestiario (formato WGM3).

Cada animal se describe por ranuras (torso, cabeza, pata, cola, extra) con los
elementos de tools/modelado.py:
  - formas SDF (Elip, Cono, Caja) que se funden y se mallan juntas (orgánico),
  - mallas explícitas (tubo, L, E, C, B, ojos) para patas, colas, aletas, ojos...
  - capas de pintura (Capa sobre regiones 3D) por pieza,
más los anclajes del torso donde se enganchan las demás piezas.

- Los animales de MODELOS (abajo) están modelados a mano.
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
from modelado import (E, C, B, L, tubo, ojos, Elip, Cono, Caja, Lamina, cadena, elip_entre, Capa, Plano, Moteado,  # noqa: E402,F401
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


def orca():
    # Orca (macho). Largo total ≈ 3,1 u: robusta, altura máx. ≈ 0,23 del largo
    # a ~1/3 del morro; cabeza roma y cónica sin pico; dorsal alta y erguida;
    # pectorales grandes en pala, redondeadas; pedúnculo alto con quilla;
    # caudal ≈ 1/4 del largo. Color: negro con mancha ocular blanca tras el
    # ojo, mentón y garganta blancos, banda ventral que se abre en la mancha
    # del flanco (sube hacia atrás) y "silla" gris tras la dorsal.
    negro, blanco, gris = "202127", "eceef0", "70747e"

    def lamina_aleta(raiz, eje, cuerda, perfil):
        """Contorno de aleta: `perfil` = [(s, t)] con s a lo largo de `eje` y t
        a lo largo de `cuerda` (ambos vectores unitarios), desde `raiz`."""
        return [add(raiz, add(mul(eje, s), mul(cuerda, t))) for s, t in perfil]

    def patron():
        """Manchas blancas y silla gris. Las mismas capas en torso, cabeza y
        cola para que el dibujo continúe sin corte en las juntas."""
        return [# mentón y garganta, hasta la línea de la boca
                Capa(Elip((1.36, -0.26, 0), (0.56, 0.215, 0.8), rot=(0, 0, 3)), blanco, 0.025),
                # banda ventral estrecha entre las pectorales
                Capa(Elip((0.35, -0.47, 0), (0.75, 0.15, 0.8)), blanco, 0.03),
                # mancha del flanco: sale del vientre y sube hacia atrás en punta
                Capa(Elip((-0.38, -0.15, 0), (0.44, 0.14, 0.8), rot=(0, 0, -20)), blanco, 0.03),
                Capa(Elip((-0.62, -0.03, 0), (0.2, 0.06, 0.8), rot=(0, 0, -28)), blanco, 0.03),
                Capa(Elip((-0.12, -0.3, 0), (0.3, 0.1, 0.8)), blanco, 0.03),
                # mancha ocular: óvalo alargado sobre y tras el ojo
                Capa(Elip((0.98, 0.085, 0), (0.15, 0.048, 0.8), rot=(0, 0, -8)), blanco, 0.02),
                # silla gris difusa tras la dorsal
                Capa(Elip((-0.28, 0.37, 0), (0.34, 0.1, 0.8), rot=(0, 0, -6)), gris, 0.1, 0.55),
                Moteado(escala=0.1, fuerza=0.04)]

    # pectoral en pala: hacia atrás, abajo y fuera, ancha y de punta redonda
    eje = norm((-0.35, -0.55, 0.76))
    cuerda = norm(sub((1.0, 0.0, 0.0), mul(eje, dot((1.0, 0.0, 0.0), eje))))
    pectoral = lamina_aleta((0, 0, 0), eje, cuerda,
                            [(-0.03, 0.11), (0.12, 0.14), (0.27, 0.135), (0.39, 0.1), (0.46, 0.03),
                             (0.46, -0.05), (0.38, -0.1), (0.24, -0.12), (0.1, -0.12), (-0.03, -0.1)])
    return dict(
        # masas: tronco robusto (máx. a ~1/3 del morro), frente que se afina
        # hacia la cabeza, lomo trasero, vientre y pedúnculo alto
        torso=[Elip((0.2, 0.0, 0), (0.68, 0.36, 0.32), negro, suave=0),
               Elip((0.6, -0.01, 0), (0.5, 0.31, 0.315), negro, suave=0.2),
               Elip((-0.3, 0.05, 0), (0.62, 0.27, 0.215), negro, suave=0.25),
               Elip((0.2, -0.08, 0), (0.5, 0.29, 0.28), negro, suave=0.15),
               Elip((-0.76, 0.05, 0), (0.42, 0.19, 0.11), negro, suave=0.15),
               # dorsal alta y casi recta (macho), de base ancha
               Lamina([(0.38, 0.27, 0), (0.27, 0.48, 0), (0.15, 0.72, 0), (0.05, 0.94, 0),
                       (-0.03, 1.05, 0), (-0.09, 0.9, 0), (-0.13, 0.66, 0), (-0.18, 0.44, 0),
                       (-0.25, 0.27, 0)], 0.08, negro, agudos=(4,), suave=0.04)],
        # cabeza roma: cono que continúa el tronco + frente + mandíbula + morro
        cabeza=[Cono((0.74, -0.01, 0), (1.24, -0.02, 0), 0.31, 0.17, negro, suave=0),
                Elip((1.14, 0.05, 0), (0.3, 0.19, 0.2), negro, suave=0.12),
                Elip((1.18, -0.1, 0), (0.33, 0.13, 0.18), negro, suave=0.1),
                Elip((1.38, -0.04, 0), (0.17, 0.12, 0.13), negro, suave=0.1),
                *ojos((1.12, 0.0, 0.228), 0.022, iris="2a1e1a", dir=(0.3, 0.05, 1))],
        pata=[Lamina(pectoral, 0.06, negro, curva=0.015)],
        # pedúnculo alto y comprimido de lado, con quilla ventral + caudal
        cola=[elip_entre((-0.55, 0.05, 0), (-1.25, 0.06, 0), 0.12, 0.2, negro, suave=0),
              elip_entre((-1.0, 0.06, 0), (-1.42, 0.065, 0), 0.06, 0.1, negro, suave=0.08),
              Elip((-1.08, 0.0, 0), (0.26, 0.1, 0.045), negro, suave=0.08),
              Lamina([(-1.28, 0.065, 0), (-1.4, 0.065, 0.17), (-1.54, 0.065, 0.33), (-1.72, 0.065, 0.45),
                      (-1.69, 0.065, 0.31), (-1.64, 0.065, 0.14), (-1.69, 0.065, 0),
                      (-1.64, 0.065, -0.14), (-1.69, 0.065, -0.31), (-1.72, 0.065, -0.45),
                      (-1.54, 0.065, -0.33), (-1.4, 0.065, -0.17)],
                     0.05, negro, agudos=(3, 6, 9), curva=0.01, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=patron(),
            cabeza=patron(),
            cola=[*patron(),
                  # envés de la caudal blanco con el borde negro
                  Capa(Elip((-1.6, 0.03, 0), (0.12, 0.028, 0.36)), blanco, 0.03)]),
        anclas=dict(cabeza=(0.8, 0.0, 0), cola=(-0.86, 0.05, 0), dorso=(0.08, 0.36, 0),
                    cadera2=(0.6, -0.2, 0.25), lado=(0.1, 0.05, 0.33), cadera=(0.55, -0.24, 0.22),
                    pecho=(0.62, -0.24, 0.22), cabeza_top=(1.0, 0.27, 0)),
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

    g = dict(P=P, eje=eje, dorsal=dorsal, A=A, W=W, span=span, nrm=nrm, e=e, mano=mano,
             C2=C2, u=u, lc=lc, ojo=ojo, culmen=culmen)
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
        extra_modo="lado+par",
    )


def aguila():
    # Águila real: pardo oscuro casi uniforme, nuca y coronilla doradas, barra
    # clara en las cobertoras, remeras y primarias más oscuras, calzas leonadas
    # hasta los dedos, cola larga con bandas grises tenues y banda terminal oscura.
    oro, leonado, oscuro, gris = "b08448", "8a6844", "34241a", "6e665c"

    def marcas(g):
        P, eje, W, C2, lc = g["P"], g["eje"], g["W"], g["C2"], g["lc"]
        rx = 90 - math.degrees(g["e"])
        return dict(
            torso=[Capa(Plano(eje(0, 0.18), (0, -1, 0)), oscuro, 0.12, 0.45),          # lomo
                   Capa(Elip(eje(0.4, 0.15), (0.14, 0.14, 0.4)), oro, 0.1, 0.55),       # nuca baja
                   # bordes leonados de escapulares y hombros
                   Moteado(escala=0.035, fuerza=0.35, col=leonado,
                           region=Elip(eje(0.05, 0.2), (0.34, 0.12, 0.6), rot=(0, 0, g["A"])))],
            cabeza=[Capa(Elip(P(0.4, 0.58), (0.13, 0.08, 0.3), rot=(0, 0, 30)), oro, 0.05),         # coronilla
                    Capa(Elip(P(0.33, 0.45), (0.09, 0.12, 0.3), rot=(0, 0, 35)), oro, 0.06, 0.8),    # nuca
                    Capa(Elip(P(0.6, 0.49), (0.07, 0.07, 0.3)), oscuro, 0.05, 0.45),                 # cara
                    Capa(Elip(P(0.6, 0.57), (0.07, 0.025, 0.3), rot=(0, 0, -14)), oscuro, 0.03, 0.7)],
            patas=[Capa(Elip(P(0.035, -0.28), (0.09, 0.12, 0.09)), aclarar(leonado, 0.12), 0.08, 0.6)],  # tarso
            cola=[*[Capa(Elip(C2(l * lc, 0), (0.025, 0.3, 0.4), rot=(0, 0, 28)), gris, 0.03, 0.45)
                    for l in (0.25, 0.42, 0.59)],
                  Capa(Plano(C2(0.8 * lc, 0), mul(g["u"], -1)), oscuro, 0.06, 0.9)],                # banda terminal
            extra=[Capa(Elip(W(0.0, 0.42), (0.055, 0.25, 0.1), rot=(rx, 0, 0)), leonado, 0.06, 0.55),  # barra
                   *[Capa(Elip(W(-0.34, b), (0.16, 0.012, 0.1), rot=(rx, 0, 0)), gris, 0.02, 0.35)
                     for b in (0.2, 0.3, 0.4, 0.5)]])

    return ave("4a3322", "523826", "4a3322", "5e626c", "e0b440", "4c3626", "221912",
               garras="18181a", iris="9a6424", ala="ancha", calza="7a5a3a", tarso_plumado=True,
               remeras="2e2219", marcas=marcas)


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
            extra=[*[Capa(Elip(W(-0.12, b), (0.5, 0.011, 0.1), rot=(rx, 0, 0)), barra, 0.015, 0.4)
                     for b in (0.18, 0.26, 0.34, 0.42, 0.5, 0.58, 0.66, 0.74, 0.82, 0.9)]])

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
            torso=[*contrasombra(), Moteado(escala=0.05, fuerza=0.1)],
            cabeza=[*contrasombra(),
                    # el hocico pasa del pelo a la piel rosada
                    Capa(Elip((1.07, -0.058, 0), (0.09, 0.07, 0.08)), rosa, 0.04),
                    Capa(Elip((1.125, -0.06, 0), (0.012, 0.012, 0.035)), rosa_osc, 0.012),   # narinas
                    Capa(Elip((0.92, -0.1, 0), (0.12, 0.008, 0.6), rot=(0, 0, 8)), "1e1a1e", 0.01, 0.7),
                    Moteado(escala=0.05, fuerza=0.1)],
            patas=[Capa(Plano(pm(0.15, 0.0), mul(u, -1)), una, 0.03),                  # uñas claras
                   # surcos entre los dedos (atraviesan la palma de lado a lado)
                   *[Capa(elip_entre(pm(0.1, b), pm(0.26, b), 0.07, 0.008, rosa_osc), rosa_osc, 0.012, 0.85)
                     for b in (-0.095, -0.028, 0.043, 0.11)],
                   Capa(Plano(pm(-0.1, 0.0), u), piel, 0.04),                         # pelo de la muñeca
                   Moteado(escala=0.04, fuerza=0.08)],
            cola=[Capa(Elip((-0.87, 0.2, 0), (0.05, 0.05, 0.06)), aclarar(piel, 0.2), 0.04, 0.5),
                  Moteado(escala=0.05, fuerza=0.1)]),
        anclas=dict(cabeza=(0.6, -0.035, 0), cola=(-0.64, 0.07, 0), dorso=(-0.1, 0.32, 0),
                    pecho=(0.46, -0.14, 0.24), cadera=(0.45, -0.2, 0.2), cadera2=(-0.1, -0.2, 0.2),
                    lado=(-0.05, 0.04, 0.32), cabeza_top=(0.72, 0.13, 0)),
    )


def rata_topo():
    # Rata topo desnuda: cilindro largo y bajo (alto ≈ 0,3 del largo) de piel
    # suelta y arrugada, sin cuello: cabeza ancha y algo chata del mismo
    # ancho que el cuerpo, hocico romo con labios que cierran DETRÁS de los
    # incisivos (enormes, amarillentos: los de abajo más largos, hacia
    # delante y arriba). Ojos diminutos, sin orejas externas. Patas cortas y
    # abiertas, cola fina que se afina (≈ 1/3 del cuerpo). Piel rosada con
    # el lomo algo grisáceo, vientre más rosado y moteado irregular.
    piel, lomo_c, panza = "e0a99f", "c99a90", "eeb3a8"
    pliegue, brillo, labio = "b07c76", "f2c4ba", "c98a84"
    diente, encia = "f2e4b4", "7a4a48"

    # pliegues de la piel: irregulares (separación, inclinación y fuerza
    # variables), oscuros con un filo claro delante para dar relieve
    pliegues_t = []
    for x, inc, f in ((0.62, 3, 0.8), (0.54, -6, 0.7), (0.43, 4, 0.5), (0.33, -3, 0.65), (0.22, 7, 0.45),
                      (0.12, -5, 0.6), (0.0, 3, 0.5), (-0.12, -7, 0.55), (-0.25, 5, 0.45),
                      (-0.37, -4, 0.5), (-0.5, 6, 0.4)):
        pliegues_t += [Capa(Elip((x, -0.07, 0), (0.012, 0.21, 0.6), rot=(0, 0, inc)), pliegue, 0.025, f),
                       Capa(Elip((x + 0.028, -0.07, 0), (0.01, 0.19, 0.6), rot=(0, 0, inc)), brillo, 0.025,
                            f * 0.45)]
    # incisivos: cada par en una forma (arriba cortos hacia abajo, abajo largos
    # hacia delante y arriba); el color va pintado encima porque el color de
    # forma se mezcla con la piel vecina; la raya entre los dos dientes, pintada
    ejes = (((1.07, -0.1, 0), (1.115, -0.205, 0), 0.04, 0.026), ((1.0, -0.25, 0), (1.16, -0.19, 0), 0.036, 0.024))
    dientes = [elip_entre(a, b, an, al, diente, suave=0.012) for a, b, an, al in ejes]
    dientes_r = [elip_entre(a, b, an + 0.01, al + 0.01, diente) for a, b, an, al in ejes]
    return dict(
        torso=[Elip((-0.04, 0.0, 0), (0.7, 0.26, 0.29), piel, suave=0),
               Elip((0.3, -0.01, 0), (0.34, 0.25, 0.29), piel, suave=0.15),      # hombros
               Elip((-0.42, -0.01, 0), (0.33, 0.25, 0.29), piel, suave=0.15),    # ancas
               Cono((0.45, -0.025, 0), (0.78, -0.025, 0), 0.24, 0.18, piel, suave=0.1),   # cuello corto y grueso
               # piel suelta que cuelga bajo el vientre en rollos
               *[Elip((x, -0.17, 0), (0.1, 0.08, 0.25), piel, suave=0.1) for x in (0.3, 0.08, -0.15, -0.38)]],
        # cabeza ancha y chata (tan ancha como el cuello): su base sigue la sección del torso
        cabeza=[Elip((0.78, -0.02, 0), (0.26, 0.18, 0.205), piel, suave=0),
                Elip((0.86, -0.02, 0), (0.18, 0.14, 0.19), piel, suave=0.1),         # cráneo chato
                Elip((0.83, -0.08, 0), (0.17, 0.11, 0.215), piel, suave=0.1),       # mejillas/maseteros
                Elip((0.98, -0.07, 0), (0.1, 0.085, 0.15), piel, suave=0.08),       # hocico ancho y chato
                Elip((1.03, -0.105, 0), (0.05, 0.05, 0.1), labio, suave=0.05),      # almohadillas del labio
                Elip((0.96, -0.155, 0), (0.06, 0.04, 0.085), labio, suave=0.05),    # labio inferior
                *dientes,
                *ojos((0.93, 0.07, 0.166), 0.011, iris="1a1a1e", dir=(0.3, 0.2, 1))],
        pata=[*cadena([(0, 0, 0), (0.01, -0.08, 0.04), (0.02, -0.14, 0.05)], [0.055, 0.044, 0.035], piel),
              Elip((0.05, -0.16, 0.055), (0.075, 0.02, 0.05), piel, suave=0.04)],
        cola=[*cadena([(-0.66, 0.0, 0), (-0.84, -0.01, 0), (-1.0, -0.04, 0), (-1.12, -0.08, 0)],
                      [0.045, 0.033, 0.022, 0.014], piel, suave=0.04)],
        extra=[],
        pintura=dict(
            torso=[vientre(-0.14, panza, 0.12), lomo(0.14, lomo_c, 0.14, 0.7), *pliegues_t,
                   Moteado(escala=0.07, fuerza=0.12, col="b88a82"), Moteado(escala=0.03, fuerza=0.06)],
            cabeza=[vientre(-0.1, panza, 0.1), lomo(0.14, lomo_c, 0.12, 0.7),
                    Capa(Elip((0.62, -0.02, 0), (0.016, 0.24, 0.6), rot=(0, 0, -4)), pliegue, 0.03, 0.7),
                    Capa(Elip((0.66, -0.02, 0), (0.012, 0.22, 0.6)), brillo, 0.03, 0.35),
                    Capa(Elip((0.74, -0.12, 0), (0.1, 0.012, 0.6), rot=(0, 0, 20)), pliegue, 0.025, 0.5),
                    # narinas y comisura de la boca
                    Capa(Elip((1.078, -0.05, 0.032), (0.008, 0.007, 0.01)), encia, 0.008, 0.3),
                    Capa(Elip((1.078, -0.05, -0.032), (0.008, 0.007, 0.01)), encia, 0.008, 0.3),
                    Capa(Elip((0.95, -0.13, 0), (0.07, 0.008, 0.6), rot=(0, 0, -10)), encia, 0.012, 0.6),
                    # color de los incisivos, raya entre los dos de cada par y boca entre ambos pares
                    *[Capa(d, diente, 0.012) for d in dientes_r],
                    Capa(Elip((1.09, -0.18, 0), (0.1, 0.1, 0.004)), "8a6a38", 0.006, 0.8),
                    Capa(Elip((1.1, -0.2, 0), (0.045, 0.007, 0.06), rot=(0, 0, 20)), "8a6a38", 0.01, 0.7),
                    Moteado(escala=0.07, fuerza=0.1, col="b88a82"), Moteado(escala=0.03, fuerza=0.05)],
            patas=[Capa(Elip((0.1, -0.16, 0.055), (0.03, 0.03, 0.06)), brillo, 0.02, 0.8),
                   Moteado(escala=0.04, fuerza=0.08)],
            cola=[lomo(0.0, lomo_c, 0.08, 0.5), Moteado(escala=0.04, fuerza=0.08)]),
        anclas=dict(cabeza=(0.6, 0.0, 0), cola=(-0.7, 0.0, 0), dorso=(0, 0.27, 0),
                    cadera=(0.45, -0.17, 0.2), cadera2=(0.0, -0.17, 0.2), pecho=(0.5, -0.15, 0.2),
                    lado=(0, 0.04, 0.28), cabeza_top=(0.82, 0.19, 0)),
        extra_modo="dorso",
    )


def oso_polar():
    # Proporciones (torso ≈ 1,9 de largo): cuerpo largo y profundo (alto ≈ 0,4
    # del largo), sin giba en la cruz y con las ANCAS algo más altas que los
    # HOMBROS; cuello largo que baja hacia delante; cabeza pequeña y alargada
    # (≈ 1/4 del torso) con perfil recto ("nariz romana"), orejas pequeñas y
    # redondas; patas gruesas en columna con pies anchos y peludos.
    # Color: blanco crema que amarillea por debajo (vientre, patas, ancas),
    # lomo algo más blanco; nariz, labios y uñas negros; moteado de pelaje.
    crema, blanco, amarillo, sucio = "ece6d2", "f6f3ea", "d9cca6", "c4b892"
    negro, una = NEGRO, "3a332c"
    torso = [Elip((0, 0.0, 0), (0.8, 0.32, 0.34), crema, suave=0),                   # tronco
             Elip((0.46, -0.03, 0), (0.4, 0.34, 0.33), crema, suave=0.16),            # pecho hondo
             Elip((0.48, 0.1, 0), (0.3, 0.22, 0.3), crema, suave=0.14),               # cruz (baja)
             Elip((-0.5, 0.1, 0), (0.42, 0.33, 0.35), crema, rot=(0, 0, -6), suave=0.16),  # ancas (altas)
             Elip((0.0, -0.17, 0), (0.55, 0.22, 0.3), crema, suave=0.16),             # vientre que cuelga
             *[Elip((0.48, -0.06, 0.2 * s), (0.26, 0.26, 0.14), crema, suave=0.12)    # escápulas
               for s in (1, -1)],
             *[Elip((-0.55, -0.08, 0.2 * s), (0.3, 0.27, 0.15), crema, suave=0.12)    # muslos
               for s in (1, -1)]]
    return dict(
        torso=torso,
        # cabeza: cuello largo que nace dentro del pecho + cráneo plano + hocico
        # largo y recto + mandíbula; nariz SDF negra; orejas pequeñas SDF.
        cabeza=[Cono((0.6, 0.08, 0), (0.97, 0.05, 0), 0.25, 0.18, crema, suave=0),
                Elip((1.06, 0.07, 0), (0.18, 0.14, 0.14), crema, suave=0.1),          # cráneo plano
                Cono((1.12, 0.06, 0), (1.38, -0.005, 0), 0.11, 0.068, crema, suave=0.08),  # hocico recto
                Elip((1.15, -0.03, 0), (0.17, 0.08, 0.11), crema, suave=0.07),        # mejillas y mandíbula
                Elip((1.4, 0.0, 0), (0.04, 0.038, 0.05), negro, suave=0.025),         # trufa
                *[Elip((0.99, 0.19, 0.1 * s), (0.045, 0.06, 0.045), crema, rot=(0, 0, 10), suave=0.04)
                  for s in (1, -1)],                                                    # orejas
                *ojos((1.19, 0.11, 0.112), 0.019, iris="2a1a1a", dir=(0.35, 0.15, 1))],
        # pata en columna: brazo grueso, muñeca, pie ancho y plano hacia delante
        pata=[*cadena([(0, -0.06, 0), (0.0, -0.32, 0), (0.03, -0.54, 0)], [0.16, 0.135, 0.12], crema),
              Elip((0.08, -0.585, 0), (0.17, 0.075, 0.14), crema, suave=0.1)],
        cola=[*cadena([(-0.84, 0.2, 0), (-0.93, 0.15, 0), (-0.97, 0.08, 0)], [0.06, 0.05, 0.03], crema)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.2, blanco, 0.2, 0.7), vientre(-0.2, amarillo, 0.18),
                   Capa(Elip((-0.6, -0.1, 0), (0.3, 0.3, 0.6)), amarillo, 0.15, 0.5),
                   Moteado(escala=0.09, fuerza=0.07)],
            cabeza=[lomo(0.2, blanco, 0.2, 0.7), vientre(-0.08, amarillo, 0.12),
                    Capa(Elip((0.99, 0.23, 0), (0.06, 0.035, 0.3)), sucio, 0.03, 0.6),  # bordes de oreja
                    Capa(Elip((1.3, -0.04, 0), (0.12, 0.011, 0.6), rot=(0, 0, 10)), negro, 0.012, 0.85),  # labio
                    Capa(Elip((1.35, 0.02, 0), (0.07, 0.05, 0.6)), sucio, 0.05, 0.5),  # morro
                    Capa(Elip((1.42, 0.0, 0), (0.05, 0.045, 0.07)), negro, 0.015),      # trufa
                    Moteado(escala=0.07, fuerza=0.07)],
            patas=[vientre(-0.3, amarillo, 0.2),
                   Capa(Elip((0.08, -0.62, 0), (0.22, 0.06, 0.2)), sucio, 0.06, 0.6),
                   Capa(Elip((0.25, -0.62, 0), (0.035, 0.035, 0.16)), una, 0.025, 0.9),  # uñas
                   Moteado(escala=0.05, fuerza=0.05)],
            cola=[Moteado(escala=0.05, fuerza=0.08)]),
        anclas=dict(cabeza=(0.74, 0.1, 0), cola=(-0.86, 0.19, 0), dorso=(0.0, 0.4, 0),
                    cadera=(0.5, -0.14, 0.22), cadera2=(0.05, -0.16, 0.22), pecho=(0.62, -0.22, 0.24),
                    lado=(0, 0.08, 0.36), cabeza_top=(1.03, 0.23, 0)),
        extra_modo="dorso",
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
                   Moteado(escala=0.07, fuerza=0.07)],
            cabeza=[*frente(0.7),
                    # mancha auricular en coma: ancha tras el ojo, baja por el cuello
                    Capa(Elip((-0.01, 0.835, 0), (0.07, 0.075, 0.6)), oreja, 0.03),
                    Capa(Elip((0.04, 0.75, 0), (0.048, 0.1, 0.6), rot=(0, 0, 28)), oreja, 0.03),
                    Capa(Elip((0.12, 0.665, 0), (0.03, 0.065, 0.6), rot=(0, 0, 60)), oreja, 0.04, 0.7),
                    # placa de la mandíbula inferior
                    Capa(Elip((0.31, 0.832, 0), (0.12, 0.012, 0.6), rot=(0, 0, -9)), placa, 0.012),
                    Moteado(escala=0.06, fuerza=0.06)],
            cola=[Moteado(escala=0.06, fuerza=0.06)],
            patas=[Moteado(escala=0.04, fuerza=0.08)],
            # punta más oscura (el envés no se puede pintar aparte: las dos caras
            # de una lámina casi vertical comparten la carta ±Z del atlas)
            extra=[Capa(Elip((-0.06, -0.3, 0.47), (0.1, 0.12, 0.1)), negro, 0.06, 0.8),
                   Moteado(escala=0.06, fuerza=0.06)]),
        anclas=dict(cabeza=(0.03, 0.6, 0), cola=(-0.22, -0.6, 0), dorso=(-0.36, 0.1, 0),
                    lado=(0.0, 0.36, 0.3), cadera2=(0.05, -0.72, 0.15), cadera=(0.15, -0.6, 0.15),
                    pecho=(0.3, 0.1, 0.15), cabeza_top=(0.07, 1.0, 0)),
        extra_modo="lado+par",
    )


def camello():
    # Dromedario (torso ≈ 1,6 de largo): tronco corto y hondo de pecho, vientre
    # recogido hacia las ijadas y grupa caída; patas MUY largas y finas (luz
    # bajo el vientre ≈ 1,5 × el alto del tronco) con callos en las rodillas y
    # pies anchos y planos; cuello largo en "U" que baja desde el pecho y sube
    # hasta una cabeza pequeña (≈ 1/5 del torso) con labio caído; una joroba
    # (en el torso). Color: arena desaturada, vientre y patas más claros,
    # cima de la joroba, callos, pies y borla de la cola más oscuros.
    arena, claro, oscuro, callo = "c09868", "dcc49c", "92704a", "6e5236"
    pie, borla = "5a4430", "4a3626"
    return dict(
        torso=[Elip((0, 0, 0), (0.72, 0.3, 0.29), arena, suave=0),
               Elip((0.38, -0.04, 0), (0.36, 0.33, 0.29), arena, suave=0.15),          # pecho hondo
               Elip((-0.5, 0.04, 0), (0.32, 0.26, 0.26), arena, rot=(0, 0, -12), suave=0.14),  # grupa caída
               Elip((0.42, -0.34, 0), (0.15, 0.06, 0.1), arena, suave=0.08),           # callo esternal
               # joroba: base ancha fundida en el lomo, masa y cima
               Elip((-0.04, 0.2, 0), (0.56, 0.1, 0.26), arena, suave=0.18),
               Elip((-0.04, 0.34, 0), (0.38, 0.24, 0.23), arena, suave=0.14),
               Elip((-0.07, 0.5, 0), (0.2, 0.1, 0.14), arena, suave=0.14)],
        # cabeza: cuello en U (cadena) + cráneo + hocico largo + labio caído
        cabeza=[*cadena([(0.5, 0.06, 0), (0.9, 0.06, 0), (1.12, 0.3, 0), (1.21, 0.74, 0)],
                        [0.2, 0.125, 0.1, 0.085], arena, suave=0.1),
                elip_entre((0.62, 0.02, 0), (1.04, 0.14, 0), 0.1, 0.14, arena, suave=0.12),   # cuello hondo
                Elip((1.29, 0.8, 0), (0.12, 0.09, 0.085), arena, rot=(0, 0, -10), suave=0.08),  # cráneo
                elip_entre((1.32, 0.79, 0), (1.57, 0.72, 0), 0.06, 0.068, arena, suave=0.08),  # hocico
                Elip((1.5, 0.67, 0), (0.07, 0.032, 0.045), arena, suave=0.05),         # belfo caído
                *[Elip((1.21, 0.91, 0.06 * s), (0.035, 0.055, 0.035), arena, rot=(0, 0, 25), suave=0.04)  # orejas
                  for s in (1, -1)],
                *ojos((1.31, 0.845, 0.072), 0.02, iris="3a2414", pupila="horizontal", dir=(0.3, 0.1, 1))],
        # pata larga y fina: antebrazo/muslo, rodilla con callo, caña, menudillo
        # y pie ancho y plano (almohadilla)
        pata=[*cadena([(0, 0, 0), (0.0, -0.34, 0), (0.02, -0.56, 0), (0.0, -0.94, 0), (0.02, -1.0, 0)],
                      [0.12, 0.072, 0.058, 0.042, 0.046], arena),
              Elip((0.03, -0.56, 0), (0.05, 0.06, 0.05), arena, suave=0.04),           # rodilla
              Elip((0.06, -1.035, 0), (0.1, 0.035, 0.075), arena, suave=0.05)],        # pie
        cola=[*cadena([(-0.74, 0.1, 0), (-0.84, -0.06, 0), (-0.87, -0.3, 0)], [0.04, 0.028, 0.022], arena),
              Elip((-0.88, -0.4, 0), (0.035, 0.09, 0.035), arena, suave=0.04)],
        extra=[],
        pintura=dict(
            torso=[vientre(-0.12, claro, 0.16), lomo(0.18, oscuro, 0.18, 0.35),
                   lomo(0.46, oscuro, 0.16, 0.75),                                     # cima de la joroba
                   Capa(Elip((0.42, -0.36, 0), (0.15, 0.07, 0.2)), callo, 0.04, 0.8),
                   Moteado(escala=0.09, fuerza=0.1)],
            cabeza=[vientre(0.1, claro, 0.18),
                    Capa(Elip((1.5, 0.71, 0), (0.08, 0.07, 0.3)), claro, 0.04, 0.7),    # hocico
                    Capa(Elip((1.54, 0.74, 0), (0.012, 0.025, 0.6), rot=(0, 0, -30)), borla, 0.012, 0.8),  # narina
                    Capa(Elip((1.47, 0.69, 0), (0.08, 0.008, 0.6)), borla, 0.01, 0.7),  # boca
                    Capa(Elip((1.21, 0.94, 0), (0.04, 0.03, 0.3)), oscuro, 0.03, 0.8),  # puntas de oreja
                    Capa(Elip((1.0, 0.08, 0), (0.2, 0.1, 0.4)), oscuro, 0.1, 0.4),      # crin de la garganta
                    Moteado(escala=0.08, fuerza=0.09)],
            patas=[Capa(Plano((0, -0.4, 0), (0, 1, 0)), claro, 0.2),
                   Capa(Elip((0.04, -0.56, 0), (0.07, 0.07, 0.07)), callo, 0.03, 0.9),
                   Capa(Plano((0, -1.0, 0), (0, 1, 0)), pie, 0.03),
                   Moteado(escala=0.06, fuerza=0.08)],
            cola=[Capa(Elip((-0.88, -0.42, 0), (0.06, 0.13, 0.06)), borla, 0.05),
                  Moteado(escala=0.05, fuerza=0.08)]),
        anclas=dict(cabeza=(0.66, 0.1, 0), cola=(-0.74, 0.1, 0), dorso=(-0.04, 0.26, 0),
                    cadera=(0.42, -0.14, 0.18), cadera2=(0.0, -0.14, 0.18), pecho=(0.5, -0.22, 0.2),
                    lado=(0, 0.04, 0.3), cabeza_top=(1.25, 0.9, 0)),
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
                   Moteado(escala=0.07, fuerza=0.12)],
            cabeza=[lomo(0.42, lomo_c, 0.06, 0.6),
                    Capa(Plano((0.62, 0.17, 0), (-0.55, 1, 0)), blanco, 0.05),   # garganta
                    Capa(Elip((0.84, 0.33, 0), (0.06, 0.035, 0.6)), blanco, 0.03, 0.7),
                    # lágrima: del lagrimal hacia la comisura
                    Capa(Elip((0.86, 0.3, 0), (0.06, 0.008, 0.6), rot=(0, 0, -35)), lagrima, 0.015, 0.8),
                    Capa(Elip((0.86, 0.245, 0), (0.1, 0.006, 0.6), rot=(0, 0, -8)), lagrima, 0.012, 0.8),  # boca
                    Capa(Elip((0.955, 0.262, 0), (0.035, 0.035, 0.04)), negro, 0.012),                  # nariz
                    *pintura_oreja(1), *pintura_oreja(-1),
                    Moteado(escala=0.06, fuerza=0.1)],
            patas=[Capa(Plano((0, -0.34, 0), (0, 1, 0)), pelo_or, 0.16, 0.6), Moteado(escala=0.05, fuerza=0.1)],
            cola=[lomo(0.02, lomo_c, 0.1, 0.7),
                  Capa(Elip((-0.66, 0.12, 0), (0.05, 0.04, 0.05)), "5a3e2a", 0.03, 0.7),   # glándula
                  Capa(Elip((-1.27, -0.15, 0), (0.13, 0.13, 0.13)), negro, 0.06),           # punta negra
                  Moteado(escala=0.06, fuerza=0.15)]),
        anclas=dict(cabeza=(0.5, 0.18, 0), cola=(-0.5, 0.08, 0), dorso=(0, 0.24, 0),
                    cadera=(0.36, -0.1, 0.14), cadera2=(0.0, -0.1, 0.14), pecho=(0.4, -0.15, 0.14),
                    lado=(0, 0.05, 0.21), cabeza_top=(0.64, 0.46, 0)),
    )


def tiburon_blanco():
    # Fusiforme: altura máx. ≈ 1/5 del largo, a ~1/3 desde el morro; morro
    # cónico corto con la boca por debajo; dorsal alta y triangular sobre las
    # pectorales; pedúnculo estrecho con quillas; caudal en media luna.
    # Color: lomo gris pizarra y vientre blanco con un límite neto e irregular.
    gris, oscuro, blanco = "707b86", "56606c", "eeeeea"
    punta, branquia, boca = "2a2e36", "424a54", "2c2226"

    def contrasombra():
        """Vientre blanco con borde neto e irregular."""
        return [Capa(Plano((0, -0.035, 0), (-0.05, 1, 0)), blanco, 0.018),
                # lenguas de gris que bajan y de blanco que suben: límite dentado
                Capa(Elip((0.25, -0.05, 0), (0.2, 0.035, 0.6), rot=(0, 0, -8)), gris, 0.016),
                Capa(Elip((-0.4, -0.08, 0), (0.22, 0.03, 0.6), rot=(0, 0, 10)), gris, 0.016),
                Capa(Elip((-0.08, -0.03, 0), (0.16, 0.022, 0.6), rot=(0, 0, 14)), blanco, 0.014),
                Capa(Elip((0.92, 0.0, 0), (0.16, 0.022, 0.6), rot=(0, 0, -12)), blanco, 0.014)]

    # branquias: 5 hendiduras verticales delante de la pectoral (pintadas)
    branquias = [Capa(Elip((x, -0.01, 0), (0.007, 0.1 - 0.008 * i, 0.6), rot=(0, 0, -10)),
                      branquia, 0.014, 0.85)
                 for i, x in enumerate((0.78, 0.735, 0.69, 0.645, 0.6))]
    return dict(
        torso=[Elip((0.2, 0.0, 0), (0.98, 0.3, 0.27), gris, suave=0),
               Elip((0.4, 0.05, 0), (0.5, 0.28, 0.25), gris, suave=0.15),
               Elip((0.2, -0.08, 0), (0.6, 0.2, 0.23), gris, suave=0.15),
               Cono((-0.2, 0.0, 0), (-1.0, 0.04, 0), 0.26, 0.09, gris, suave=0.25),
               # pélvicas pequeñas bajo el vientre (una por lado; el torso no se refleja)
               *[Lamina([(-0.36, -0.2, 0.07 * s), (-0.46, -0.27, 0.15 * s), (-0.62, -0.31, 0.2 * s),
                         (-0.58, -0.24, 0.12 * s), (-0.56, -0.17, 0.05 * s)],
                        0.04, gris, agudos=(2,), suave=0.04) for s in (1, -1)],
               # primera dorsal, alta y triangular
               Lamina([(0.36, 0.22, 0), (0.24, 0.46, 0), (0.08, 0.68, 0), (-0.1, 0.82, 0),
                       (-0.09, 0.62, 0), (-0.12, 0.42, 0), (-0.26, 0.3, 0), (-0.14, 0.22, 0)],
                      0.06, gris, agudos=(3, 6), suave=0.04)],
        # cabeza = ojiva que sigue la línea del torso (sin escalón en la junta)
        cabeza=[Elip((0.9, 0.01, 0), (0.55, 0.25, 0.215), gris, suave=0),
                # base: misma sección y pendiente que el torso en ANCLA_CABEZA
                # (x=0.78: y -0.257..0.279, z 0.236, ajustado con diferencias
                # < 0,002); por detrás queda dentro del torso, por delante lo tapa.
                Elip((0.6, 0.011, 0), (0.36, 0.298, 0.263), gris, suave=0.06),
                Cono((1.1, 0.02, 0), (1.47, 0.0, 0), 0.15, 0.035, gris, suave=0.1),
                Elip((1.0, -0.1, 0), (0.32, 0.11, 0.18), gris, suave=0.08),
                *ojos((1.15, 0.07, 0.186), 0.026, iris="1a1a1e", dir=(0.2, 0.1, 1))],
        # pectoral larga y falciforme, en local: hacia atrás, abajo y fuera
        # (todos los puntos en el plano y = -0.57·z)
        pata=[Lamina([(0.13, 0, 0), (0.08, -0.114, 0.2), (-0.1, -0.24, 0.42), (-0.38, -0.32, 0.56),
                      (-0.28, -0.21, 0.37), (-0.21, -0.114, 0.2), (-0.17, 0, 0)],
                     0.05, gris, agudos=(3,), curva=0.012)],
        cola=[*cadena([(-0.82, 0.02, 0), (-1.12, 0.04, 0), (-1.36, 0.06, 0)], [0.15, 0.085, 0.055], gris),
              # quillas laterales del pedúnculo
              Elip((-1.24, 0.05, 0), (0.15, 0.04, 0.085), gris, suave=0.04),
              # caudal en media luna (vertical, lóbulo superior algo mayor)
              Lamina([(-1.28, 0.12, 0), (-1.42, 0.3, 0), (-1.58, 0.48, 0), (-1.74, 0.62, 0),
                      (-1.64, 0.32, 0), (-1.56, 0.06, 0), (-1.63, -0.2, 0), (-1.7, -0.5, 0),
                      (-1.5, -0.32, 0), (-1.36, -0.12, 0), (-1.28, -0.02, 0)],
                     0.05, gris, agudos=(3, 5, 7), suave=0.05),
              # segunda dorsal y anal, diminutas
              Lamina([(-0.92, 0.1, 0), (-0.98, 0.2, 0), (-1.05, 0.19, 0), (-1.06, 0.09, 0)],
                     0.04, gris, agudos=(1,), suave=0.03),
              Lamina([(-0.94, -0.06, 0), (-1.0, -0.16, 0), (-1.07, -0.15, 0), (-1.08, -0.04, 0)],
                     0.04, gris, agudos=(1,), suave=0.03)],
        extra=[],
        pintura=dict(
            torso=[lomo(0.2, oscuro, 0.15, 0.7), *contrasombra(), *branquias,
                   Capa(Elip((-0.09, 0.8, 0), (0.1, 0.12, 0.3)), punta, 0.08, 0.6),
                   Moteado(escala=0.1, fuerza=0.06)],
            # lomo: el mismo límite que el torso en la junta (y=0.2 en x=0.78),
            # que baja un poco hacia el morro
            cabeza=[Capa(Plano((0.78, 0.2, 0), (-0.18, -1, 0)), oscuro, 0.15, 0.7),
                    *contrasombra(), *branquias,
                    # boca: comisura fina bajo el ojo que se mete bajo el morro
                    Capa(Elip((1.14, -0.115, 0), (0.2, 0.011, 0.6), rot=(0, 0, 14)), boca, 0.012, 0.85),
                    Moteado(escala=0.1, fuerza=0.06)],
            patas=[Capa(Plano((-0.08, -0.24, 0.42), (0, 0.56, 0.32)), blanco, 0.006),
                   Capa(Elip((-0.36, -0.31, 0.54), (0.12, 0.12, 0.12)), punta, 0.06, 0.8)],
            cola=[lomo(0.12, oscuro, 0.15, 0.6),
                  Capa(Elip((-0.98, -0.1, 0), (0.3, 0.09, 0.3)), blanco, 0.03),
                  Capa(Elip((-1.72, 0.58, 0), (0.1, 0.12, 0.3)), punta, 0.05, 0.7),
                  Capa(Elip((-1.68, -0.48, 0), (0.08, 0.1, 0.3)), punta, 0.05, 0.7),
                  Moteado(escala=0.1, fuerza=0.06)]),
        anclas=dict(cabeza=(0.78, 0.02, 0), cola=(-0.86, 0.02, 0), dorso=(0.08, 0.27, 0),
                    cadera2=(0.44, -0.18, 0.2), lado=(0.1, 0.05, 0.26), cadera=(0.5, -0.2, 0.18),
                    pecho=(0.55, -0.18, 0.18), cabeza_top=(0.98, 0.25, 0)),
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
                   Moteado(0.06, 0.14)],
            cabeza=[vientre(0.0, claro, 0.05), lomo(0.08, dorso, 0.05, 0.8),
                    Capa(Elip((0.82, 0.0, 0), (0.05, 0.08, 0.3)), dedo, 0.03),     # puntas de quelíceros
                    Capa(Elip((0.55, 0.12, 0), (0.06, 0.04, 0.05)), junta, 0.03, 0.6),
                    Moteado(0.05, 0.12)],
            cola=[*juntas_cola, lomo(0.6, ambar, 0.25, 0.7), *telson, Moteado(0.06, 0.1)],
            patas=[vientre(-0.1, aclarar(paja, 0.25), 0.06),
                   Capa(Elip((0, 0.07, 0.38), (0.04, 0.04, 0.03)), junta, 0.02, 0.6)],
            extra=[Capa(Elip(muneca, (0.03, 0.08, 0.08)), junta, 0.02, 0.6),
                   Capa(Elip((1.34, 0.05, 0.28), (0.07, 0.1, 0.12)), punta, 0.05, 0.8), Moteado(0.05, 0.12)]),
        anclas=dict(cabeza=(0.55, 0.03, 0), cola=(-0.97, 0.05, 0), dorso=(-0.4, 0.13, 0),
                    lado=(-0.3, 0.04, 0.28), pecho=(0.52, -0.01, 0.17),
                    cadera=(0.3, -0.04, 0.17), cadera2=(-0.15, -0.04, 0.22),
                    cabeza_top=(0.57, 0.14, 0)),
        extra_modo="pecho+par",
    )


def lobo():
    # Lobo gris (torso ≈ 1,45 de largo): cuerpo estrecho de costados, pecho
    # hondo y en quilla, vientre muy recogido hacia las ijadas, lomo casi recto
    # con la cruz algo más alta que la grupa; patas largas y finas (lo visible
    # bajo el pecho ≈ el alto del tronco) con pies compactos; cuello grueso con
    # gorguera; cabeza ≈ 1/3 del torso con frente ancha, stop suave, hocico
    # largo y orejas erguidas triangulares de punta roma; cola tupida de ~1/3
    # del cuerpo que cuelga recta. Color: gris pardo entrecano, silla oscura en
    # el lomo, leonado en flancos, patas y dorso de las orejas; crema en
    # vientre, garganta, mejillas y cara interna de las patas; máscara clara
    # alrededor de los ojos (ámbar), labios y trufa negros, punta de la cola negra.
    gris, silla, leon, crema = "8c857a", "433e38", "a8875f", "e6dccb"
    negro, mascara = NEGRO, "d8cfbf"

    # Oreja: marco base B (lado +Z), eje A (arriba, algo fuera y atrás),
    # normal N (abre hacia delante-fuera), ancho W. La de -Z, reflejada.
    B = (0.84, 0.345, 0.075)
    A = norm((-0.18, 0.9, 0.32))
    N = norm(sub((1.0, 0.0, 0.45), mul(A, dot((1.0, 0.0, 0.45), A))))
    W = cross(A, N)
    perfil_oreja = [(-0.075, 0.0), (-0.078, 0.07), (-0.05, 0.14), (0.0, 0.19),
                    (0.05, 0.14), (0.078, 0.07), (0.075, 0.0)]

    def oreja(s):
        pts = [add(B, add(mul(W, t), mul(A, h))) for t, h in perfil_oreja]
        pts = [(x, y, z * s) for x, y, z in pts]
        return Lamina(pts, 0.055, gris, agudos=(3,), suave=0.04)

    torso = [Elip((-0.02, 0.04, 0), (0.6, 0.19, 0.17), gris, suave=0),                  # tronco
             Elip((0.36, -0.01, 0), (0.3, 0.26, 0.185), gris, suave=0.14),              # pecho hondo
             Elip((0.34, 0.12, 0), (0.24, 0.15, 0.17), gris, suave=0.12),               # cruz
             Elip((0.4, -0.2, 0), (0.18, 0.08, 0.1), gris, suave=0.1),                  # quilla esternal
             Elip((-0.44, 0.06, 0), (0.25, 0.19, 0.175), gris, rot=(0, 0, -5), suave=0.14),  # grupa
             *[Elip((-0.46, -0.04, 0.1 * s), (0.2, 0.19, 0.09), gris, suave=0.1)        # muslos
               for s in (1, -1)]]
    return dict(
        torso=torso,
        # cuello grueso con gorguera + cráneo ancho + mejillas + hocico largo +
        # mandíbula; trufa SDF negra; orejas Lamina erguidas.
        cabeza=[Cono((0.52, 0.08, 0), (0.8, 0.22, 0), 0.19, 0.135, gris, suave=0),
                Elip((0.63, 0.13, 0), (0.17, 0.19, 0.15), gris, rot=(0, 0, 35), suave=0.12),   # gorguera
                Elip((0.87, 0.255, 0), (0.15, 0.125, 0.125), gris, suave=0.1),               # cráneo ancho
                Elip((0.89, 0.2, 0), (0.11, 0.09, 0.135), gris, suave=0.08),                 # mejillas
                Cono((0.96, 0.24, 0), (1.21, 0.195, 0), 0.08, 0.047, gris, suave=0.07),      # hocico
                Elip((1.04, 0.155, 0), (0.14, 0.038, 0.055), gris, suave=0.05),              # mandíbula
                Elip((1.215, 0.2, 0), (0.03, 0.027, 0.034), negro, suave=0.02),              # trufa
                oreja(1), oreja(-1),
                *ojos((0.995, 0.28, 0.088), 0.019, iris="c8902c", dir=(0.55, 0.12, 1))],
        # pata larga y fina, digitígrada: brazo/muslo, codo, caña, cuartilla y pie
        pata=[*cadena([(0, 0.04, 0), (0.0, -0.22, 0), (-0.01, -0.47, 0), (0.02, -0.56, 0)],
                      [0.09, 0.056, 0.039, 0.037], gris),
              Elip((0.045, -0.578, 0), (0.062, 0.036, 0.05), gris, suave=0.04)],        # pie compacto
        # cola tupida que cuelga casi recta
        cola=[*cadena([(-0.66, 0.12, 0), (-0.8, 0.04, 0), (-0.9, -0.12, 0), (-0.95, -0.3, 0), (-0.96, -0.42, 0)],
                      [0.045, 0.07, 0.085, 0.075, 0.04], gris, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=[Capa(Elip((-0.1, -0.02, 0), (0.55, 0.12, 0.6)), leon, 0.12, 0.55),      # flancos leonados
                   lomo(0.12, silla, 0.09, 0.85),                                          # silla
                   vientre(-0.13, crema, 0.08),
                   Capa(Elip((0.58, -0.08, 0), (0.1, 0.2, 0.6)), crema, 0.08, 0.85),      # pecho
                   Moteado(escala=0.05, fuerza=0.16)],
            cabeza=[Capa(Plano((0, 0.26, 0), (0, -1, 0)), aclarar(gris, 0.05), 0.05, 0.5),
                    Capa(Elip((0.66, 0.2, 0), (0.2, 0.15, 0.6)), leon, 0.1, 0.4),           # gorguera
                    Capa(Elip((0.64, 0.28, 0), (0.14, 0.1, 0.6)), silla, 0.08, 0.7),        # nuca
                    Capa(Plano((0.87, 0.13, 0), (-0.6, 1, 0)), crema, 0.05),              # garganta
                    Capa(Elip((1.03, 0.2, 0), (0.13, 0.035, 0.6), rot=(0, 0, -8)), crema, 0.03, 0.9),  # mejilla/labio sup.
                    Capa(Elip((0.99, 0.292, 0), (0.035, 0.022, 0.6)), mascara, 0.02, 0.8),  # ceja clara
                    Capa(Elip((1.1, 0.232, 0), (0.11, 0.022, 0.045)), oscurecer(gris, 0.7), 0.03, 0.6),  # caña nasal
                    Capa(Elip((1.09, 0.172, 0), (0.13, 0.006, 0.6), rot=(0, 0, -8)), negro, 0.01, 0.85),  # labios
                    Capa(Elip((1.222, 0.2, 0), (0.038, 0.035, 0.045)), negro, 0.012),        # trufa
                    Capa(Elip((0.81, 0.52, 0), (0.06, 0.06, 0.6)), silla, 0.05, 0.7),        # puntas de oreja
                    Moteado(escala=0.045, fuerza=0.14)],
            patas=[Capa(Plano((0, -0.15, 0), (0, 1, 0)), leon, 0.15, 0.75),
                   Capa(Plano((0, -0.45, 0), (0, 1, 0)), crema, 0.1, 0.7),
                   Capa(Elip((0.1, -0.6, 0), (0.03, 0.03, 0.08)), silla, 0.02, 0.7),    # uñas
                   Moteado(escala=0.04, fuerza=0.12)],
            cola=[lomo(0.0, silla, 0.12, 0.6), vientre(-0.1, leon, 0.12),
                  Capa(Elip((-0.75, 0.1, 0), (0.05, 0.04, 0.06)), silla, 0.03, 0.8),      # glándula
                  Capa(Elip((-0.96, -0.44, 0), (0.12, 0.12, 0.12)), negro, 0.06),        # punta negra
                  Moteado(escala=0.05, fuerza=0.16)]),
        anclas=dict(cabeza=(0.6, 0.12, 0), cola=(-0.66, 0.12, 0), dorso=(0.0, 0.23, 0),
                    cadera=(0.42, -0.12, 0.12), cadera2=(0.0, -0.12, 0.12), pecho=(0.55, -0.18, 0.14),
                    lado=(0, 0.04, 0.19), cabeza_top=(0.86, 0.39, 0)),
        extra_modo="dorso",
    )


def tigre():
    # Tigre (felino depredador, torso ≈ 1,3 de largo): más macizo y bajo que el
    # lobo, pecho y ancas musculosos, lomo casi nivelado, cabeza ancha y redonda
    # con hocico corto, carrilleras (mofletes) y orejas pequeñas redondeadas;
    # patas robustas con zarpas grandes; cola larga y gruesa anillada. Rasgo
    # firma: RAYAS negras verticales sobre naranja, vientre/pecho/mejillas crema,
    # anillos y punta negra en la cola. (Proporciones y paleta medidas de la
    # referencia input/3d/tigre con tools/referencia.py; naranja saturado para
    # que lea a 150 px.)
    naranja, nar_osc, crema = "cf7a2c", "9c531d", "ece0c8"
    blanco, negro, rosa = "f4efe4", "1c160f", "c8897a"

    # Oreja pequeña y REDONDEADA (sin agudos), sobre la coronilla, lado +Z.
    Bo = (0.82, 0.37, 0.09)
    Ao = norm((-0.1, 0.92, 0.3))
    No = norm(sub((0.8, 0.0, 0.6), mul(Ao, dot((0.8, 0.0, 0.6), Ao))))
    Wo = cross(Ao, No)
    perfil_oreja = [(-0.065, 0.0), (-0.078, 0.045), (-0.058, 0.08), (-0.025, 0.098),
                    (0.025, 0.098), (0.058, 0.08), (0.078, 0.045), (0.065, 0.0)]

    def oreja(s):
        pts = [add(Bo, add(mul(Wo, t), mul(Ao, h))) for t, h in perfil_oreja]
        pts = [(x, y, z * s) for x, y, z in pts]
        return Lamina(pts, 0.05, naranja, suave=0.04)

    # Torso por masas: tronco largo, pecho hondo, cruz, escápulas, grupa y muslos
    # macizos (músculo marcado dentro del presupuesto: define la silueta sin
    # normal map).
    torso = [Elip((-0.02, 0.05, 0), (0.62, 0.21, 0.2), naranja, suave=0),               # tronco
             Elip((0.34, 0.0, 0), (0.33, 0.28, 0.22), naranja, suave=0.14),             # pecho hondo
             Elip((0.33, 0.15, 0), (0.26, 0.16, 0.19), naranja, suave=0.12),            # cruz/hombros
             *[Elip((0.2, 0.06, 0.13 * s), (0.2, 0.15, 0.08), naranja, suave=0.12)       # escápulas
               for s in (1, -1)],
             Elip((-0.46, 0.06, 0), (0.3, 0.23, 0.21), naranja, rot=(0, 0, -4), suave=0.14),  # grupa
             *[Elip((-0.48, -0.04, 0.12 * s), (0.24, 0.23, 0.11), naranja, suave=0.1)    # muslos
               for s in (1, -1)]]

    # Rayas: anchura y largo variables, inclinación alterna leve y mayor densidad;
    # alternan largas (desde el lomo) y medias (no llegan al espinazo), como un
    # tigre real (no una reja uniforme). Simétricas en Z (envuelven el cuerpo).
    raya_def = [(-0.56, 0.09, 0.019, 0.33, 7, 0.9), (-0.49, 0.03, 0.012, 0.2, 4, 0.7),
                (-0.42, 0.09, 0.02, 0.36, 9, 0.9), (-0.35, 0.04, 0.013, 0.24, -5, 0.75),
                (-0.28, 0.09, 0.018, 0.36, 6, 0.9), (-0.21, 0.04, 0.012, 0.23, -6, 0.72),
                (-0.14, 0.09, 0.018, 0.37, 5, 0.9), (-0.07, 0.04, 0.012, 0.24, -5, 0.75),
                (0.0, 0.09, 0.018, 0.36, 6, 0.9), (0.07, 0.04, 0.013, 0.25, -4, 0.75),
                (0.14, 0.09, 0.017, 0.35, 5, 0.88), (0.22, 0.05, 0.012, 0.26, -6, 0.75),
                (0.3, 0.09, 0.016, 0.33, 7, 0.86), (0.4, 0.06, 0.014, 0.28, -4, 0.8)]
    rayas = [Capa(Elip((x, y, 0), (rx, ry, 0.6), rot=(0, 0, rz)), negro, 0.016, f)
             for x, y, rx, ry, rz, f in raya_def]
    return dict(
        torso=torso,
        cabeza=[Cono((0.5, 0.07, 0), (0.78, 0.2, 0), 0.21, 0.17, naranja, suave=0),      # cuello grueso
                Elip((0.87, 0.25, 0), (0.17, 0.16, 0.17), naranja, suave=0.1),           # cráneo ancho
                Elip((0.95, 0.3, 0), (0.09, 0.038, 0.1), naranja, suave=0.1),            # ceja sutil
                *[Elip((0.84, 0.14, 0.13 * s), (0.11, 0.12, 0.09), naranja, suave=0.08)   # carrilleras (ruff)
                  for s in (1, -1)],
                Elip((0.92, 0.12, 0), (0.14, 0.1, 0.14), naranja, suave=0.08),           # mandíbula ancha
                Cono((0.97, 0.18, 0), (1.12, 0.165, 0), 0.1, 0.075, naranja, suave=0.07),  # hocico corto
                Elip((1.06, 0.1, 0), (0.1, 0.05, 0.08), naranja, suave=0.05),            # mentón
                Elip((1.14, 0.18, 0), (0.03, 0.026, 0.032), rosa, suave=0.03),           # nariz rosada
                oreja(1), oreja(-1),
                *ojos((1.0, 0.27, 0.115), 0.023, iris="c8902c", dir=(0.5, 0.1, 1))],
        # pata robusta digitígrada + zarpa grande
        pata=[*cadena([(0, 0.05, 0), (0.0, -0.2, 0), (-0.01, -0.44, 0), (0.03, -0.54, 0)],
                      [0.11, 0.075, 0.056, 0.052], naranja),
              Elip((0.06, -0.56, 0), (0.08, 0.042, 0.065), naranja, suave=0.04)],
        # cola larga y gruesa que cuelga con una curva suave
        cola=[*cadena([(-0.66, 0.08, 0), (-0.82, 0.05, 0), (-0.98, -0.02, 0),
                       (-1.12, -0.16, 0), (-1.2, -0.34, 0)],
                      [0.05, 0.07, 0.072, 0.06, 0.038], naranja, suave=0.06)],
        extra=[],
        pintura=dict(
            torso=[Capa(Elip((-0.02, 0.1, 0), (0.6, 0.2, 0.6)), aclarar(naranja, 0.1), 0.15, 0.35),  # flancos más claros
                   lomo(0.14, nar_osc, 0.1, 0.6),                                        # lomo oscuro
                   *rayas,
                   vientre(-0.04, crema, 0.12),                                          # vientre crema
                   Capa(Elip((0.46, -0.1, 0), (0.14, 0.22, 0.6)), crema, 0.1, 0.85),     # pecho/garganta
                   Moteado(escala=0.04, fuerza=0.17)],                                   # grano de pelaje
            cabeza=[Capa(Plano((0.95, 0.11, 0), (-0.5, 1, 0)), blanco, 0.05),            # garganta/mentón
                    Capa(Elip((1.06, 0.15, 0), (0.1, 0.045, 0.6)), blanco, 0.03, 0.9),   # hocico/labio claro
                    Capa(Elip((0.99, 0.31, 0), (0.07, 0.035, 0.6)), blanco, 0.03, 0.6),  # sobre los ojos
                    Capa(Elip((0.9, 0.31, 0), (0.014, 0.12, 0.6)), negro, 0.015, 0.9),   # raya frontal central
                    Capa(Elip((0.82, 0.3, 0), (0.012, 0.1, 0.6)), negro, 0.015, 0.85),   # raya frontal 2
                    Capa(Elip((0.75, 0.29, 0), (0.011, 0.08, 0.6)), negro, 0.015, 0.75),  # raya frontal 3 (nuca)
                    Capa(Elip((0.96, 0.24, 0.13), (0.015, 0.05, 0.05)), negro, 0.015, 0.7),  # raya mejilla/ojo
                    Capa(Elip((0.82, 0.44, 0.09), (0.05, 0.06, 0.05)), negro, 0.03, 0.8),  # dorso de la oreja
                    Capa(Elip((0.82, 0.44, 0.09), (0.02, 0.025, 0.03)), blanco, 0.02, 0.9),  # mancha blanca oreja
                    Capa(Elip((1.135, 0.185, 0), (0.032, 0.03, 0.04)), rosa, 0.012),     # nariz
                    Moteado(escala=0.045, fuerza=0.1)],
            patas=[Capa(Plano((0, -0.42, 0), (0, 1, 0)), crema, 0.12, 0.55),             # zarpas más claras
                   Capa(Elip((0.0, -0.12, 0), (0.014, 0.08, 0.1)), negro, 0.02, 0.5),    # rayas en la pata
                   Capa(Elip((0.0, -0.3, 0), (0.012, 0.06, 0.1)), negro, 0.02, 0.45),
                   Moteado(escala=0.04, fuerza=0.12)],
            cola=[*[Capa(Elip((x, -0.1, 0), (0.02, 0.4, 0.4)), negro, 0.02, 0.85)        # anillos
                    for x in (-0.8, -0.92, -1.04, -1.14)],
                  Capa(Elip((-1.2, -0.34, 0), (0.07, 0.07, 0.07)), negro, 0.05),         # punta negra
                  Moteado(escala=0.05, fuerza=0.12)]),
        anclas=dict(cabeza=(0.58, 0.1, 0), cola=(-0.66, 0.08, 0), dorso=(0.0, 0.26, 0),
                    cadera=(0.44, -0.14, 0.13), cadera2=(0.0, -0.14, 0.13), pecho=(0.5, -0.2, 0.15),
                    lado=(0, 0.04, 0.21), cabeza_top=(0.85, 0.4, 0)),
        extra_modo="dorso",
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
    bandas = [Capa(Elip((x, 0, 0), (0.012, 0.3, 0.6)), banda, 0.02, 0.3)
              for x in [x0 + 0.05 + 0.11 * i for i in range(8)]]
    # en la subida, bandas horizontales (anillos en Y) que no tocan la garganta
    bandas += [Capa(Elip((0.4, y, 0), (0.06, 0.012, 0.6)), banda, 0.02, 0.3) for y in (0.22, 0.36, 0.5)]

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
                   Moteado(escala=0.07, fuerza=0.1)],
            cabeza=[Capa(Elip((0.6, 0.835, 0), (0.1, 0.022, 0.6)), garganta, 0.02),   # labios y mentón
                    lomo(0.895, oscurecer(cab_col, 0.8), 0.03, 0.7),
                    # garganta del cuello que sube (por delante)
                    Capa(Elip((0.53, 0.74, 0), (0.07, 0.12, 0.6)), crema, 0.03),
                    # boca: línea fina bajo el labio superior, de la comisura al hocico
                    Capa(Elip((0.6, 0.857, 0), (0.1, 0.005, 0.6), rot=(0, 0, -3)), boca, 0.008, 0.85),
                    # escamas grandes de la coronilla: bandas finas oscuras
                    Capa(Elip((0.53, 0.925, 0), (0.008, 0.03, 0.04)), oscuro, 0.012, 0.5),
                    Capa(Elip((0.585, 0.925, 0), (0.008, 0.03, 0.035)), oscuro, 0.012, 0.4),
                    Moteado(escala=0.05, fuerza=0.08)],
            cola=[lomo(0.0, cola_col, 0.08, 0.6), vientre(-0.06, aclarar(oliva, 0.4), 0.02),
                  *[Capa(Elip((x, 0, 0), (0.012, 0.3, 0.6)), banda, 0.02, 0.6)
                    for x in (-0.68, -0.8, -0.92)],
                  Capa(Plano((-0.95, 0, 0), (1, 0, 0)), cola_col, 0.15, 0.6),
                  Moteado(escala=0.07, fuerza=0.1)]),
        anclas=dict(cabeza=(0.455, 0.75, 0), cola=(-0.58, -0.012, 0), dorso=(-0.17, 0.07, 0),
                    lado=(0.28, 0.04, 0.07), pecho=(0.43, 0.2, 0.05),
                    cadera=(0.28, -0.03, 0.12), cadera2=(-0.17, -0.03, 0.09),
                    cabeza_top=(0.56, 0.92, 0)),
    )


MODELOS = {1: delfin, 2: orca, 7: aguila, 8: halcon, 13: topo,
           14: rata_topo, 20: oso_polar, 21: pinguino, 26: camello, 27: fenec,
           38: lobo, 40: tigre, 45: tiburon_blanco, 54: cobra_real, 57: escorpion}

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
        p = PRESUPUESTO[nombre]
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
                                 area_tri=None if nombre == "torso" else area_tri)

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


def _clave(cid, fila, comun):
    h = hashlib.sha1(comun.encode())
    if cid in MODELOS:
        h.update(inspect.getsource(MODELOS[cid]).encode())
        for aux in (ave, vientre, lomo):          # plantillas compartidas
            h.update(inspect.getsource(aux).encode())
    h.update(repr(sorted(fila.items())).encode())
    return h.hexdigest()[:16]


def _trabajo(args):
    cid, fila, clave, usar_cache = args
    cache = CACHE / f"{cid}-{clave}.bin"
    if usar_cache and cache.exists():
        return cid, cache.read_bytes(), None, True
    loc = LOCOMOCION[fila["locomocion"].strip()]
    fn = MODELOS.get(cid) or (lambda: maniqui(fila))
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
    tareas = [(int(r["id"]), r, _clave(int(r["id"]), r, comun), usar_cache) for r in filas]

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
            if cid in MODELOS:
                desc = ", ".join(f"{k}{' (por copia)' if k == 'patas' else ''} {a}+{b}"
                                 for k, (a, b) in tris.items() if a)
                print(f"  #{cid:3d} {MODELOS[cid].__name__}: {desc}")
    print(f"Modelos: {len(res)} ({nuevos} generados, {len(res) - nuevos} de caché) en "
          f"{time.time() - t0:.1f}s; mayor {max_size} B")


if __name__ == "__main__":
    main()
