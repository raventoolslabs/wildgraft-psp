/* test_battle.c — Combate por turnos: orden, PP, precisión, estados, KO y fusión aleatoria. */
#include "wg_test.h"
#include "../src/core/battle.h"
#include "../src/core/combat.h"
#include "../src/core/saves.h"

static Dataset best, atq, apr, est;
static TablaTipos tipos;

static const Ataque *by_name(const char *name) {
    for (uint16_t i = 0; i < atq.count; i++) {
        const Ataque *a = (const Ataque *)dataset_record(&atq, i);
        if (strcmp(a->nombre, name) == 0) return a;
    }
    return NULL;
}

/* Fusión de laboratorio a medida: stats fijas y un único ataque de nivel 1. */
static Fusion make_fusion(uint8_t t1, uint8_t t2, int vel, const char *attack) {
    Fusion f;
    memset(&f, 0, sizeof f);
    strcpy(f.nombre, "Prueba");
    f.tipo1 = t1; f.tipo2 = t2;
    f.vida = 60; f.atq = 60; f.def = 60; f.vel = (uint8_t)vel; f.esp = 60;
    f.num_ataques = 1;
    f.ataque_id[0] = by_name(attack)->id;
    f.ataque_nivel[0] = 1;
    return f;
}

static int find_event(const BattleEvent *ev, int n, int type, int side) {
    for (int i = 0; i < n; i++)
        if (ev[i].type == type && ev[i].side == side) return i;
    return -1;
}

static void load(const char *path, Dataset *ds, uint32_t magic, size_t rec) {
    long n = 0;
    unsigned char *buf = wg_read_file(path, &n);
    CHECK(buf && dataset_open(ds, buf, (size_t)n, magic, (uint16_t)rec) == 0);
}

