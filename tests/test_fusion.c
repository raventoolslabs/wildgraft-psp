/* test_fusion.c — Fusión parte a parte: tipos, stats ponderadas, nombre y ataques. */
#include "wg_test.h"
#include "../src/core/creature.h"

/* Busca una criatura por nombre UTF-8 (para que el test lea como el CSV). */
static const Criatura *por_nombre(const Dataset *ds, const char *nombre) {
    for (uint16_t i = 0; i < ds->count; i++) {
        const Criatura *c = (const Criatura *)dataset_record(ds, i);
        if (strcmp(c->nombre, nombre) == 0) return c;
    }
    return NULL;
}

static const Ataque *atq_nombre(const Dataset *ds, const char *nombre) {
    for (uint16_t i = 0; i < ds->count; i++) {
        const Ataque *a = (const Ataque *)dataset_record(ds, i);
        if (strcmp(a->nombre, nombre) == 0) return a;
    }
    return NULL;
}

/* Rellena las 5 ranuras: `cuerpo` -> TORSO/PATAS/COLA, `cab` -> CABEZA/EXTRA. */
static void reparto_ab(const Criatura *d[WG_NUM_PARTES], const Criatura *cuerpo, const Criatura *cab) {
    d[PARTE_TORSO] = cuerpo; d[PARTE_PATAS] = cuerpo; d[PARTE_COLA] = cuerpo;
    d[PARTE_CABEZA] = cab;   d[PARTE_EXTRA] = cab;
}

#define DELFIN "Delf\xC3\xADn"
#define AGUILA "\xC3\x81guila"
#define PEZ_PIEDRA "Pez piedra"
#define PINGUINO "Ping\xC3\xBCino emperador"

