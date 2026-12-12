/* battle.c — Combate por turnos (ver battle.h). Aritmética entera. */
#include "battle.h"
#include "combat.h"
#include "typechart.h"
#include <string.h>

#define CONFUSION_POWER 40   /* golpe contra sí mismo: físico, sin tipo */

typedef struct {
    BattleEvent *ev;
    int n, cap;
} EventList;

static void emit(EventList *l, const Fighter *f, int side, int type,
                 int status, int attack_id, int value, int mult10) {
    if (l->n >= l->cap) return;
    BattleEvent *e = &l->ev[l->n++];
    e->type = (uint8_t)type;
    e->side = (uint8_t)side;
    e->status = (uint8_t)status;
    e->mult10 = (uint8_t)mult10;
    e->attack_id = (uint16_t)attack_id;
    e->value = (int16_t)value;
    e->hp_after = (int16_t)f->hp;
}

static void add_move(Fighter *f, uint16_t id, const Dataset *attacks) {
    const Ataque *a = ataque_por_id(attacks, id);
    if (!a) return;
    BattleMove *m = &f->moves[f->num_moves++];
    m->attack_id = a->id;
    m->pp = m->pp_max = a->pp;
}

void fighter_init(Fighter *f, const Fusion *fu, int level, const Dataset *attacks) {
    memset(f, 0, sizeof(*f));
    memcpy(f->name, fu->nombre, sizeof(f->name));
    f->name[sizeof(f->name) - 1] = '\0';
    f->type1 = fu->tipo1;
    f->type2 = fu->tipo2;
    f->level = level < 1 ? 1 : level;
    f->hp_max = f->hp = combat_max_hp(fu->vida, f->level);
    f->atq = fu->atq; f->def = fu->def; f->vel = fu->vel; f->esp = fu->esp;
    f->status = WG_NO_STATUS;
    /* La lista de la fusión va ordenada por nivel: los primeros que ya sabe. */
    for (int i = 0; i < fu->num_ataques && f->num_moves < WG_BATTLE_MOVES; i++) {
        if (fu->ataque_nivel[i] > f->level) continue;
        add_move(f, fu->ataque_id[i], attacks);
    }
}

void fighter_set_moves(Fighter *f, const uint16_t ids[WG_BATTLE_MOVES], const Dataset *attacks) {
    f->num_moves = 0;
    for (int i = 0; i < WG_BATTLE_MOVES; i++)
        if (ids[i]) add_move(f, ids[i], attacks);
}

void fighter_restore(Fighter *f, int hp, const uint8_t pp[WG_BATTLE_MOVES]) {
    f->hp = hp < 1 ? 1 : hp > f->hp_max ? f->hp_max : hp;
    for (int i = 0; i < f->num_moves; i++)
        if (pp[i] < f->moves[i].pp_max) f->moves[i].pp = pp[i];
}

int fighter_has_pp(const Fighter *f) {
    for (int i = 0; i < f->num_moves; i++)
        if (f->moves[i].pp > 0) return 1;
    return 0;
}

void battle_init(Battle *b, const Fusion *player, int player_level,
                 const Fusion *rival, int rival_level,
                 const Dataset *attacks, const Dataset *statuses,
                 const TablaTipos *types, uint32_t seed) {
    memset(b, 0, sizeof(*b));
    b->attacks = attacks;
    b->statuses = statuses;
    b->types = types;
    rng_seed(&b->rng, seed);
    fighter_init(&b->side[WG_SIDE_PLAYER], player, player_level, attacks);
    fighter_init(&b->side[WG_SIDE_RIVAL], rival, rival_level, attacks);
    for (uint16_t i = 0; i < attacks->count; i++) {
        const Ataque *a = (const Ataque *)dataset_record(attacks, i);
        if (strcmp(a->nombre, "Embestida") == 0) { b->fallback_id = a->id; break; }
    }
}

int battle_ai_choice(Battle *b) {
    const Fighter *f = &b->side[WG_SIDE_RIVAL];
    int usable[WG_BATTLE_MOVES], n = 0;
    for (int i = 0; i < f->num_moves; i++)
        if (f->moves[i].pp > 0) usable[n++] = i;
    return n ? usable[rng_range(&b->rng, 0, n - 1)] : -1;
}

int battle_winner(const Battle *b) {
    if (b->side[WG_SIDE_RIVAL].hp <= 0) return WG_SIDE_PLAYER;
    if (b->side[WG_SIDE_PLAYER].hp <= 0) return WG_SIDE_RIVAL;
    return -1;
}

/* --- Estados --- */

static int is_major(int st) {
    return st == EST_ENVENENADO || st == EST_ENVENENADO_GRAVE || st == EST_PARALIZADO ||
           st == EST_CONGELADO || st == EST_DESHIDRATADO || st == EST_SANGRADO;
}

