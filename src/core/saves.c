/* saves.c — Colección de creaciones guardadas (ver saves.h). C99 puro. */
#include "saves.h"
#include <string.h>

void guardados_init(Guardados *g) {
    g->magic = WG_MAGIC_GUARDADOS;
    g->version = WG_VERSION_GUARDADOS;
    g->count = 0;
    memset(g->items, 0, sizeof(g->items));
}

int guardados_add(Guardados *g, const Guardado *item) {
    if (g->count >= WG_GUARDADOS_MAX) return -1;
    g->items[g->count] = *item;
    return (int)g->count++;
}

/* Donante (índice de registro) que aporta la parte `p` en el guardado `x`. */
static int donante_parte(const Guardado *x, int p) {
    if (x->pick[p] == WG_PICK_NONE) return -1;
    return x->pick[p] ? x->donante_b : x->donante_a;
}

int guardados_buscar(const Guardados *g, const Guardado *clave) {
    for (int i = 0; i < (int)g->count; i++) {
        int p = 0;
        while (p < WG_NUM_PARTES &&
               donante_parte(&g->items[i], p) == donante_parte(clave, p)) p++;
        if (p == WG_NUM_PARTES) return i;
    }
    return -1;
}

void guardados_remove(Guardados *g, int i) {
    if (i < 0 || i >= (int)g->count) return;
    for (int k = i; k < (int)g->count - 1; k++)
        g->items[k] = g->items[k + 1];
    g->count--;
    memset(&g->items[g->count], 0, sizeof(Guardado));
}

int guardados_validar(const void *buf, size_t size) {
    if (!buf || size < sizeof(Guardados)) return -1;
    const Guardados *g = (const Guardados *)buf;
    if (g->magic != WG_MAGIC_GUARDADOS)   return -2;
    if (g->version != WG_VERSION_GUARDADOS) return -3;
    if (g->count > WG_GUARDADOS_MAX)      return -4;
    return 0;
}
