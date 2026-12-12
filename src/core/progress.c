/* progress.c — Progreso de la partida (ver progress.h). */
#include "progress.h"
#include <string.h>

typedef char assert_progress[(sizeof(Progress) == 56) ? 1 : -1];

void progress_init(Progress *p, int hero, const Guardado *creation, const Fusion *f,
                   const LevelMap *map, uint32_t seed) {
    memset(p, 0, sizeof(*p));
    p->magic = WG_MAGIC_PROGRESS;
    p->version = WG_VERSION_PROGRESS;
    p->hero = (uint8_t)hero;
    p->level = 1;
    p->x = map->info->start_x;
    p->y = map->info->start_y;
    p->dir = map->info->start_dir;
    p->creation = *creation;
    p->seed = seed;
    /* La lista de la fusión va ordenada por nivel. */
    int n = 0, i = 0;
    for (; i < f->num_ataques && f->ataque_nivel[i] <= 1; i++)
        if (n < WG_BATTLE_MOVES) p->moves[n++] = f->ataque_id[i];
    p->learn_next = (uint8_t)i;
}

int progress_validate(const void *buf, size_t size, const Dataset *bestiary,
                      const Dataset *attacks, const LevelMap *map) {
    const Progress *p = (const Progress *)buf;
    if (!buf || size != sizeof(Progress)) return -1;
    if (p->magic != WG_MAGIC_PROGRESS || p->version != WG_VERSION_PROGRESS) return -2;
    if (p->hero >= WG_NUM_HEROES || p->dir > DIR_RIGHT) return -3;
    int wins = 0;
    for (int i = 0; i < 16; i++) wins += (p->beaten >> i) & 1;
    if (p->beaten >> map->num_rivals) return -4;
    if (p->level != 1 + wins || p->level > WG_MAX_LEVEL) return -4;
    if (level_solid(map, p->beaten, p->x, p->y)) return -5;
    const Guardado *g = &p->creation;
    if (g->donante_a >= bestiary->count || g->donante_b >= bestiary->count) return -6;
    if (!memchr(g->nombre, '\0', sizeof(g->nombre))) return -6;
    for (int i = 0; i < WG_NUM_PARTES; i++)
        if (g->pick[i] > WG_PICK_NONE) return -6;
    int n = progress_num_moves(p);
    if (n == 0) return -7;
    for (int i = 0; i < WG_BATTLE_MOVES; i++)
        if (i < n ? !ataque_por_id(attacks, p->moves[i]) : p->moves[i] != 0) return -7;
    return 0;
}

void progress_win(Progress *p, int rival) {
    uint16_t bit = (uint16_t)(1u << rival);
    if (p->beaten & bit) return;
    p->beaten |= bit;
    if (p->level < WG_MAX_LEVEL) p->level++;
}

int progress_num_moves(const Progress *p) {
    int n = 0;
    while (n < WG_BATTLE_MOVES && p->moves[n]) n++;
    return n;
}

uint16_t progress_next_move(const Progress *p, const Fusion *f) {
    if (p->learn_next >= f->num_ataques || f->ataque_nivel[p->learn_next] > p->level) return 0;
    return f->ataque_id[p->learn_next];
}

static int deals_damage(const Dataset *attacks, uint16_t id) {
    const Ataque *a = id ? ataque_por_id(attacks, id) : NULL;
    return a && a->categoria != CAT_ESTADO && a->potencia > 0;
}

int progress_learn(Progress *p, const Fusion *f, int slot, const Dataset *attacks) {
    uint16_t id = progress_next_move(p, f);
    if (!id) return -1;
    if (slot >= 0) {
        if (slot > progress_num_moves(p) || slot >= WG_BATTLE_MOVES) return -1;
        int damage = deals_damage(attacks, id);
        for (int i = 0; i < WG_BATTLE_MOVES; i++)
            if (i != slot && deals_damage(attacks, p->moves[i])) damage = 1;
        if (!damage) return -2;
        p->moves[slot] = id;
    }
    p->learn_next++;
    return 0;
}
