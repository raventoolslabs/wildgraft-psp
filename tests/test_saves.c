/* test_saves.c — Colección de creaciones guardadas (core/saves). */
#include "saves.h"
#include <stdio.h>
#include <string.h>

static int fallos = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { printf("  FALLO linea %d: %s\n", __LINE__, #c); fallos++; } } while (0)

int main(void) {
    Guardados g;
    guardados_init(&g);
    CHECK(g.count == 0);
    CHECK(g.magic == WG_MAGIC_GUARDADOS);
    CHECK(g.version == WG_VERSION_GUARDADOS);

    Guardado it;
    memset(&it, 0, sizeof it);
    strcpy(it.nombre, "Delca");
    it.donante_a = 0; it.donante_b = 1;
    it.pick[PARTE_CABEZA] = 1; it.pick[PARTE_TORSO] = 0;

    CHECK(guardados_add(&g, &it) == 0);
    CHECK(g.count == 1);
    CHECK(strcmp(g.items[0].nombre, "Delca") == 0);
    CHECK(g.items[0].donante_b == 1);
    CHECK(g.items[0].pick[PARTE_CABEZA] == 1);

    /* Búsqueda por fusión equivalente (no por nombre ni por orden A/B). */
    Guardado q = it;
    strcpy(q.nombre, "Otro nombre");
    CHECK(guardados_buscar(&g, &q) == 0);       /* mismo reparto, otro nombre */
    q.donante_a = 1; q.donante_b = 0;           /* A/B intercambiados... */
    for (int p = 0; p < WG_NUM_PARTES; p++) q.pick[p] = (uint8_t)!it.pick[p];
    CHECK(guardados_buscar(&g, &q) == 0);       /* ...con el reparto invertido: igual */
    q.pick[PARTE_COLA] ^= 1;                    /* cambia el donante de la cola */
    CHECK(guardados_buscar(&g, &q) < 0);
    q = it; q.donante_b = 7;                    /* otro donante B */
    CHECK(guardados_buscar(&g, &q) < 0);
    q = it; q.pick[PARTE_EXTRA] = WG_PICK_NONE; /* extra desmarcado != extra de A */
    CHECK(guardados_buscar(&g, &q) < 0);

    /* Llenar hasta el tope. */
    for (int i = 1; i < WG_GUARDADOS_MAX; i++)
        CHECK(guardados_add(&g, &it) == i);
    CHECK(g.count == WG_GUARDADOS_MAX);
    CHECK(guardados_add(&g, &it) < 0);          /* llena */

    /* Borrar el primero: el resto se desplaza. */
    strcpy(g.items[1].nombre, "Segundo");
    guardados_remove(&g, 0);
    CHECK(g.count == WG_GUARDADOS_MAX - 1);
    CHECK(strcmp(g.items[0].nombre, "Segundo") == 0);
    guardados_remove(&g, 99);                   /* fuera de rango: no hace nada */
    CHECK(g.count == WG_GUARDADOS_MAX - 1);

    /* Round-trip serializado (bloque 1:1). */
    unsigned char buf[sizeof(Guardados)];
    memcpy(buf, &g, sizeof g);
    CHECK(guardados_validar(buf, sizeof buf) == 0);
    CHECK(guardados_validar(buf, 10) < 0);      /* demasiado corto */
    CHECK(guardados_validar(0, sizeof buf) < 0);
    buf[0] ^= 0xff;                             /* magic roto */
    CHECK(guardados_validar(buf, sizeof buf) < 0);

    Guardados g2;
    memcpy(&g2, &g, sizeof g);
    CHECK(g2.count == g.count);
    CHECK(strcmp(g2.items[0].nombre, "Segundo") == 0);

    printf("[saves] %d checks, %d fallos\n", checks, fallos);
    return fallos ? 1 : 0;
}