static int immune_to(const Battle *b, const Fighter *f, int st) {
    for (uint16_t i = 0; i < b->statuses->count; i++) {
        const Estado *e = (const Estado *)dataset_record(b->statuses, i);
        if (e->id != st) continue;
        return e->inmune_tipo != TIPO_NINGUNO &&
               (e->inmune_tipo == f->type1 || e->inmune_tipo == f->type2);
    }
    return 0;
}

/* ¿Puede `f` sufrir `st` ahora? (no inmune y sin ese estado ni otro principal) */
static int can_receive(const Battle *b, const Fighter *f, int st) {
    if (immune_to(b, f, st)) return 0;
    if (is_major(st)) return f->status == WG_NO_STATUS;
    if (st == EST_CONFUNDIDO) return f->confused_turns == 0;
    if (st == EST_ATRAPADO) return f->trapped_turns == 0;
    if (st == EST_ATURDIDO) return !f->stunned;
    return st == EST_ASUSTADO && f->atk_drops < 6;
}

/* Intenta aplicar `st` al lado `side`. Devuelve 1 si lo sufre. */
static int apply_status(Battle *b, EventList *l, int side, int st) {
    Fighter *f = &b->side[side];
    if (!can_receive(b, f, st)) { emit(l, f, side, EV_STATUS_FAIL, st, 0, 0, 0); return 0; }

    if (is_major(st)) {
        f->status = (uint8_t)st;
        f->status_turns = (st == EST_SANGRADO) ? 4 : 0;
    } else if (st == EST_CONFUNDIDO) {
        f->confused_turns = (uint8_t)rng_range(&b->rng, 2, 5);
    } else if (st == EST_ATRAPADO) {
        /* TODO: respetar la duración de cada ataque («2-4», «4» turnos). */
        f->trapped_turns = (uint8_t)rng_range(&b->rng, 2, 5);
    } else if (st == EST_ATURDIDO) {
        f->stunned = 1;
    }
    emit(l, f, side, EV_STATUS, st, 0, 0, 0);
    if (st == EST_ASUSTADO) {
        f->atk_drops++;
        emit(l, f, side, EV_ATK_DOWN, st, 0, 0, 0);
    }
    return 1;
}

/* --- Daño --- */

/* ATQ efectivo: Deshidratado lo deja a la mitad; cada nivel perdido, ×2/(2+n). */
static int effective_atq(const Fighter *f) {
    int a = f->atq;
    if (f->status == EST_DESHIDRATADO) a /= 2;
    a = a * 2 / (2 + f->atk_drops);
    return a < 1 ? 1 : a;
}

static int effective_vel(const Fighter *f) {
    return f->status == EST_PARALIZADO ? f->vel / 2 : f->vel;
}

static void take_damage(Fighter *f, int dmg) {
    f->hp -= dmg;
    if (f->hp < 0) f->hp = 0;
}

/* ¿Puede actuar este turno? Emite el motivo si no. */
static int can_act(Battle *b, EventList *l, int side) {
    Fighter *f = &b->side[side];
    if (f->stunned) {
        f->stunned = 0;
        emit(l, f, side, EV_CANT_ACT, EST_ATURDIDO, 0, 0, 0);
        return 0;
    }
    if (f->status == EST_CONGELADO) {
        if (!rng_chance(&b->rng, 20)) {
            emit(l, f, side, EV_CANT_ACT, EST_CONGELADO, 0, 0, 0);
            return 0;
        }
        f->status = WG_NO_STATUS;
        emit(l, f, side, EV_STATUS_END, EST_CONGELADO, 0, 0, 0);
    }
    if (f->status == EST_PARALIZADO && rng_chance(&b->rng, 25)) {
        emit(l, f, side, EV_CANT_ACT, EST_PARALIZADO, 0, 0, 0);
        return 0;
    }
    if (f->confused_turns) {
        if (--f->confused_turns == 0) {
            emit(l, f, side, EV_STATUS_END, EST_CONFUNDIDO, 0, 0, 0);
        } else if (rng_chance(&b->rng, 33)) {
            DamageInput in = { f->level, CONFUSION_POWER, effective_atq(f), f->def,
                               0, 10, rng_range(&b->rng, 85, 100) };
            int dmg = combat_damage(&in);
            take_damage(f, dmg);
            emit(l, f, side, EV_SELF_HIT, EST_CONFUNDIDO, 0, dmg, 10);
            return 0;
        }
    }
    return 1;
}

