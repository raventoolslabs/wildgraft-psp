/* test_dataset.c — Verifica carga y layout de los blobs de datos. */
#include "wg_test.h"
#include "../src/core/dataset.h"

int main(void) {
    /* --- bestiario --- */
    long n = 0;
    unsigned char *best = wg_read_file("data/bestiario.bin", &n);
    CHECK(best != NULL);
    if (best) {
        Dataset ds;
        CHECK_EQ_INT(dataset_open(&ds, best, (size_t)n, WG_MAGIC_BESTIARIO, sizeof(Criatura)), 0);
        CHECK_EQ_INT(ds.count, 20);
        const Criatura *c = (const Criatura *)dataset_record(&ds, 0);
        CHECK_EQ_INT(c->id, 1);
        CHECK(strcmp(c->nombre, "Le\xC3\xB3n") == 0); /* "León" en UTF-8 */
        CHECK_EQ_INT(c->tipo1, TIPO_DEPREDADOR);
        CHECK_EQ_INT(c->tipo2, TIPO_DESERTICO);
        CHECK_EQ_INT(c->tamano, TAM_L);
        CHECK_EQ_INT(c->locomocion, LOC_4_PATAS);
        CHECK_EQ_INT(c->cola, 1);
        CHECK_EQ_INT(c->vida, 80);
        CHECK_EQ_INT(c->atq, 100);
        CHECK_EQ_INT(c->def, 67);
        CHECK_EQ_INT(c->vel, 51);
        CHECK_EQ_INT(c->esp, 52);
        CHECK(strcmp(c->extra, "\xE2\x80\x94") == 0);          /* "—" */
        CHECK(strcmp(c->rasgo, "Melena") == 0);
        /* Los 5 iniciales (ids 1-5) suman 350 de stats. */
        for (uint16_t i = 0; i < 5; i++) {
            const Criatura *k = (const Criatura *)dataset_record(&ds, i);
            CHECK_EQ_INT(k->vida + k->atq + k->def + k->vel + k->esp, 350);
        }
        /* EXTRA solo admite Alas, Pinzas o "—". */
        for (uint16_t i = 0; i < ds.count; i++) {
            const Criatura *k = (const Criatura *)dataset_record(&ds, i);
            CHECK(strcmp(k->extra, "Alas") == 0 || strcmp(k->extra, "Pinzas") == 0 ||
                  strcmp(k->extra, "\xE2\x80\x94") == 0);
        }
        free(best);
    }

    /* --- ataques --- */
    unsigned char *atk = wg_read_file("data/ataques.bin", &n);
    CHECK(atk != NULL);
    if (atk) {
        Dataset ds;
        CHECK_EQ_INT(dataset_open(&ds, atk, (size_t)n, WG_MAGIC_ATAQUES, sizeof(Ataque)), 0);
        CHECK_EQ_INT(ds.count, 121);  /* 120 + comodín "Embestida" */
        const Ataque *a = (const Ataque *)dataset_record(&ds, 0);
        CHECK_EQ_INT(a->id, 1);
        CHECK(strcmp(a->nombre, "Chapuz\xC3\xB3n") == 0); /* "Chapuzón" */
        CHECK_EQ_INT(a->tipo, TIPO_MARINO);
        CHECK_EQ_INT(a->categoria, CAT_FISICO);
        CHECK_EQ_INT(a->parte, PARTE_TORSO);
        CHECK_EQ_INT(a->potencia, 40);
        CHECK_EQ_INT(a->precision, 100);
        CHECK_EQ_INT(a->pp, 35);
        CHECK_EQ_INT(a->status, WG_NO_STATUS);   /* efecto «—» */
        /* Estado derivado del texto `efecto`: «N% Estado» y «Estado» a secas. */
        int con_pct = 0, sin_pct = 0;
        for (uint16_t i = 0; i < ds.count; i++) {
            const Ataque *x = (const Ataque *)dataset_record(&ds, i);
            if (strcmp(x->efecto, "30% Envenenado") == 0) {
                CHECK_EQ_INT(x->status, EST_ENVENENADO);
                CHECK_EQ_INT(x->status_chance, 30);
                con_pct++;
            }
            if (strcmp(x->efecto, "Confundido") == 0) {
                CHECK_EQ_INT(x->status, EST_CONFUNDIDO);
                CHECK_EQ_INT(x->status_chance, 100);
                sin_pct++;
            }
        }
        CHECK(con_pct > 0 && sin_pct > 0);
        free(atk);
    }

    /* --- estados --- */
    unsigned char *est = wg_read_file("data/estados.bin", &n);
    CHECK(est != NULL);
    if (est) {
        Dataset ds;
        CHECK_EQ_INT(dataset_open(&ds, est, (size_t)n, WG_MAGIC_ESTADOS, sizeof(Estado)), 0);
        CHECK_EQ_INT(ds.count, WG_NUM_ESTADOS);
        const Estado *s = (const Estado *)dataset_record(&ds, EST_ENVENENADO);
        CHECK_EQ_INT(s->id, EST_ENVENENADO);
        CHECK_EQ_INT(s->inmune_tipo, TIPO_VENENO);
        free(est);
    }

    /* --- aprendizaje --- */
    unsigned char *apr = wg_read_file("data/aprendizaje.bin", &n);
    CHECK(apr != NULL);
    if (apr) {
        Dataset ds;
        CHECK_EQ_INT(dataset_open(&ds, apr, (size_t)n, WG_MAGIC_APRENDIZAJE, sizeof(Aprendizaje)), 0);
        CHECK_EQ_INT(ds.count, 160);
        const Aprendizaje *l = (const Aprendizaje *)dataset_record(&ds, 0);
        CHECK_EQ_INT(l->animal_id, 1);   /* León */
        CHECK_EQ_INT(l->nivel, 1);
        CHECK_EQ_INT(l->ataque_id, 49);  /* Mordisco */
        free(apr);
    }

    /* Magia incorrecta debe fallar. */
    unsigned char *b2 = wg_read_file("data/bestiario.bin", &n);
    if (b2) {
        Dataset ds;
        CHECK(dataset_open(&ds, b2, (size_t)n, WG_MAGIC_ATAQUES, sizeof(Criatura)) < 0);
        free(b2);
    }

    WG_TEST_REPORT("dataset");
}
