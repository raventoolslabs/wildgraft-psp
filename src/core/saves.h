/* saves.h — Creaciones guardadas (fusiones). C99 puro, testeable en PC.
 *
 * Un guardado almacena lo mínimo para RECONSTRUIR la fusión en el Telar:
 * el nombre que le puso el jugador, los dos donantes (por índice de registro del
 * bestiario) y el reparto de las 5 partes entre A y B. Se serializa 1:1 como un
 * bloque con cabecera (magic/version/count) en `ms0:/PSP/GAME/wildgraft/saves.bin`.
 */
#ifndef WG_SAVES_H
#define WG_SAVES_H

#include <stdint.h>
#include <stddef.h>
#include "creature.h"   /* WG_NUM_PARTES */
#include "rng.h"
#include "typechart.h"

#define WG_GUARDADOS_MAX       20
#define WG_GUARDADO_NOMBRE_CAP 16    /* 12 visibles + terminador + margen */
#define WG_MAGIC_GUARDADOS     0x31474757u  /* "WGG1" (little-endian) */
#define WG_VERSION_GUARDADOS   2    /* 2: bestiario renumerado (20 animales) */

typedef struct {
    char     nombre[WG_GUARDADO_NOMBRE_CAP]; /* ASCII, terminado en '\0' */
    uint16_t donante_a, donante_b;           /* índices de registro del bestiario */
    uint8_t  pick[WG_NUM_PARTES];            /* 0 = A, 1 = B, WG_PICK_NONE = vacía */
    uint8_t  _pad;                           /* alineación estable (2) */
} Guardado;                                  /* 26 bytes */

typedef struct {
    uint32_t magic;
    uint16_t version;
    uint16_t count;
    Guardado items[WG_GUARDADOS_MAX];
} Guardados;

/* Deja la colección vacía y con cabecera válida. */
void guardados_init(Guardados *g);

/* Añade `item` al final. Devuelve el índice (0..) o <0 si está llena. */
int  guardados_add(Guardados *g, const Guardado *item);

/* Busca un guardado que produzca la MISMA fusión que `clave`: mismo donante en
 * cada una de las 5 partes (da igual el nombre y el orden A/B: A=Delfín,B=Lobo
 * con cabeza de B equivale a A=Lobo,B=Delfín con cabeza de A). Devuelve su
 * índice o -1 si no hay ninguno. */
int  guardados_buscar(const Guardados *g, const Guardado *clave);

/* Borra el guardado `i` (desplaza los siguientes). */
void guardados_remove(Guardados *g, int i);

/* ¿Es `buf` (de `size` bytes) un blob de guardados válido? 0 = sí, <0 = no
 * (tamaño/magic/version/count). Úsalo al cargar el fichero antes de usarlo. */
int  guardados_validar(const void *buf, size_t size);

/* Donantes por Parte del guardado `g` (NULL = ranura vacía). Devuelve <0 si
 * algún índice de donante se sale del bestiario. */
int  save_donors(const Guardado *g, const Dataset *bestiario,
                 const Criatura *out[WG_NUM_PARTES]);

/* Reparto al azar: dos donantes distintos del tramo first..last del bestiario y, en cada ranura, uno de los que
 * tienen esa parte (vacía solo si ninguno la tiene). La cabeza y el
 * torso son siempre de donantes distintos. Sin nombre. */
void save_random(Rng *r, const Dataset *bestiario, int first, int last, Guardado *out);

/* Mayor eficacia (×10) contra `to` de los ataques de daño de `ids` (n, 0 = hueco). */
int  best_hit(const uint16_t *ids, int n, const Fusion *to, const Dataset *ataques, const TablaTipos *tipos);

/* Fusión antagónica de `f`: la que a nivel `level` ya sabe un ataque ×2 contra
 * ella, no sufre ninguno ×2 de ella y tiene la suma de stats más parecida, por ese
 * orden. Determinista. Devuelve 1, o 0 si ninguna le pega ×2 (`out` es entonces la
 * mejor de las demás). */
int  save_counter(const Fusion *f, int level, const Dataset *bestiario, const Dataset *aprendizaje,
                  const Dataset *ataques, const TablaTipos *tipos, Guardado *out);

#endif /* WG_SAVES_H */
