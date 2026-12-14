/* montaje.h — Ensambla una criatura a partir de las piezas de uno o varios
 * modelos (C99 puro, sin PSPSDK).
 *
 * Dado, para cada ranura, el modelo del donante que la aporta, calcula dónde va
 * cada pieza: la cabeza en el cuello del torso, la cola en su base, las patas
 * replicadas según la locomoción del donante de las PATAS sobre las caderas del
 * torso, y el extra según su `extra_modo`. Después recoloca el conjunto para
 * que apoye en y=0 y quede centrado en X/Z.
 *
 * Un animal normal es el caso en que las 5 ranuras usan el mismo modelo.
 * Una cabeza de otro donante más gruesa que el cuello del torso se encoge
 * (montaje_head_scale), y con ella lo que lleva encima (orejas, cuernos).
 */
#ifndef WG_MONTAJE_H
#define WG_MONTAJE_H

#include "mesh.h"
#include "gametypes.h"

#define WG_MONTAJE_MAX 16   /* torso + cabeza + 8 patas + cola + 2 extras = 13 */

typedef struct {
    const Mesh *mesh;       /* modelo del que sale la pieza */
    uint8_t     parte;      /* Parte (índice en mesh->hdr->parte) */
    uint8_t     espejo;     /* 1 = reflejada en Z */
    int8_t      padre;      /* pieza de la que cuelga (-1 = raíz): la cabeza,
                               la cola y el extra siguen al torso; un extra de
                               cabeza (orejas, cuernos) sigue a la cabeza */
    uint8_t     indice;     /* nº de copia (patas), para desfasar la animación */
    float       off[3];     /* posición del origen de la pieza, unidades de modelo */
    float       scale;      /* escala uniforme absoluta (1 salvo cabeza ajena
                               sobre un cuello fino; su extra la hereda) */
} PiezaMontada;

typedef struct {
    uint8_t      n;
    PiezaMontada pieza[WG_MONTAJE_MAX];
    float        min[3], max[3];  /* caja envolvente del conjunto (min[1] == 0) */
} Montaje;

/* `fuente` se indexa por Parte; NULL = ranura vacía. El TORSO es obligatorio.
 * Devuelve 0 en éxito, <0 si falta el torso. */
int montar(const Mesh *const fuente[WG_MESH_PARTES], Montaje *out);

/* Escala de la cabeza `cabeza` sobre el torso `torso`: 1 si son del mismo
 * modelo; si no, entre WG_HEAD_SCALE_MIN y 1 según el grosor de la junta. */
#define WG_HEAD_SCALE_MIN 0.6f
float montaje_head_scale(const Mesh *torso, const Mesh *cabeza);

/* Atajo: todas las ranuras del mismo modelo. */
int montar_animal(const Mesh *m, Montaje *out);

/* Escala a mundo para que el conjunto mida `alto` de altura. */
float montaje_escala_alto(const Montaje *m, float alto);

/* Escala a mundo para que la mayor dimensión del conjunto mida `lado`. */
float montaje_escala_lado(const Montaje *m, float lado);

/* Transformación afín 3x4 en unidades de modelo: p' = R·p + t, con R en las
 * tres primeras columnas (rotación, quizá con reflejo) y t en la cuarta. */
typedef struct { float m[3][4]; } PoseMat;

/* Pose idle en el instante `t` (segundos): respiración del torso, cabeza que
 * mira, cola que se mueve, patas/aletas/tentáculos y alas con un vaivén suave.
 * Las patas de 6/8 se abren en abanico (también en reposo: delanteras hacia
 * delante, traseras hacia atrás).
 * Devuelve, para cada pieza, su transformación completa espacio local ->
 * espacio del montaje (incluye su posición y su reflejo). En t = 0 es la pose
 * de reposo: T(off)·Espejo. Función pura, la comparten juego y visor. */
void montaje_pose(const Montaje *m, float t, PoseMat out[WG_MONTAJE_MAX]);

/* Número de triángulos que dibuja el montaje (para el presupuesto por frame):
 * malla principal, y casco del contorno cel-shading. */
int montaje_triangulos(const Montaje *m);
int montaje_triangulos_casco(const Montaje *m);

#endif /* WG_MONTAJE_H */