int main(void) {
    load("data/bestiario.bin", &best, WG_MAGIC_BESTIARIO, sizeof(Criatura));
    load("data/ataques.bin", &atq, WG_MAGIC_ATAQUES, sizeof(Ataque));
    load("data/aprendizaje.bin", &apr, WG_MAGIC_APRENDIZAJE, sizeof(Aprendizaje));
    load("data/estados.bin", &est, WG_MAGIC_ESTADOS, sizeof(Estado));
    long n = 0;
    unsigned char *tbuf = wg_read_file("data/tipos.bin", &n);
    CHECK(tbuf && tipos_open(&tipos, tbuf, (size_t)n) == 0);
    CHECK(by_name("Embestida") && by_name("Mordisco") && by_name("Engaño"));

    BattleEvent ev[WG_BATTLE_EVENTS];
    Battle b;

    /* --- Luchador desde una fusión real (León cuerpo, Águila cabeza) a nivel 1 --- */
    {
        Guardado g = { "x", 0, 1, { 1, 0, 0, 0, 1 }, 0 };   /* CABEZA y EXTRA de B */
        const Criatura *d[WG_NUM_PARTES];
        CHECK_EQ_INT(save_donors(&g, &best, d), 0);
        Fusion f;
        CHECK_EQ_INT(fusionar(d, &f), 0);
        fusion_aprender(&f, d, &apr, &atq);
        Fighter fi;
        fighter_init(&fi, &f, 1, &atq);
        CHECK(fi.num_moves >= 1 && fi.num_moves <= WG_BATTLE_MOVES);
        CHECK_EQ_INT(fi.hp_max, combat_max_hp(f.vida, 1));
        CHECK_EQ_INT(fi.hp, fi.hp_max);
        CHECK_EQ_INT(fi.status, WG_NO_STATUS);
        for (int i = 0; i < fi.num_moves; i++) {
            const Ataque *a = ataque_por_id(&atq, fi.moves[i].attack_id);
            CHECK(a != NULL);
            if (a) CHECK_EQ_INT(fi.moves[i].pp, a->pp);
            int lvl = 99;
            for (int k = 0; k < f.num_ataques; k++)
                if (f.ataque_id[k] == fi.moves[i].attack_id) lvl = f.ataque_nivel[k];
            CHECK(lvl <= 1);
        }
        CHECK(save_donors(&(Guardado){ "x", 999, 0, {0}, 0 }, &best, d) < 0);
    }

    /* --- Orden por VEL y gasto de PP --- */
    {
        Fusion p = make_fusion(TIPO_DEPREDADOR, TIPO_NINGUNO, 90, "Mordisco");
        Fusion r = make_fusion(TIPO_CORAZA, TIPO_NINGUNO, 30, "Mordisco");
        battle_init(&b, &p, &r, 1, &atq, &est, &tipos, 1234);
        int pp0 = b.side[0].moves[0].pp;
        int k = battle_turn(&b, 0, 0, ev, WG_BATTLE_EVENTS);
        CHECK(k > 0);
        CHECK_EQ_INT(ev[0].type, EV_USE);
        CHECK_EQ_INT(ev[0].side, WG_SIDE_PLAYER);   /* el más rápido actúa antes */
        CHECK_EQ_INT(b.side[0].moves[0].pp, pp0 - 1);
        int d = find_event(ev, k, EV_DAMAGE, WG_SIDE_RIVAL);
        CHECK(d >= 0);
        if (d >= 0) CHECK_EQ_INT(ev[d].hp_after, b.side[1].hp_max - ev[d].value);

        /* Paralizado: VEL a la mitad -> el rival pasa delante (90/2 < 50). */
        r = make_fusion(TIPO_CORAZA, TIPO_NINGUNO, 50, "Mordisco");
        battle_init(&b, &p, &r, 1, &atq, &est, &tipos, 99);
        b.side[0].status = EST_PARALIZADO;
        k = battle_turn(&b, 0, 0, ev, WG_BATTLE_EVENTS);
        CHECK_EQ_INT(ev[0].side, WG_SIDE_RIVAL);
    }

    /* --- KO: el turno se corta y hay ganador --- */
    {
        Fusion p = make_fusion(TIPO_DEPREDADOR, TIPO_NINGUNO, 90, "Mordisco");
        Fusion r = make_fusion(TIPO_CORAZA, TIPO_NINGUNO, 30, "Mordisco");
        battle_init(&b, &p, &r, 1, &atq, &est, &tipos, 7);
        b.side[1].hp = 1;
        int k = battle_turn(&b, 0, 0, ev, WG_BATTLE_EVENTS);
        CHECK_EQ_INT(battle_winner(&b), WG_SIDE_PLAYER);
        CHECK_EQ_INT(ev[k - 1].type, EV_FAINT);
        CHECK_EQ_INT(ev[k - 1].side, WG_SIDE_RIVAL);
        CHECK_EQ_INT(find_event(ev, k, EV_USE, WG_SIDE_RIVAL), -1);
        CHECK_EQ_INT(battle_turn(&b, 0, 0, ev, WG_BATTLE_EVENTS), 0);
    }

    /* --- Veneno: 1/8 de la VIDA máx. al final del turno --- */
    {
        Fusion p = make_fusion(TIPO_DEPREDADOR, TIPO_NINGUNO, 90, "Engaño");
        Fusion r = make_fusion(TIPO_CORAZA, TIPO_NINGUNO, 30, "Engaño");
        battle_init(&b, &p, &r, 1, &atq, &est, &tipos, 5);
        b.side[1].hp = b.side[1].hp_max = 80;
        b.side[1].status = EST_ENVENENADO;
        int k = battle_turn(&b, 0, 0, ev, WG_BATTLE_EVENTS);
        int i = find_event(ev, k, EV_RESIDUAL, WG_SIDE_RIVAL);
        CHECK(i >= 0);
        if (i >= 0) { CHECK_EQ_INT(ev[i].value, 10); CHECK_EQ_INT(ev[i].status, EST_ENVENENADO); }
    }

    /* --- Inmunidad: Engaño (Confundido) no afecta a un tipo Ingenio --- */
    {
        Fusion p = make_fusion(TIPO_DEPREDADOR, TIPO_NINGUNO, 90, "Engaño");
        Fusion r = make_fusion(TIPO_CORAZA, TIPO_INGENIO, 30, "Mordisco");
        battle_init(&b, &p, &r, 1, &atq, &est, &tipos, 3);
        int k = battle_turn(&b, 0, 0, ev, WG_BATTLE_EVENTS);
        CHECK(find_event(ev, k, EV_STATUS_FAIL, WG_SIDE_RIVAL) >= 0);
        CHECK_EQ_INT(b.side[1].confused_turns, 0);

        r = make_fusion(TIPO_CORAZA, TIPO_NINGUNO, 30, "Mordisco");
        battle_init(&b, &p, &r, 1, &atq, &est, &tipos, 3);
        k = battle_turn(&b, 0, 0, ev, WG_BATTLE_EVENTS);
        int i = find_event(ev, k, EV_STATUS, WG_SIDE_RIVAL);
        CHECK(i >= 0);
        if (i >= 0) CHECK_EQ_INT(ev[i].status, EST_CONFUNDIDO);
    }

    /* --- Congelado: nunca ataca sin descongelarse antes; casi siempre pierde el turno --- */
    {
        Fusion p = make_fusion(TIPO_DEPREDADOR, TIPO_NINGUNO, 90, "Mordisco");
        Fusion r = make_fusion(TIPO_CORAZA, TIPO_NINGUNO, 30, "Mordisco");
        int lost = 0;
        for (uint32_t seed = 1; seed <= 200; seed++) {
            battle_init(&b, &p, &r, 1, &atq, &est, &tipos, seed);
            b.side[1].hp = b.side[1].hp_max = 200;
            b.side[1].status = EST_CONGELADO;
            int k = battle_turn(&b, 0, 0, ev, WG_BATTLE_EVENTS);
            int use = find_event(ev, k, EV_USE, WG_SIDE_RIVAL);
            if (use >= 0) CHECK(find_event(ev, k, EV_STATUS_END, WG_SIDE_RIVAL) >= 0);
            else { CHECK(find_event(ev, k, EV_CANT_ACT, WG_SIDE_RIVAL) >= 0); lost++; }
        }
        CHECK(lost > 120 && lost < 190);   /* ~80 % */
    }

    /* --- IA: nunca elige sin PP; sin PP en nada usa el comodín --- */
    {
        Fusion p = make_fusion(TIPO_DEPREDADOR, TIPO_NINGUNO, 90, "Mordisco");
        battle_init(&b, &p, &p, 1, &atq, &est, &tipos, 11);
        b.side[1].num_moves = 2;
        b.side[1].moves[1] = b.side[1].moves[0];
        b.side[1].moves[0].pp = 0;
        for (int i = 0; i < 50; i++) CHECK_EQ_INT(battle_ai_choice(&b), 1);
        b.side[1].moves[1].pp = 0;
        CHECK(!fighter_has_pp(&b.side[1]));
        CHECK_EQ_INT(battle_ai_choice(&b), -1);
        int k = battle_turn(&b, 0, -1, ev, WG_BATTLE_EVENTS);
        int u = find_event(ev, k, EV_USE, WG_SIDE_RIVAL);
        if (u >= 0) CHECK_EQ_INT(ev[u].attack_id, by_name("Embestida")->id);
    }

    /* --- Fusión aleatoria y combates completos IA contra IA --- */
    {
        int ok = 1, ended = 1, deterministic = 1;
        for (uint32_t seed = 1; seed <= 2000; seed++) {
            Rng r;
            rng_seed(&r, seed);
            Guardado g[2];
            Fusion f[2];
            for (int s = 0; s < 2; s++) {
                save_random(&r, &best, &g[s]);
                unsigned int used = 0;
                for (int q = 0; q < WG_NUM_PARTES; q++) used |= 1u << g[s].pick[q];
                if ((used & 3u) != 3u) ok = 0;   /* aportan los dos donantes */
                const Criatura *d[WG_NUM_PARTES];
                if (g[s].donante_a == g[s].donante_b || g[s].donante_b >= best.count ||
                    g[s].pick[PARTE_TORSO] == WG_PICK_NONE ||
                    g[s].pick[PARTE_CABEZA] == WG_PICK_NONE ||
                    save_donors(&g[s], &best, d) != 0 || fusionar(d, &f[s]) != 0) ok = 0;
                fusion_aprender(&f[s], d, &apr, &atq);
            }
            if (!ok) break;
            Battle b2;
            battle_init(&b, &f[0], &f[1], 1, &atq, &est, &tipos, seed);
            battle_init(&b2, &f[0], &f[1], 1, &atq, &est, &tipos, seed);
            int turns = 0;
            while (battle_winner(&b) < 0 && turns < 300) {
                Rng pick = b.rng;   /* el jugador elige como la IA, sin alterar b.rng */
                int mp = -1;
                if (fighter_has_pp(&b.side[0]))
                    do { mp = rng_range(&pick, 0, b.side[0].num_moves - 1); }
                    while (b.side[0].moves[mp].pp == 0);
                int mr = battle_ai_choice(&b);
                int mr2 = battle_ai_choice(&b2);
                BattleEvent e2[WG_BATTLE_EVENTS];
                int k = battle_turn(&b, mp, mr, ev, WG_BATTLE_EVENTS);
                int k2 = battle_turn(&b2, mp, mr2, e2, WG_BATTLE_EVENTS);
                if (k != k2 || memcmp(ev, e2, sizeof(BattleEvent) * (size_t)k) != 0) deterministic = 0;
                for (int s = 0; s < 2; s++)
                    if (b.side[s].hp < 0 || b.side[s].hp > b.side[s].hp_max) ok = 0;
                turns++;
            }
            if (battle_winner(&b) < 0) ended = 0;
        }
        CHECK(ok);
        CHECK(ended);
        CHECK(deterministic);
    }

    WG_TEST_REPORT("battle");
}