int main(void) {
    long n = 0;
    unsigned char *bbuf = wg_read_file("data/bestiario.bin", &n);
    Dataset best;
    CHECK(bbuf && dataset_open(&best, bbuf, (size_t)n, WG_MAGIC_BESTIARIO, sizeof(Criatura)) == 0);
    unsigned char *abuf = wg_read_file("data/ataques.bin", &n);
    Dataset atq;
    CHECK(abuf && dataset_open(&atq, abuf, (size_t)n, WG_MAGIC_ATAQUES, sizeof(Ataque)) == 0);
    unsigned char *lbuf = wg_read_file("data/aprendizaje.bin", &n);
    Dataset apr;
    CHECK(lbuf && dataset_open(&apr, lbuf, (size_t)n, WG_MAGIC_APRENDIZAJE, sizeof(Aprendizaje)) == 0);
    if (!bbuf || !abuf || !lbuf) WG_TEST_REPORT("fusion");

    const Criatura *delfin = por_nombre(&best, DELFIN);
    const Criatura *aguila = por_nombre(&best, AGUILA);
    const Criatura *lobo   = por_nombre(&best, "Lobo");
    const Criatura *abeja  = por_nombre(&best, "Abeja");
    const Criatura *pinguino = por_nombre(&best, PINGUINO);
    const Criatura *pez_piedra = por_nombre(&best, PEZ_PIEDRA);
    CHECK(delfin && aguila && lobo && abeja && pinguino && pez_piedra);
    if (!delfin || !aguila || !lobo || !abeja || !pinguino || !pez_piedra)
        WG_TEST_REPORT("fusion");

    /* Pesos: suman 100. */
    int suma = 0;
    for (int p = 0; p < WG_NUM_PARTES; p++) suma += WG_PESO_PARTE[p];
    CHECK_EQ_INT(suma, 100);

    /* Disponibilidad de partes: la Abeja no tiene cola; EXTRA solo con alas o pinzas. */
    CHECK(!fusion_parte_disponible(abeja, PARTE_COLA));
    CHECK(fusion_parte_disponible(abeja, PARTE_EXTRA));
    CHECK(!fusion_parte_disponible(lobo, PARTE_EXTRA));
    CHECK(fusion_parte_disponible(delfin, PARTE_COLA));
    CHECK(!fusion_parte_disponible(delfin, PARTE_EXTRA));
    CHECK(fusion_parte_disponible(aguila, PARTE_EXTRA));

    CHECK_EQ_INT(trait_part(TIPO_MARINO), PARTE_COLA);
    CHECK_EQ_INT(trait_part(TIPO_AEREO), PARTE_EXTRA);
    CHECK_EQ_INT(trait_part(TIPO_DEPREDADOR), -1);

    /* --- Caso 1: Delfín (cuerpo) + Lobo (cabeza; no tiene extra) ---
     * Pesos: Delfín 80 %, Lobo 20 %.  VIDA = (80*69 + 20*57)/100 = 66.6 -> 67 */
    const Criatura *d[WG_NUM_PARTES];
    Fusion f;
    reparto_ab(d, delfin, lobo);
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_MARINO);
    CHECK_EQ_INT(f.tipo2, TIPO_DEPREDADOR);   /* Marino ya es tipo1: el 2.º sale de la cabeza */
    CHECK_EQ_INT(f.vida, 67);
    CHECK_EQ_INT(f.atq, 66);
    CHECK_EQ_INT(f.def, 55);
    CHECK_EQ_INT(f.vel, 77);
    CHECK_EQ_INT(f.esp, 80);
    CHECK_EQ_INT(f.tamano, delfin->tamano);
    CHECK(strcmp(f.nombre, "Delbo") == 0);
    CHECK_EQ_INT(f.donante_id[PARTE_TORSO], delfin->id);
    CHECK_EQ_INT(f.donante_id[PARTE_CABEZA], lobo->id);
    CHECK_EQ_INT(f.num_ataques, 0);

    /* Ataques: de Delfín los de Torso/Patas/Cola; de Lobo los de Cabeza/Extra. */
    CHECK_EQ_INT(fusion_aprender(&f, d, &apr, &atq), 9);
    CHECK_EQ_INT(f.ataque_id[0], atq_nombre(&atq, "Chapuz\xC3\xB3n")->id);  /* N1 torso */
    CHECK_EQ_INT(f.ataque_nivel[0], 1);
    CHECK_EQ_INT(f.ataque_id[1], atq_nombre(&atq, "Mordisco")->id);         /* N1 cabeza */
    CHECK_EQ_INT(f.ataque_id[2], atq_nombre(&atq, "Grito de alarma")->id);
    CHECK_EQ_INT(f.ataque_nivel[2], 4);                                     /* N14, adelantado */
    CHECK_EQ_INT(f.ataque_id[3], atq_nombre(&atq, "Ola")->id);              /* N21: torso antes */
    CHECK_EQ_INT(f.ataque_nivel[3], WG_FOURTH_MOVE_LEVEL);
    CHECK_EQ_INT(f.ataque_id[4], atq_nombre(&atq, "Colmillos")->id);
    CHECK_EQ_INT(f.ataque_nivel[4], 21);
    CHECK_EQ_INT(f.ataque_id[7], atq_nombre(&atq, "Maremoto")->id);
    CHECK_EQ_INT(f.ataque_nivel[7], 47);
    CHECK_EQ_INT(f.ataque_id[8], atq_nombre(&atq, "Mordida letal")->id);

    /* --- Caso 2: ranuras vacías (Abeja sin cola, Delfín sin extra) ceden al torso ---
     * Torso Lobo (40+10+10=60), Delfín 40. VIDA = (60*57+40*69)/100 = 61.8 -> 62 */
    d[PARTE_TORSO] = lobo; d[PARTE_CABEZA] = delfin; d[PARTE_PATAS] = delfin;
    d[PARTE_COLA] = abeja; d[PARTE_EXTRA] = delfin;
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.donante_id[PARTE_COLA], 0);
    CHECK_EQ_INT(f.vida, 62);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_INGENIO);      /* cabeza de Delfín sin su cola: sin Marino */
    CHECK(strcmp(f.nombre, "Lof\xC3\xADn") == 0);   /* "Lo" + "fín" (UTF-8 intacto) */

    /* --- Caso 3: ranuras NULL ceden al torso. Lobo 80 %, Delfín 20 %. --- */
    for (int p = 0; p < WG_NUM_PARTES; p++) d[p] = NULL;
    d[PARTE_TORSO] = lobo; d[PARTE_CABEZA] = delfin;
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.vida, 59);                  /* (80*57 + 20*69)/100 = 59.4 */
    CHECK_EQ_INT(f.esp, 69);                   /* (80*65 + 20*84)/100 = 68.8 -> 69 */

    /* --- Caso 4: torso Abeja (sin cola), cabeza Delfín: su Marino va con su cola --- */
    reparto_ab(d, abeja, delfin);
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_ENJAMBRE);
    CHECK_EQ_INT(f.tipo2, TIPO_INGENIO);
    CHECK_EQ_INT(f.donante_id[PARTE_COLA], 0);   /* la Abeja no tiene cola */
    CHECK_EQ_INT(f.donante_id[PARTE_EXTRA], 0);  /* el Delfín no tiene extra */

    /* --- Caso 5: mismo donante en todo -> stats y nombre del original --- */
    reparto_ab(d, lobo, lobo);
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK(strcmp(f.nombre, "Lobo") == 0);
    CHECK_EQ_INT(f.vida, lobo->vida);
    CHECK_EQ_INT(f.vel, lobo->vel);
    CHECK_EQ_INT(f.tipo2, TIPO_INGENIO);

    /* --- Tipos de rasgo --- */
    reparto_ab(d, lobo, aguila);                       /* lobo con alas de águila */
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_AEREO);

    reparto_ab(d, lobo, pinguino);                     /* alas sin vuelo: no dan Aéreo */
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_GLACIAR);

    reparto_ab(d, aguila, lobo);                       /* águila sin sus alas */
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_INGENIO);

    reparto_ab(d, delfin, delfin);                     /* delfín con cola de lobo */
    d[PARTE_COLA] = lobo;
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_INGENIO);
    CHECK_EQ_INT(f.tipo2, TIPO_NINGUNO);

    reparto_ab(d, lobo, lobo);                         /* lobo con cola de delfín */
    d[PARTE_COLA] = delfin;
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_MARINO);

    reparto_ab(d, lobo, lobo);                         /* cola de aletas de un no Marino */
    d[PARTE_COLA] = pez_piedra;
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_INGENIO);

    /* --- Reparto de ranuras opcionales entre dos donantes --- */
    const Criatura *halcon = por_nombre(&best, "Halc\xC3\xB3n peregrino");
    CHECK(halcon != NULL);
    CHECK_EQ_INT(fusion_slot_options(lobo, aguila, PARTE_EXTRA), 2);    /* solo B */
    CHECK_EQ_INT(fusion_slot_pick(lobo, aguila, PARTE_EXTRA, 0, 0), 1);
    CHECK_EQ_INT(fusion_slot_pick(lobo, aguila, PARTE_EXTRA, 0, 1), WG_PICK_NONE);
    CHECK_EQ_INT(fusion_slot_options(delfin, lobo, PARTE_EXTRA), 0);    /* ninguno */
    CHECK_EQ_INT(fusion_slot_pick(delfin, lobo, PARTE_EXTRA, 1, 0), WG_PICK_NONE);
    if (halcon) {
        CHECK_EQ_INT(fusion_slot_options(aguila, halcon, PARTE_EXTRA), 3);
        CHECK_EQ_INT(fusion_slot_pick(aguila, halcon, PARTE_EXTRA, 1, 1), 1);  /* off no aplica */
        CHECK_EQ_INT(fusion_slot_pick(aguila, halcon, PARTE_EXTRA, 0, 0), 0);
    }
    CHECK_EQ_INT(fusion_slot_options(abeja, delfin, PARTE_COLA), 2);
    CHECK_EQ_INT(fusion_slot_options(abeja, delfin, PARTE_TORSO), 3);

    /* Un donante puro conserva sus tipos. */
    for (uint16_t i = 0; i < best.count; i++) {
        const Criatura *c = (const Criatura *)dataset_record(&best, i);
        reparto_ab(d, c, c);
        CHECK_EQ_INT(fusionar(d, &f), 0);
        CHECK_EQ_INT(f.tipo1, c->tipo1);
        CHECK_EQ_INT(f.tipo2, c->tipo2);
    }

    /* --- Caso 6: comodín. Cuerpo de Águila (su único daño N1 es de cabeza) y
     * cabeza de Delfín (a N1 solo "Observar", de estado) -> "Embestida" primero. */
    reparto_ab(d, aguila, delfin);
    CHECK_EQ_INT(fusionar(d, &f), 0);
    int na = fusion_aprender(&f, d, &apr, &atq);
    CHECK(na >= 1 && na <= WG_FUSION_MAX_ATAQUES);
    const Ataque *emb = atq_nombre(&atq, "Embestida");
    CHECK(emb != NULL);
    if (emb) {
        CHECK_EQ_INT(f.ataque_id[0], emb->id);
        CHECK_EQ_INT(f.ataque_nivel[0], 1);
    }

    /* --- Caso 7: primera fusión. Cualquier reparto de dos iniciales vale y sale
     * con algún ataque a nivel 1; exige una parte de cada uno. */
    for (int i = 0; i < WG_NUM_STARTERS; i++)
        for (int j = 0; j < WG_NUM_STARTERS; j++) {
            if (i == j) continue;
            const Criatura *a = (const Criatura *)dataset_record(&best, (uint16_t)i);
            const Criatura *b = (const Criatura *)dataset_record(&best, (uint16_t)j);
            for (int mask = 0; mask < 64; mask++) {
                uint8_t pick[WG_NUM_PARTES];
                int from_a = 0, from_b = 0;
                for (int p = 0; p < WG_NUM_PARTES; p++) {
                    pick[p] = (uint8_t)fusion_slot_pick(a, b, p, (mask >> p) & 1, mask >> 5);
                    d[p] = pick[p] == WG_PICK_NONE ? NULL : pick[p] ? b : a;
                    from_a += pick[p] == 0;
                    from_b += pick[p] == 1;
                }
                CHECK_EQ_INT(fusion_uses_both(pick), from_a && from_b);
                CHECK_EQ_INT(fusionar(d, &f), 0);
                CHECK(fusion_aprender(&f, d, &apr, &atq) >= 1 && f.ataque_nivel[0] <= 1);
            }
        }

    /* --- Caso 8: en cualquier fusión el 4.º ataque llega a nivel 5, ni antes ni
     * después, y a nivel 1 siempre hay uno de daño. */
    for (int i = 0; i < best.count; i++)
        for (int j = 0; j < best.count; j++)
            for (int mask = 0; mask < 32; mask++) {
                for (int p = 0; p < WG_NUM_PARTES; p++)
                    d[p] = (const Criatura *)dataset_record(&best, (uint16_t)((mask >> p) & 1 ? j : i));
                CHECK_EQ_INT(fusionar(d, &f), 0);
                int num = fusion_aprender(&f, d, &apr, &atq), hits = 0;
                for (int k = 0; k < num; k++) {
                    const Ataque *a = ataque_por_id(&atq, f.ataque_id[k]);
                    hits += f.ataque_nivel[k] <= 1 && a->categoria != CAT_ESTADO && a->potencia > 0;
                    CHECK(k == 3 ? f.ataque_nivel[k] == 5 : k < 3 ? f.ataque_nivel[k] < 5 : f.ataque_nivel[k] > 5);
                    CHECK(k == 0 || f.ataque_nivel[k] >= f.ataque_nivel[k - 1]);
                }
                CHECK(hits > 0);
            }

    /* Faltan torso o cabeza -> error. */
    d[PARTE_TORSO] = NULL;
    CHECK(fusionar(d, &f) < 0);

    free(bbuf); free(abuf); free(lbuf);
    WG_TEST_REPORT("fusion");
}
