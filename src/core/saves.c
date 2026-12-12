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

int save_donors(const Guardado *g, const Dataset *bestiario,
                const Criatura *out[WG_NUM_PARTES]) {
    if (g->donante_a >= bestiario->count || g->donante_b >= bestiario->count) return -1;
    const Criatura *a = (const Criatura *)dataset_record(bestiario, g->donante_a);
    const Criatura *b = (const Criatura *)dataset_record(bestiario, g->donante_b);
    for (int p = 0; p < WG_NUM_PARTES; p++)
        out[p] = g->pick[p] == WG_PICK_NONE ? NULL : (g->pick[p] ? b : a);
    return 0;
}

void save_random(Rng *r, const Dataset *bestiario, int first, int last, Guardado *out) {
    memset(out, 0, sizeof(*out));
    if (last >= bestiario->count) last = bestiario->count - 1;
    if (first > last) first = last;
    int n = last - first + 1, a0 = rng_range(r, 0, n - 1);
    out->donante_a = (uint16_t)(first + a0);
    out->donante_b = (uint16_t)(first + (n > 1 ? (a0 + rng_range(r, 1, n - 1)) % n : 0));
    const Criatura *a = (const Criatura *)dataset_record(bestiario, out->donante_a);
    const Criatura *b = (const Criatura *)dataset_record(bestiario, out->donante_b);
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        int opts = fusion_slot_options(a, b, p);
        out->pick[p] = (uint8_t)(opts == 3 ? rng_range(r, 0, 1)
                               : opts == 1 ? 0 : opts == 2 ? 1 : WG_PICK_NONE);
    }
    /* Cabeza y torso (los tienen todos) de donantes distintos: con los dos del
     * mismo, la fusión se ve y se llama como un animal puro. */
    out->pick[PARTE_CABEZA] = (uint8_t)!out->pick[PARTE_TORSO];
}

int best_hit(const uint16_t *ids, int n, const Fusion *to, const Dataset *ataques, const TablaTipos *tipos) {
    int best = 0;
    for (int i = 0; i < n; i++) {
        const Ataque *a = ids[i] ? ataque_por_id(ataques, ids[i]) : NULL;
        if (!a || a->categoria == CAT_ESTADO || !a->potencia) continue;
        int mult = tipo_mult10_dual(tipos, a->tipo, to->tipo1, to->tipo2);
        if (mult > best) best = mult;
    }
    return best;
}

/* Ataques que la fusión ya sabe a `level` (la lista va ordenada por nivel). */
static int known_moves(const Fusion *f, int level) {
    int n = 0;
    while (n < f->num_ataques && f->ataque_nivel[n] <= level) n++;
    return n;
}

static int stat_total(const Fusion *f) {
    return f->vida + f->atq + f->def + f->vel + f->esp;
}

int save_counter(const Fusion *f, int level, const Dataset *bestiario, const Dataset *aprendizaje,
                 const Dataset *ataques, const TablaTipos *tipos, Guardado *out) {
    int best[3] = { -1, 0, 0 };              /* pega ×2, golpe que recibe, diferencia de stats */
    Guardado g;
    memset(&g, 0, sizeof g);
    memset(out, 0, sizeof *out);
    /* A pone el torso y B la cabeza; `bits` reparte las otras tres partes. */
    for (int a = 0; a < bestiario->count; a++)
        for (int b = 0; b < bestiario->count; b++) {
            if (a == b) continue;
            const Criatura *ca = (const Criatura *)dataset_record(bestiario, (uint16_t)a);
            const Criatura *cb = (const Criatura *)dataset_record(bestiario, (uint16_t)b);
            g.donante_a = (uint16_t)a;
            g.donante_b = (uint16_t)b;
            g.pick[PARTE_TORSO] = 0;
            g.pick[PARTE_CABEZA] = 1;
            for (int bits = 0; bits < 8; bits++) {
                static const uint8_t FREE[3] = { PARTE_PATAS, PARTE_COLA, PARTE_EXTRA };
                int repeated = 0;
                for (int k = 0; k < 3; k++) {
                    int want = (bits >> k) & 1, opts = fusion_slot_options(ca, cb, FREE[k]);
                    if (opts != 3 && want) repeated = 1;         /* sin elección: ya contada */
                    g.pick[FREE[k]] = (uint8_t)fusion_slot_pick(ca, cb, FREE[k], want, 0);
                }
                const Criatura *d[WG_NUM_PARTES];
                Fusion c;
                if (repeated || save_donors(&g, bestiario, d) != 0 || fusionar(d, &c) != 0) continue;
                fusion_aprender(&c, d, aprendizaje, ataques);
                int moves = known_moves(&c, level);            /* en combate usa los 4 primeros */
                int hits = best_hit(c.ataque_id, moves < 4 ? moves : 4, f, ataques, tipos) >= 20;
                int taken = best_hit(f->ataque_id, known_moves(f, level), &c, ataques, tipos);
                if (taken < 10) taken = 10;                      /* resistirlo todo la haría invencible */
                int diff = stat_total(&c) - stat_total(f);
                if (diff < 0) diff = -diff;
                if (hits < best[0] || (hits == best[0] &&
                    (taken > best[1] || (taken == best[1] && diff >= best[2])))) continue;
                best[0] = hits;
                best[1] = taken;
                best[2] = diff;
                *out = g;
            }
        }
    return best[0] > 0;
}
