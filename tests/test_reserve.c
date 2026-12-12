/* test_reserve.c — Equilibrio de la Reserva Norte: partidas simuladas con un jugador
 * sencillo (usa casi siempre su mejor golpe y se cura por debajo de media VIDA). */
#include "wg_test.h"
#include "combat.h"
#include "progress.h"

#define GAMES 600

/* % de victorias contra el primer doctor y el rival, y paradas a curarse (x10). */
typedef struct { int first, stops, rival; } Outcome;

static Dataset best, atq, apr, est;
static TablaTipos types;
static LevelMap map;

static void load(const char *path, Dataset *ds, uint32_t magic, size_t rec) {
    long n = 0;
    unsigned char *buf = wg_read_file(path, &n);
    CHECK(buf && dataset_open(ds, buf, (size_t)n, magic, (uint16_t)rec) == 0);
}

static int build(const Guardado *g, Fusion *f) {
    const Criatura *d[WG_NUM_PARTES];
    if (save_donors(g, &best, d) != 0 || fusionar(d, f) != 0) return 0;
    fusion_aprender(f, d, &apr, &atq);
    return 1;
}

/* Daño esperado de un ataque, sin azar. */
static int expected(const Fighter *me, const Fighter *foe, uint16_t id) {
    const Ataque *a = ataque_por_id(&atq, id);
    if (!a || a->categoria == CAT_ESTADO) return 0;
    int phys = a->categoria == CAT_FISICO;
    DamageInput in = { me->level, a->potencia, phys ? me->atq : me->esp, phys ? foe->def : foe->esp,
                       a->tipo == me->type1 || a->tipo == me->type2,
                       tipo_mult10_dual(&types, a->tipo, foe->type1, foe->type2), 92 };
    return combat_damage(&in) * (a->precision ? a->precision : 100);
}

static int choose(const Battle *b, Rng *r) {
    const Fighter *me = &b->side[WG_SIDE_PLAYER], *foe = &b->side[WG_SIDE_RIVAL];
    int top = -1, score = -1;
    for (int i = 0; i < me->num_moves; i++) {
        if (!me->moves[i].pp) continue;
        int s = expected(me, foe, me->moves[i].attack_id);
        if (rng_chance(r, 15)) s = 0;                    /* a veces elige mal */
        if (s > score) { score = s; top = i; }
    }
    return top;
}

static int fight(Progress *p, const Fusion *mine, const Fusion *foe, int level, Rng *r) {
    Battle b;
    BattleEvent ev[WG_BATTLE_EVENTS];
    battle_init(&b, mine, p->level, foe, level, &atq, &est, &types, rng_next(r));
    progress_load_fighter(p, &b.side[WG_SIDE_PLAYER], &atq);
    for (int t = 0; battle_winner(&b) < 0 && t < 500; t++)
        battle_turn(&b, choose(&b, r), battle_ai_choice(&b), ev, WG_BATTLE_EVENTS);
    progress_store_fighter(p, &b.side[WG_SIDE_PLAYER]);
    return battle_winner(&b) == WG_SIDE_PLAYER;
}

static void learn_all(Progress *p, const Fusion *f) {
    while (progress_next_move(p, f)) {
        int n = progress_num_moves(p), slot = n < WG_BATTLE_MOVES ? n : -1;
        for (int i = 0; slot < 0 && i < n; i++)          /* cambia uno de estado */
            if (ataque_por_id(&atq, p->moves[i])->categoria == CAT_ESTADO) slot = i;
        if (progress_learn(p, f, slot, &atq) != 0) progress_learn(p, f, -1, &atq);
    }
}

/* Simula GAMES partidas contra los doctores de la máscara `fights`; `level` es el
 * nivel con el que se llega al rival. */
static Outcome play(uint16_t fights, int level, Rng *r) {
    int won[WG_LEVEL_MAX_RIVALS + 1] = { 0 }, tried[WG_LEVEL_MAX_RIVALS + 1] = { 0 };
    int visits = 0, defeats = 0, learned = 0;
    for (int game = 0; game < GAMES; game++) {
        Guardado mine, other;
        Fusion f, foe;
        Progress p;
        save_random(r, &best, 0, WG_NUM_STARTERS - 1, &mine);
        CHECK(build(&mine, &f));
        progress_init(&p, HERO_GINA, &mine, &f, &atq, (Place){ ZONE_RESERVE, 2, 15, DIR_UP }, 1);
        for (int i = 0; i < map.num_rivals; ) {
            if (!(fights >> i & 1)) { i++; continue; }
            const LevelRival *doc = &map.rivals[i];
            if (p.hp * 2 < progress_max_hp(&p, &f)) { progress_heal(&p, &f, &atq); visits++; }
            progress_draw_foe(&p, doc, r, &best, &atq, &types, &other);
            build(&other, &foe);
            tried[i]++;
            if (!fight(&p, &f, &foe, doc->level, r)) {
                progress_defeat(&p, &f, &atq, p.at);
                defeats++;
                continue;
            }
            won[i]++;
            progress_win(&p, i++, &map, &f);
            learn_all(&p, &f);
        }
        CHECK_EQ_INT(p.level, level);
        learned += p.learn_next;
        progress_heal(&p, &f, &atq);
        save_counter(&f, WG_RIVAL_LEVEL, &best, &apr, &atq, &types, &other);
        build(&other, &foe);
        int k = WG_LEVEL_MAX_RIVALS;
        tried[k]++;
        won[k] += fight(&p, &f, &foe, WG_RIVAL_LEVEL, r);
    }
    for (int i = 0; i <= WG_LEVEL_MAX_RIVALS; i++)
        if (tried[i]) printf("  %s %2d: %3d%% de victorias\n", i < WG_LEVEL_MAX_RIVALS ? "doctor" : "rival ",
                             i + 1, won[i] * 100 / tried[i]);
    printf("  curas a media VIDA: %.1f, derrotas: %.1f por partida; ataques vistos: %.1f\n",
           (double)visits / GAMES, (double)defeats / GAMES, (double)learned / GAMES);
    return (Outcome){ won[0] * 100 / tried[0], (visits + defeats) * 10 / GAMES, won[WG_LEVEL_MAX_RIVALS] * 100 / GAMES };
}

int main(void) {
    long n = 0;
    load("data/bestiario.bin", &best, WG_MAGIC_BESTIARIO, sizeof(Criatura));
    load("data/ataques.bin", &atq, WG_MAGIC_ATAQUES, sizeof(Ataque));
    load("data/aprendizaje.bin", &apr, WG_MAGIC_APRENDIZAJE, sizeof(Aprendizaje));
    load("data/estados.bin", &est, WG_MAGIC_ESTADOS, sizeof(Estado));
    unsigned char *buf = wg_read_file("data/tipos.bin", &n);
    CHECK(buf && tipos_open(&types, buf, (size_t)n) == 0);
    buf = wg_read_file("data/reserva_norte.bin", &n);
    CHECK(buf && level_open(&map, buf, (size_t)n) == 0);

    Rng r;
    rng_seed(&r, 2026);
    Outcome all = play(0x3FF, 5, &r);
    CHECK(all.first >= 85);
    CHECK(all.stops >= 20 && all.stops <= 45);
    CHECK(all.rival >= 35 && all.rival <= 60);

    /* Esquivar es más corto, pero el rival cuesta más; aun así se le puede ganar. */
    printf("  -- esquivando a los optativos\n");
    Outcome fast = play(map.info->required, 4, &r);
    CHECK(fast.stops < all.stops);
    CHECK(fast.rival >= 25 && fast.rival < all.rival);
    WG_TEST_REPORT("reserve");
}