static void act(Battle *b, EventList *l, int side, int move) {
    Fighter *f = &b->side[side];
    Fighter *t = &b->side[!side];
    if (!can_act(b, l, side)) return;

    uint16_t id = b->fallback_id;
    if (move >= 0 && move < f->num_moves && f->moves[move].pp > 0) {
        id = f->moves[move].attack_id;
        f->moves[move].pp--;
    }
    const Ataque *a = ataque_por_id(b->attacks, id);
    if (!a) return;
    emit(l, f, side, EV_USE, 0, id, 0, 0);

    if (a->precision > 0 && !rng_chance(&b->rng, a->precision)) {
        emit(l, f, side, EV_MISS, 0, id, 0, 0);
        return;
    }

    if (a->categoria == CAT_ESTADO) {
        /* TODO: efectos de estado que no son estados alterados (subidas de stats, clima…). */
        if (a->status == WG_NO_STATUS) emit(l, f, side, EV_NO_EFFECT, 0, id, 0, 0);
        else if (rng_chance(&b->rng, a->status_chance)) apply_status(b, l, !side, a->status);
        else emit(l, t, !side, EV_STATUS_FAIL, a->status, id, 0, 0);
        return;
    }

    int phys = (a->categoria == CAT_FISICO);
    int mult = tipo_mult10_dual(b->types, a->tipo, t->type1, t->type2);
    DamageInput in = {
        f->level, a->potencia,
        phys ? effective_atq(f) : f->esp,
        phys ? t->def : t->esp,
        a->tipo == f->type1 || a->tipo == f->type2,
        mult, rng_range(&b->rng, 85, 100)
    };
    int dmg = combat_damage(&in);
    take_damage(t, dmg);
    emit(l, t, !side, EV_DAMAGE, 0, id, dmg, mult);
    if (t->hp <= 0) { emit(l, t, !side, EV_FAINT, 0, 0, 0, 0); return; }

    /* Efecto secundario: si no entra, no se avisa (es al azar). */
    if (a->status != WG_NO_STATUS && can_receive(b, t, a->status) &&
        rng_chance(&b->rng, a->status_chance))
        apply_status(b, l, !side, a->status);
}

/* Daño residual y contadores al final del turno. */
static void end_of_turn(Battle *b, EventList *l, int side) {
    Fighter *f = &b->side[side];
    if (f->hp <= 0) return;
    int dmg = 0;
    switch (f->status) {
        case EST_ENVENENADO:       dmg = f->hp_max / 8; break;
        case EST_ENVENENADO_GRAVE: f->status_turns++; dmg = f->hp_max * f->status_turns / 16; break;
        case EST_DESHIDRATADO:     dmg = f->hp_max / 16; break;
        case EST_SANGRADO:         dmg = f->hp_max / 16; break;
        default: break;
    }
    if (f->status == EST_ENVENENADO || f->status == EST_ENVENENADO_GRAVE ||
        f->status == EST_DESHIDRATADO || f->status == EST_SANGRADO) {
        if (dmg < 1) dmg = 1;
        take_damage(f, dmg);
        emit(l, f, side, EV_RESIDUAL, f->status, 0, dmg, 0);
        if (f->hp <= 0) { emit(l, f, side, EV_FAINT, 0, 0, 0, 0); return; }
        if (f->status == EST_SANGRADO && --f->status_turns == 0) {
            f->status = WG_NO_STATUS;
            emit(l, f, side, EV_STATUS_END, EST_SANGRADO, 0, 0, 0);
        }
    }
    if (f->trapped_turns) {
        dmg = f->hp_max / 16;
        if (dmg < 1) dmg = 1;
        take_damage(f, dmg);
        emit(l, f, side, EV_RESIDUAL, EST_ATRAPADO, 0, dmg, 0);
        if (f->hp <= 0) { emit(l, f, side, EV_FAINT, 0, 0, 0, 0); return; }
        if (--f->trapped_turns == 0) emit(l, f, side, EV_STATUS_END, EST_ATRAPADO, 0, 0, 0);
    }
}

int battle_turn(Battle *b, int move_player, int move_rival, BattleEvent *ev, int cap) {
    EventList l = { ev, 0, cap };
    if (battle_winner(b) >= 0) return 0;

    /* TODO: prioridad («Ataca siempre primero»). */
    int vp = effective_vel(&b->side[WG_SIDE_PLAYER]);
    int vr = effective_vel(&b->side[WG_SIDE_RIVAL]);
    int first = vp > vr ? WG_SIDE_PLAYER
              : vr > vp ? WG_SIDE_RIVAL
              : rng_range(&b->rng, 0, 1);
    int moves[2] = { move_player, move_rival };

    act(b, &l, first, moves[first]);
    if (battle_winner(b) < 0) act(b, &l, !first, moves[!first]);
    if (battle_winner(b) < 0) end_of_turn(b, &l, first);
    if (battle_winner(b) < 0) end_of_turn(b, &l, !first);
    return l.n;
}
