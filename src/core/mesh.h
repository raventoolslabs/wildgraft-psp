/* mesh.h — Formato de modelo POR PARTES (WGM3) común a PC (tools/tests) y PSP.
 *
 * Un modelo = 5 piezas (una por ranura de `Parte`), cada una en su propio
 * espacio local, más anclajes del torso donde se enganchan las demás:
 *   - TORSO:  origen = centro del cuerpo. +X = delante, +Y = arriba, +Z = lado.
 *   - CABEZA: origen = cuello (se coloca en ANCLA_CABEZA del torso).
 *   - COLA:   origen = base de la cola (ANCLA_COLA).
 *   - PATAS:  UNA pata/aleta/tentáculo, origen = cadera, hacia +Z (se replica
 *             y refleja en Z según la locomoción; ver core/montaje.c).
 *   - EXTRA:  origen = su anclaje (según `extra_modo`); si es par, se modela
 *             el lado +Z y se refleja.
 * Unidades normalizadas al tamaño del torso de su animal, así que las piezas
 * de donantes distintos encajan en proporción.
 *
 * Fichero: MeshHeader (336 B) + secciones (todas alineadas a 16 B, offsets
 * desde el inicio del fichero):
 *   - vértices  MeshVertex (20 B): UV16 + color + normal8 + posición16
 *   - índices   uint16, absolutos sobre los vértices
 *   - contorno  vértices HullVertex (6 B, solo posición) + índices uint16:
 *               casco empujado por la normal para el contorno cel-shading
 *   - textura   T8 (índices de paleta) con swizzle, 2^log2w x 2^log2h
 *   - CLUT      256 colores 8888
 * Triángulos en sentido antihorario vistos desde fuera (normal hacia fuera).
 * Lo genera tools/build_model.py.
 */
#ifndef WG_MESH_H
#define WG_MESH_H

#include <stdint.h>
#include <stddef.h>

#define WG_MESH_MAGIC   0x334D4757u /* "WGM3" */
#define WG_MESH_VERSION 4
#define WG_MESH_PARTES  5           /* = WG_NUM_PARTES, indexado por Parte */
#define WG_MESH_CLUT_N  256

/* Anclajes (coordenadas del torso salvo ANCLA_CABEZA_TOP, que es de la cabeza).
 * Los de pares (LADO, PECHO, CADERA*) son del lado +Z. */
typedef enum {
    ANCLA_CABEZA = 0,   /* cuello */
    ANCLA_COLA,         /* base de la cola */
    ANCLA_DORSO,        /* lomo (aleta dorsal, joroba...) */
    ANCLA_LADO,         /* costado (alas, aletas-ala) */
    ANCLA_PECHO,        /* delante-abajo (garras, pinzas) */
    ANCLA_CADERA,       /* cadera delantera, para 2+ pares de patas */
    ANCLA_CADERA2,      /* cadera para un solo par (bípedos, aletas) */
    ANCLA_CABEZA_TOP,   /* coronilla, en espacio de la CABEZA (orejas, cuernos) */
    WG_NUM_ANCLAS
} Ancla;

/* Dónde va la pieza EXTRA: ubicación en los 4 bits bajos + bit de par. */
typedef enum {
    EXTRA_DORSO = 0,
    EXTRA_LADO,
    EXTRA_PECHO,
    EXTRA_CABEZA
} ExtraUbicacion;
#define EXTRA_PAR 0x80  /* se dibuja también reflejada en Z */

/* Secciones del fichero. */
typedef enum {
    SEC_VERTICES = 0,
    SEC_INDICES,
    SEC_CASCO_VERTICES,
    SEC_CASCO_INDICES,
    SEC_TEXTURA,
    SEC_CLUT,
    WG_NUM_SECCIONES
} SeccionId;

/* Vértice en el orden que exige el GU: UV, color, normal, posición.
 * GU_TEXTURE_16BIT | GU_COLOR_8888 | GU_NORMAL_8BIT | GU_VERTEX_16BIT.
 * UV y posición los normaliza el hardware (valor/32768). */
