/* progress.c — Progreso de la partida (ver progress.h). */
#include "progress.h"
#include "combat.h"
#include <string.h>

typedef char assert_progress[(sizeof(Progress) == 64) ? 1 : -1];

int progress_xp_for_level(int level) {
    return 10 * level * (level - 1);
}

int progress_level_for_xp(int xp) {
    int level = 1;
    while (level < WG_MAX_LEVEL && xp >= progress_xp_for_level(level + 1)) level++;
    return level;
}

int progress_max_hp(const Progress *p, const Fusion *f) {
    return combat_max_hp(f->vida, p->level);
}

int progress_after(const Progress *p, int map) {
    return map != ZONE_TICKETS || p->rival == RIVAL_BEATEN;
}

static uint8_t max_pp(const Dataset *attacks, uint16_t id) {
    const Ataque *a = id ? ataque_por_id(attacks, id) : NULL;
    return a ? a->pp : 0;
}

void progress_init(Progress *p, int hero, const Guardado *creation, const Fusion *f,
                   const Dataset *attacks, Place at, uint32_t seed) {
    memset(p, 0, sizeof(*p));
    p->magic = WG_MAGIC_PROGRESS;
    p->version = WG_VERSION_PROGRESS;
    p->hero = (uint8_t)hero;
    p->level = 1;
    p->at = at;
    p->creation = *creation;
    p->seed = seed;
    /* La lista de la fusión va ordenada por nivel. */
    int n = 0, i = 0;
    for (; i < f->num_ataques && f->ataque_nivel[i] <= 1; i++)
        if (n < WG_BATTLE_MOVES) p->moves[n++] = f->ataque_id[i];
    p->learn_next = (uint8_t)i;
    progress_heal(p, f, attacks);
}

int progress_validate(const void *buf, size_t size, const Dataset *bestiary,
                      const Dataset *attacks, const Town *town, const LevelMap *reserve) {
    const Progress *p = (const Progress *)buf;
    if (!buf || size != sizeof(Progress)) return -1;
    if (p->magic != WG_MAGIC_PROGRESS || p->version != WG_VERSION_PROGRESS) return -2;
    if (p->hero >= WG_NUM_HEROES || p->at.dir > DIR_RIGHT) return -3;

    if (p->beaten >> reserve->num_rivals || p->rival > RIVAL_BEATEN) return -4;
    int xp = p->rival == RIVAL_BEATEN ? WG_RIVAL_XP : 0;
    for (int i = 0; i < reserve->num_rivals; i++)
        if (p->beaten >> i & 1) xp += reserve->rivals[i].xp;
    if (p->xp != xp || p->level != progress_level_for_xp(xp)) return -4;

    int open = level_exit_open(reserve, p->beaten);
    if ((p->rival != RIVAL_UNMET || p->at.zone == ZONE_TICKETS) && !open) return -5;
    if (p->at.zone >= WG_NUM_ZONES) return -5;
    if (p->at.zone == ZONE_RESERVE ? level_solid(reserve, p->beaten, p->at.x, p->at.y)
        : town_solid(town, p->at.zone, progress_after(p, p->at.zone), p->at.x, p->at.y)) return -5;

    const Guardado *g = &p->creation;
    if (!memchr(g->nombre, '\0', sizeof(g->nombre))) return -6;
    for (int i = 0; i < WG_NUM_PARTES; i++)
        if (g->pick[i] > WG_PICK_NONE) return -6;
    const Criatura *d[WG_NUM_PARTES];
    Fusion f;
    if (save_donors(g, bestiary, d) != 0 || fusionar(d, &f) != 0) return -6;
    if (p->hp < 1 || p->hp > progress_max_hp(p, &f)) return -7;

    int n = progress_num_moves(p);
    if (n == 0) return -8;
    for (int i = 0; i < WG_BATTLE_MOVES; i++) {
        if (i < n ? !ataque_por_id(attacks, p->moves[i]) : p->moves[i] != 0) return -8;
        if (p->pp[i] > max_pp(attacks, p->moves[i])) return -8;
    }
    return 0;
}

int progress_draw_foe(const Progress *p, const LevelRival *doctor, Rng *r, const Dataset *bestiary,
                      const Dataset *attacks, const TablaTipos *types, Guardado *out) {
    for (int tries = 0; tries < 32; tries++) {
        const Criatura *d[WG_NUM_PARTES];
        Fusion f;
        save_random(r, bestiary, doctor->first, doctor->last, out);
        if (save_donors(out, bestiary, d) != 0 || fusionar(d, &f) != 0) return -1;
        if (best_hit(p->moves, WG_BATTLE_MOVES, &f, attacks, types) >= 10) break;
    }
    return 0;
}

void progress_load_fighter(const Progress *p, Fighter *f, const Dataset *attacks) {
    fighter_set_moves(f, p->moves, attacks);
    fighter_restore(f, p->hp, p->pp);
}

void progress_store_fighter(Progress *p, const Fighter *f) {
    p->hp = (uint16_t)(f->hp < 1 ? 1 : f->hp);
    for (int i = 0; i < WG_BATTLE_MOVES; i++)
        p->pp[i] = i < f->num_moves ? f->moves[i].pp : 0;
}

int progress_win(Progress *p, int foe, const LevelMap *reserve, const Fusion *f) {
    int xp, before = progress_max_hp(p, f);
    if (foe == WG_FOE_RIVAL) {
        if (p->rival == RIVAL_BEATEN) return 0;
        p->rival = RIVAL_BEATEN;
        xp = WG_RIVAL_XP;
    } else {
        uint16_t bit = (uint16_t)(1u << foe);
        if (p->beaten & bit) return 0;
        p->beaten |= bit;
        xp = reserve->rivals[foe].xp;
    }
    p->xp = (uint16_t)(p->xp + xp);
    p->level = (uint8_t)progress_level_for_xp(p->xp);
    p->hp = (uint16_t)(p->hp + progress_max_hp(p, f) - before);
    return xp;
}

int progress_healthy(const Progress *p, const Fusion *f, const Dataset *attacks) {
    for (int i = 0; i < WG_BATTLE_MOVES; i++)
        if (p->pp[i] < max_pp(attacks, p->moves[i])) return 0;
    return p->hp >= progress_max_hp(p, f);
}

void progress_heal(Progress *p, const Fusion *f, const Dataset *attacks) {
    p->hp = (uint16_t)progress_max_hp(p, f);
    for (int i = 0; i < WG_BATTLE_MOVES; i++)
        p->pp[i] = max_pp(attacks, p->moves[i]);
}

void progress_defeat(Progress *p, const Fusion *f, const Dataset *attacks, Place bed) {
    progress_heal(p, f, attacks);
    p->at = bed;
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
        p->pp[slot] = max_pp(attacks, id);
    }
    p->learn_next++;
    return 0;
}
