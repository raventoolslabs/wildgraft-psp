"""Modelos a mano de animales descartados del bestiario activo.

No se generan: build_model.py solo lee data/bestiario.csv. Para recuperar uno,
se devuelve su fila desde data/descartados/bestiario.csv y su función a
build_model.py, registrándola en MODELOS. Sus .bin de referencia están en
assets/models/descartados/<id original>.bin, en el formato v3 (el juego ya lee
la v4): al recuperar uno, se regenera.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from build_model import *  # noqa: E402,F401,F403  (DSL y plantillas: vientre, lomo, NEGRO...)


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


# Nombre del animal en data/descartados/bestiario.csv -> función (id original en el comentario)
MODELOS_DESCARTADOS = {"Orca": orca,                       # 2
                       "Oso polar": oso_polar,             # 20
                       "Camello": camello,                 # 26
                       "Tigre": tigre,                     # 40
                       "Tiburón blanco": tiburon_blanco}   # 45
