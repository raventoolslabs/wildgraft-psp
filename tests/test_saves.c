/* test_saves.c — Colección de creaciones guardadas (core/saves). */
#include "wg_test.h"
#include "saves.h"

static void load(const char *path, Dataset *ds, uint32_t magic, size_t rec) {
    long n = 0;
    void *buf = wg_read_file(path, &n);
    CHECK(buf && dataset_open(ds, buf, (size_t)n, magic, (uint16_t)rec) == 0);

}

/* Toda primera fusión posible tiene una antagónica con un ataque x2 ya aprendido. */
static void counter_test(void) {
    Dataset best, atq, apr;
    TablaTipos types;
    long n = 0;
    load("data/bestiario.bin", &best, WG_MAGIC_BESTIARIO, sizeof(Criatura));
    load("data/ataques.bin", &atq, WG_MAGIC_ATAQUES, sizeof(Ataque));
    load("data/aprendizaje.bin", &apr, WG_MAGIC_APRENDIZAJE, sizeof(Aprendizaje));
    void *buf = wg_read_file("data/tipos.bin", &n);
    CHECK(buf && tipos_open(&types, buf, (size_t)n) == 0);

    int missing = 0, weak = 0, total = 0;
    Guardado mine, counter, again;
    memset(&mine, 0, sizeof mine);
    for (int a = 0; a < WG_NUM_STARTERS; a++)
        for (int b = a + 1; b < WG_NUM_STARTERS; b++)
            for (int bits = 1; bits < 31; bits++) {
                const Criatura *d[WG_NUM_PARTES];
                Fusion f, c;
                mine.donante_a = (uint16_t)a;
                mine.donante_b = (uint16_t)b;
                for (int p = 0; p < WG_NUM_PARTES; p++) mine.pick[p] = (bits >> p) & 1;
                CHECK(save_donors(&mine, &best, d) == 0 && fusionar(d, &f) == 0);
                fusion_aprender(&f, d, &apr, &atq);
                total++;
                missing += !save_counter(&f, 4, &best, &apr, &atq, &types, &counter);
                if (bits == 1) {
                    save_counter(&f, 4, &best, &apr, &atq, &types, &again);
                    CHECK(memcmp(&counter, &again, sizeof counter) == 0);
                }
                CHECK(save_donors(&counter, &best, d) == 0 && fusionar(d, &c) == 0);
                int worst = 0;                           /* eficacia de los míos contra ella */
                for (int i = 0; i < f.num_ataques && f.ataque_nivel[i] <= 4; i++) {
                    const Ataque *at = ataque_por_id(&atq, f.ataque_id[i]);
                    if (at->categoria == CAT_ESTADO) continue;
                    int m = tipo_mult10_dual(&types, at->tipo, c.tipo1, c.tipo2);
                    if (m > worst) worst = m;
                }
                weak += worst > 10;
            }
    printf("  antagonicas: %d fusiones, %d sin ataque x2, %d reciben x2\n", total, missing, weak);
    CHECK_EQ_INT(missing, 0);
    CHECK_EQ_INT(weak, 0);
}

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

    counter_test();

    WG_TEST_REPORT("saves");
}
