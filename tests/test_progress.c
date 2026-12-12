/* test_progress.c — Experiencia, VIDA y PP entre combates, aprendizaje y validación del guardado. */
#include "wg_test.h"
#include "progress.h"

static Dataset best, atq, apr;
static LevelMap map;
static Town town;
static const Guardado g = { "Prueba", 0, 1, { 1, 0, 0, 0, 1 }, 0 };
static const Place start = { ZONE_RESERVE, 2, 15, DIR_UP };

static uint16_t id_of(const char *name) {
    for (uint16_t i = 0; i < atq.count; i++) {
        const Ataque *a = (const Ataque *)dataset_record(&atq, i);
        if (strcmp(a->nombre, name) == 0) return a->id;
    }
    return 0;
}

static void add(Fusion *f, const char *name, int level) {
    f->ataque_id[f->num_ataques] = id_of(name);
    f->ataque_nivel[f->num_ataques++] = (uint8_t)level;
}

static void *load(const char *path, long *n) {
    void *buf = wg_read_file(path, n);
    CHECK(buf != NULL);
    return buf;
}

static int valid(const Progress *p) {
    return progress_validate(p, sizeof *p, &best, &atq, &town, &map) == 0;
}

int main(void) {
    static const char *const MAPS[TOWN_NUM_MAPS] = { "data/isla_coral.bin", "data/telar_coral.bin", "data/taquilla_norte.bin",
                                                      "data/entrada_norte.bin" };
    long n = 0;
    void *b = load("data/bestiario.bin", &n);
    CHECK(dataset_open(&best, b, (size_t)n, WG_MAGIC_BESTIARIO, sizeof(Criatura)) == 0);
    b = load("data/ataques.bin", &n);
    CHECK(dataset_open(&atq, b, (size_t)n, WG_MAGIC_ATAQUES, sizeof(Ataque)) == 0);
    b = load("data/aprendizaje.bin", &n);
    CHECK(dataset_open(&apr, b, (size_t)n, WG_MAGIC_APRENDIZAJE, sizeof(Aprendizaje)) == 0);
    b = load("data/reserva_norte.bin", &n);
    CHECK(level_open(&map, b, (size_t)n) == 0);
    b = load("data/town.bin", &n);
    CHECK(town_open(&town, b, (size_t)n) == 0);
    for (int i = 0; i < TOWN_NUM_MAPS; i++) {
        b = load(MAPS[i], &n);
        CHECK(level_open(&town.maps[i], b, (size_t)n) == 0);
    }

    /* --- Curva de experiencia: nivel 5 exacto tras los 10 doctores --- */
    CHECK_EQ_INT(progress_level_for_xp(0), 1);
    CHECK_EQ_INT(progress_level_for_xp(19), 1);
    CHECK_EQ_INT(progress_level_for_xp(20), 2);
    CHECK_EQ_INT(progress_level_for_xp(199), 4);
    CHECK_EQ_INT(progress_level_for_xp(200), 5);
    CHECK_EQ_INT(progress_level_for_xp(65535), WG_MAX_LEVEL);

    const Criatura *d[WG_NUM_PARTES];
    Fusion f;
    Progress p;
    CHECK(save_donors(&g, &best, d) == 0 && fusionar(d, &f) == 0);
    fusion_aprender(&f, d, &apr, &atq);
    progress_init(&p, HERO_BRIAN, &g, &f, &atq, start, 77);
    CHECK_EQ_INT(p.level, 1);
    CHECK_EQ_INT(p.hp, progress_max_hp(&p, &f));
    CHECK(progress_healthy(&p, &f, &atq));
    CHECK(valid(&p));
    static const int LEVEL_AFTER[10] = { 2, 2, 3, 3, 3, 4, 4, 4, 4, 5 };
    for (int i = 0; i < 10; i++) {
        int missing = progress_max_hp(&p, &f) - 3;
        p.hp = 3;
        CHECK_EQ_INT(progress_win(&p, i, &map, &f), 20);
        CHECK_EQ_INT(p.level, LEVEL_AFTER[i]);
        CHECK_EQ_INT(progress_max_hp(&p, &f) - p.hp, missing);   /* sube con la máxima, no se rellena */
        CHECK(valid(&p));
        CHECK_EQ_INT(progress_win(&p, i, &map, &f), 0);          /* repetido: no cuenta */
    }
    CHECK_EQ_INT(p.xp, 200);
    CHECK(level_exit_open(&map, p.beaten));
    CHECK_EQ_INT(progress_win(&p, WG_FOE_RIVAL, &map, &f), WG_RIVAL_XP);
    CHECK_EQ_INT(progress_win(&p, WG_FOE_RIVAL, &map, &f), 0);
    CHECK_EQ_INT(p.level, 5);
    CHECK(valid(&p));

    /* --- Esquivando a los optativos se llega al rival con un nivel menos --- */
    Progress fast;
    progress_init(&fast, HERO_BRIAN, &g, &f, &atq, start, 77);
    fast.at = (Place){ ZONE_TICKETS, 13, 5, DIR_LEFT };
    for (int i = 0; i < map.num_rivals; i++) {
        if (!(map.info->required >> i & 1)) continue;
        CHECK(!valid(&fast));
        progress_win(&fast, i, &map, &f);
    }
    CHECK_EQ_INT(fast.level, 4);
    CHECK(valid(&fast));

    /* --- VIDA y PP pasan de un combate a otro; los estados, no --- */
    Fighter ft;
    fighter_init(&ft, &f, p.level, &atq);
    progress_load_fighter(&p, &ft, &atq);
    CHECK_EQ_INT(ft.hp, p.hp);
    ft.hp = 7; ft.moves[0].pp = 2; ft.status = EST_ENVENENADO;
    progress_store_fighter(&p, &ft);
    CHECK_EQ_INT(p.hp, 7);
    CHECK_EQ_INT(p.pp[0], 2);
    fighter_init(&ft, &f, p.level, &atq);
    progress_load_fighter(&p, &ft, &atq);
    CHECK_EQ_INT(ft.hp, 7);
    CHECK_EQ_INT(ft.moves[0].pp, 2);
    CHECK_EQ_INT(ft.status, WG_NO_STATUS);

    /* --- Curar y perder --- */
    CHECK(!progress_healthy(&p, &f, &atq));
    p.hp = (uint16_t)progress_max_hp(&p, &f);
    CHECK(!progress_healthy(&p, &f, &atq));                      /* faltan PP */
    progress_heal(&p, &f, &atq);
    CHECK(progress_healthy(&p, &f, &atq));
    Progress before = p;
    int x, y, dir;
    CHECK(level_beside(&town.maps[ZONE_LAB], CELL_HEALER, &x, &y, &dir));
    p.hp = 1; p.pp[0] = 0;
    progress_defeat(&p, &f, &atq, (Place){ ZONE_LAB, (uint8_t)x, (uint8_t)y, (uint8_t)dir });
    CHECK(progress_healthy(&p, &f, &atq) && p.at.zone == ZONE_LAB);
    CHECK(p.xp == before.xp && p.beaten == before.beaten && p.level == before.level);
    CHECK(valid(&p));

    /* --- Cuatro huecos ocupados y dos ataques nuevos en el mismo nivel --- */
    memset(&f, 0, sizeof f);
    f.vida = 70;
    add(&f, "Mordisco", 1); add(&f, "Arena", 1); add(&f, "Observar", 1); add(&f, "Camuflaje", 1);
    add(&f, "Rugido", 3); add(&f, "Toxina", 3); add(&f, "Acecho", 14);
    for (int i = 0; i < f.num_ataques; i++) CHECK(f.ataque_id[i] != 0);
    progress_init(&p, HERO_BRIAN, &g, &f, &atq, start, 77);
    CHECK_EQ_INT(progress_num_moves(&p), 4);
    CHECK_EQ_INT(progress_next_move(&p, &f), 0);
    CHECK_EQ_INT(progress_learn(&p, &f, 0, &atq), -1);
    for (int i = 0; i < 3; i++) progress_win(&p, i, &map, &f);
    CHECK_EQ_INT(progress_next_move(&p, &f), id_of("Rugido"));
    CHECK(progress_learn(&p, &f, 0, &atq) < 0);   /* Mordisco es el único de daño */
    CHECK_EQ_INT(p.moves[0], id_of("Mordisco"));
    p.pp[1] = 0;
    CHECK_EQ_INT(progress_learn(&p, &f, 1, &atq), 0);
    CHECK_EQ_INT(p.moves[1], id_of("Rugido"));
    CHECK_EQ_INT(p.pp[1], ataque_por_id(&atq, p.moves[1])->pp);  /* llega con los PP llenos */
    CHECK_EQ_INT(progress_next_move(&p, &f), id_of("Toxina"));
    CHECK_EQ_INT(progress_learn(&p, &f, -1, &atq), 0);           /* no aprenderlo */
    CHECK_EQ_INT(progress_next_move(&p, &f), 0);

    /* --- Con hueco libre --- */
    memset(&f, 0, sizeof f);
    f.vida = 70;
    add(&f, "Mordisco", 1); add(&f, "Arena", 1); add(&f, "Rugido", 3);
    progress_init(&p, HERO_GINA, &g, &f, &atq, start, 1);
    CHECK_EQ_INT(progress_num_moves(&p), 2);
    for (int i = 0; i < 3; i++) progress_win(&p, i, &map, &f);
    CHECK_EQ_INT(progress_learn(&p, &f, 3, &atq), -1);   /* dejaría un hueco en medio */
    CHECK_EQ_INT(progress_learn(&p, &f, 2, &atq), 0);
    CHECK_EQ_INT(progress_num_moves(&p), 3);
    p.hp = 5;

    /* --- Guardados manipulados --- */
    CHECK(valid(&p));
    CHECK(progress_validate(&p, sizeof p - 1, &best, &atq, &town, &map) < 0);
    Progress q;
    q = p; q.magic ^= 1;               CHECK(!valid(&q));
    q = p; q.version = 2;              CHECK(!valid(&q));
    q = p; q.hero = 9;                 CHECK(!valid(&q));
    q = p; q.level = 40;               CHECK(!valid(&q));
    q = p; q.xp = 200; q.level = 5;    CHECK(!valid(&q));        /* no cuadra con los vencidos */
    q = p; q.beaten = 0xFC00;          CHECK(!valid(&q));
    q = p; q.rival = RIVAL_MET;        CHECK(!valid(&q));
    q = p; q.at.x = 0; q.at.y = 0;     CHECK(!valid(&q));
    q = p; q.at.zone = WG_NUM_ZONES;   CHECK(!valid(&q));
    q = p; q.at = (Place){ ZONE_TICKETS, 13, 5, DIR_LEFT }; CHECK(!valid(&q));   /* quedan obligatorios */
    q = p; q.at = (Place){ ZONE_ENTRANCE, 7, 7, DIR_UP };   CHECK(valid(&q));
    q = p; q.at = (Place){ ZONE_LAB, 3, 6, DIR_RIGHT };     CHECK(valid(&q));
    q = p; q.hp = 0;                   CHECK(!valid(&q));
    q = p; q.hp = 999;                 CHECK(!valid(&q));
    q = p; q.pp[0] = 200;              CHECK(!valid(&q));
    q = p; q.creation.donante_a = 999; CHECK(!valid(&q));
    q = p; memset(q.creation.nombre, 'x', sizeof q.creation.nombre); CHECK(!valid(&q));
    q = p; q.creation.pick[2] = 7;     CHECK(!valid(&q));
    q = p; q.moves[0] = 0;             CHECK(!valid(&q));
    q = p; q.moves[1] = 60000;         CHECK(!valid(&q));
    WG_TEST_REPORT("progress");
}
