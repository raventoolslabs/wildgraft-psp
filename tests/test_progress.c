/* test_progress.c — Niveles, aprendizaje de ataques y validación del guardado. */
#include "wg_test.h"
#include "progress.h"

static Dataset best, atq;
static LevelMap map;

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

int main(void) {
    long n = 0;
    unsigned char *b1 = wg_read_file("data/bestiario.bin", &n);
    CHECK(dataset_open(&best, b1, (size_t)n, WG_MAGIC_BESTIARIO, sizeof(Criatura)) == 0);
    unsigned char *b2 = wg_read_file("data/ataques.bin", &n);
    CHECK(dataset_open(&atq, b2, (size_t)n, WG_MAGIC_ATAQUES, sizeof(Ataque)) == 0);
    unsigned char *b3 = wg_read_file("data/reserva_norte.bin", &n);
    CHECK(level_open(&map, b3, (size_t)n) == 0);

    const Guardado g = { "Prueba", 0, 1, { 1, 0, 0, 0, 1 }, 0 };
    Progress p;

    /* --- Cuatro huecos ocupados y dos ataques nuevos en el mismo nivel --- */
    Fusion f;
    memset(&f, 0, sizeof f);
    add(&f, "Mordisco", 1); add(&f, "Arena", 1); add(&f, "Observar", 1); add(&f, "Camuflaje", 1);
    add(&f, "Rugido", 7); add(&f, "Toxina", 7); add(&f, "Acecho", 14);
    for (int i = 0; i < f.num_ataques; i++) CHECK(f.ataque_id[i] != 0);

    progress_init(&p, HERO_BRIAN, &g, &f, &map, 77);
    CHECK_EQ_INT(p.level, 1);
    CHECK_EQ_INT(progress_num_moves(&p), 4);
    CHECK_EQ_INT(progress_next_move(&p, &f), 0);
    CHECK_EQ_INT(progress_learn(&p, &f, 0, &atq), -1);
    for (int i = 0; i < 5; i++) progress_win(&p, i);
    CHECK_EQ_INT(p.level, 6);
    CHECK_EQ_INT(progress_next_move(&p, &f), 0);
    progress_win(&p, 4);                       /* repetido: no cuenta */
    CHECK_EQ_INT(p.level, 6);
    progress_win(&p, 5);
    CHECK_EQ_INT(p.level, 7);
    CHECK_EQ_INT(progress_next_move(&p, &f), id_of("Rugido"));
    CHECK(progress_learn(&p, &f, 0, &atq) < 0);   /* Mordisco es el único de daño */
    CHECK_EQ_INT(p.moves[0], id_of("Mordisco"));
    CHECK_EQ_INT(progress_next_move(&p, &f), id_of("Rugido"));
    CHECK_EQ_INT(progress_learn(&p, &f, 1, &atq), 0);
    CHECK_EQ_INT(p.moves[1], id_of("Rugido"));
    CHECK_EQ_INT(progress_next_move(&p, &f), id_of("Toxina"));
    CHECK_EQ_INT(progress_learn(&p, &f, -1, &atq), 0);   /* no aprenderlo */
    CHECK_EQ_INT(progress_next_move(&p, &f), 0);
    for (int i = 6; i < 10; i++) progress_win(&p, i);
    CHECK_EQ_INT(p.level, 11);
    CHECK(level_all_beaten(&map, p.beaten));
    CHECK_EQ_INT(progress_next_move(&p, &f), 0);

    Fighter ft;
    fighter_init(&ft, &f, p.level, &atq);
    fighter_set_moves(&ft, p.moves, &atq);
    CHECK_EQ_INT(ft.num_moves, 4);
    CHECK_EQ_INT(ft.moves[1].attack_id, id_of("Rugido"));
    CHECK(ft.moves[1].pp > 0 && ft.moves[1].pp == ft.moves[1].pp_max);

    /* --- Con hueco libre --- */
    Fusion h;
    memset(&h, 0, sizeof h);
    add(&h, "Mordisco", 1); add(&h, "Arena", 1); add(&h, "Rugido", 7);
    progress_init(&p, HERO_GINA, &g, &h, &map, 1);
    CHECK_EQ_INT(progress_num_moves(&p), 2);
    for (int i = 0; i < 6; i++) progress_win(&p, i);
    CHECK_EQ_INT(progress_learn(&p, &h, 3, &atq), -1);   /* dejaría un hueco en medio */
    CHECK_EQ_INT(progress_learn(&p, &h, 2, &atq), 0);
    CHECK_EQ_INT(progress_num_moves(&p), 3);

    /* --- Validación del fichero --- */
#define VALID(q) progress_validate(&(q), sizeof(Progress), &best, &atq, &map)
    CHECK_EQ_INT(VALID(p), 0);
    CHECK(progress_validate(&p, sizeof(Progress) - 1, &best, &atq, &map) < 0);
    Progress q;
    q = p; q.magic ^= 1;               CHECK(VALID(q) < 0);
    q = p; q.version++;                CHECK(VALID(q) < 0);
    q = p; q.hero = 9;                 CHECK(VALID(q) < 0);
    q = p; q.level = 40;               CHECK(VALID(q) < 0);
    q = p; q.beaten = 0xFC00; q.level = 7; CHECK(VALID(q) < 0);
    q = p; q.x = 0; q.y = 0;           CHECK(VALID(q) < 0);
    q = p; q.creation.donante_a = 999; CHECK(VALID(q) < 0);
    q = p; memset(q.creation.nombre, 'x', sizeof q.creation.nombre); CHECK(VALID(q) < 0);
    q = p; q.creation.pick[2] = 7;     CHECK(VALID(q) < 0);
    q = p; q.moves[0] = 0;             CHECK(VALID(q) < 0);
    q = p; q.moves[1] = 60000;         CHECK(VALID(q) < 0);
    free(b1); free(b2); free(b3);
    WG_TEST_REPORT("progress");
}