typedef struct {
    uint16_t u, v;
    uint32_t color;          /* 0xAABBGGRR, albedo (lo ilumina el GU) */
    int8_t   nx, ny, nz, _p0;
    int16_t  x, y, z, _p1;
} MeshVertex;                /* 20 bytes */

/* Solo posición: el GE deduce el stride del formato (3 x int16 = 6 B, sin
 * relleno), así que NO lleva padding. */
typedef struct {
    int16_t x, y, z;         /* GU_VERTEX_16BIT */
} HullVertex;                /* 6 bytes */

typedef struct {
    uint32_t off;            /* bytes desde el inicio del fichero (múltiplo de 16) */
    uint32_t count;          /* número de elementos */
} MeshSeccion;               /* 8 bytes */

typedef struct {
    uint16_t index_start;    /* primer índice de la pieza */
    uint16_t index_count;    /* 0 = pieza ausente (p. ej. sin cola) */
    uint16_t casco_start;    /* rango en los índices del contorno */
    uint16_t casco_count;
    float    min[3];         /* caja envolvente en espacio local, unidades de modelo */
    float    max[3];
} MeshParte;                 /* 32 bytes */

typedef struct {
    uint32_t    magic;          /* WG_MESH_MAGIC */
    uint16_t    version;        /* WG_MESH_VERSION */
    uint16_t    vertex_stride;  /* 20 */
    uint8_t     locomocion;     /* Locomocion del animal (cuántas patas replica) */
    uint8_t     extra_modo;     /* ExtraUbicacion | EXTRA_PAR */
    uint8_t     tex_log2w;      /* textura de 2^log2w x 2^log2h */
    uint8_t     tex_log2h;
    float       quant;          /* unidades de modelo = (int16/32768) * quant */
    float       ancla[WG_NUM_ANCLAS][3];
    MeshSeccion sec[WG_NUM_SECCIONES];
    MeshParte   parte[WG_MESH_PARTES];
    /* Radios de la junta torso-cabeza: con ellos el montaje encoge una cabeza
     * ajena más gruesa que el cuello que la recibe. */
    float       neck_radius;       /* sección del torso en ANCLA_CABEZA */
    float       head_base_radius;  /* sección de la cabeza en su origen */
    float       _reserved[2];
} MeshHeader;                   /* 336 bytes */

/* Vista sobre un modelo cargado en memoria (buffer propiedad del llamante,
 * alineado a 16 B para que la GPU lea las secciones directamente). */
typedef struct {
    const MeshHeader *hdr;
    const MeshVertex *vertices;
    const uint16_t   *indices;
    const HullVertex *casco;
    const uint16_t   *casco_indices;
    const uint8_t    *textura;     /* T8 con swizzle */
    const uint32_t   *clut;        /* WG_MESH_CLUT_N colores */
} Mesh;

/* Interpreta un buffer crudo como modelo. Devuelve 0 en éxito, <0 si inválido. */
int mesh_open(Mesh *m, const void *buffer, uint32_t size);

typedef char wg_sa_meshvertex[(sizeof(MeshVertex) == 20) ? 1 : -1];
typedef char wg_sa_mv_color[(offsetof(MeshVertex, color) == 4) ? 1 : -1];
typedef char wg_sa_mv_normal[(offsetof(MeshVertex, nx) == 8) ? 1 : -1];
typedef char wg_sa_mv_pos[(offsetof(MeshVertex, x) == 12) ? 1 : -1];
typedef char wg_sa_hullvertex[(sizeof(HullVertex) == 6) ? 1 : -1];
typedef char wg_sa_meshparte[(sizeof(MeshParte) == 32) ? 1 : -1];
typedef char wg_sa_meshheader[(sizeof(MeshHeader) == 336) ? 1 : -1];

#endif /* WG_MESH_H */
