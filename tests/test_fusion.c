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
#define AGUILA "\xC3\x81guila real"
#define PIRANA "Pira\xC3\xB1" "a"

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
    const Criatura *orca   = por_nombre(&best, "Orca");
    const Criatura *morsa  = por_nombre(&best, "Morsa");
    const Criatura *aguila = por_nombre(&best, AGUILA);
    const Criatura *lobo   = por_nombre(&best, "Lobo");
    const Criatura *avestruz = por_nombre(&best, "Avestruz");
    const Criatura *pirana = por_nombre(&best, PIRANA);
    CHECK(delfin && orca && morsa && aguila && lobo && avestruz && pirana);
    if (!delfin || !orca || !morsa || !aguila || !lobo || !avestruz || !pirana)
        WG_TEST_REPORT("fusion");

    /* Pesos: suman 100. */
    int suma = 0;
    for (int p = 0; p < WG_NUM_PARTES; p++) suma += WG_PESO_PARTE[p];
    CHECK_EQ_INT(suma, 100);

    /* Disponibilidad de partes: la Morsa no tiene cola; EXTRA solo con alas o pinzas. */
    CHECK(!fusion_parte_disponible(morsa, PARTE_COLA));
    CHECK(!fusion_parte_disponible(morsa, PARTE_EXTRA));
    CHECK(fusion_parte_disponible(delfin, PARTE_COLA));
    CHECK(!fusion_parte_disponible(delfin, PARTE_EXTRA));
    CHECK(fusion_parte_disponible(aguila, PARTE_EXTRA));

    CHECK_EQ_INT(trait_part(TIPO_MARINO), PARTE_COLA);
    CHECK_EQ_INT(trait_part(TIPO_AEREO), PARTE_EXTRA);
    CHECK_EQ_INT(trait_part(TIPO_DEPREDADOR), -1);

    /* --- Caso 1: Delfín (cuerpo) + Orca (cabeza; no tiene extra) ---
     * Pesos: Delfín 80 %, Orca 20 %.  VIDA = (80*60 + 20*111)/100 = 70.2 -> 70 */
    const Criatura *d[WG_NUM_PARTES];
    Fusion f;
    reparto_ab(d, delfin, orca);
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_MARINO);
    CHECK_EQ_INT(f.tipo2, TIPO_DEPREDADOR);   /* la cola es del Delfín: la Orca pierde Marino */
    CHECK_EQ_INT(f.vida, 70);
    CHECK_EQ_INT(f.atq, 61);
    CHECK_EQ_INT(f.def, 56);
    CHECK_EQ_INT(f.vel, 65);
    CHECK_EQ_INT(f.esp, 69);
    CHECK_EQ_INT(f.tamano, delfin->tamano);
    CHECK(strcmp(f.nombre, "Delca") == 0);
    CHECK_EQ_INT(f.donante_id[PARTE_TORSO], delfin->id);
    CHECK_EQ_INT(f.donante_id[PARTE_CABEZA], orca->id);
    CHECK_EQ_INT(f.num_ataques, 0);

    /* Ataques: de Delfín los de Torso/Patas/Cola; de Orca los de Cabeza/Extra. */
    CHECK_EQ_INT(fusion_aprender(&f, d, &apr, &atq), 5);
    CHECK_EQ_INT(f.ataque_id[0], atq_nombre(&atq, "Chapuz\xC3\xB3n")->id);  /* N1 torso */
    CHECK_EQ_INT(f.ataque_nivel[0], 1);
    CHECK_EQ_INT(f.ataque_id[1], atq_nombre(&atq, "Mordisco")->id);         /* N1 cabeza */
    CHECK_EQ_INT(f.ataque_id[2], atq_nombre(&atq, "Ola")->id);
    CHECK_EQ_INT(f.ataque_nivel[2], 21);
    CHECK_EQ_INT(f.ataque_id[4], atq_nombre(&atq, "Maremoto")->id);
    CHECK_EQ_INT(f.ataque_nivel[4], 47);

    /* --- Caso 2: ranuras vacías (Morsa sin cola, Delfín sin extra) ceden al torso ---
     * Torso Orca (40+10+10=60), Delfín 40. VIDA = (60*111+40*60)/100 = 90.6 -> 91 */
    d[PARTE_TORSO] = orca; d[PARTE_CABEZA] = delfin; d[PARTE_PATAS] = delfin;
    d[PARTE_COLA] = morsa; d[PARTE_EXTRA] = delfin;
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.donante_id[PARTE_COLA], 0);
    CHECK_EQ_INT(f.vida, 91);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);   /* Orca sin su cola: sin Marino */
    CHECK_EQ_INT(f.tipo2, TIPO_INGENIO);
    CHECK(strcmp(f.nombre, "Orf\xC3\xADn") == 0);   /* "Or" + "fín" (UTF-8 intacto) */

    /* --- Caso 3: ranuras NULL ceden al torso. Orca 80 %, Delfín 20 %. --- */
    for (int p = 0; p < WG_NUM_PARTES; p++) d[p] = NULL;
    d[PARTE_TORSO] = orca; d[PARTE_CABEZA] = delfin;
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.vida, 101);                 /* (80*111 + 20*60)/100 = 100.8 */
    CHECK_EQ_INT(f.esp, 59);                   /* (80*55 + 20*73)/100 = 58.6 -> 59 */

    /* --- Caso 4: torso Morsa (Glaciar), cabeza Orca: su Marino va con su cola --- */
    reparto_ab(d, morsa, orca);
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_GLACIAR);
    CHECK_EQ_INT(f.tipo2, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.donante_id[PARTE_COLA], 0);  /* Morsa no tiene cola */

    /* --- Caso 5: mismo donante en todo -> stats y nombre del original --- */
    reparto_ab(d, orca, orca);
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK(strcmp(f.nombre, "Orca") == 0);
    CHECK_EQ_INT(f.vida, orca->vida);
    CHECK_EQ_INT(f.vel, orca->vel);
    CHECK_EQ_INT(f.tipo2, TIPO_DEPREDADOR);

    /* --- Tipos de rasgo --- */
    reparto_ab(d, lobo, aguila);                       /* lobo con alas de águila */
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_AEREO);

    reparto_ab(d, lobo, avestruz);                     /* alas sin vuelo: no dan Aéreo */
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_VELOCIDAD);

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
    d[PARTE_COLA] = pirana;
    CHECK_EQ_INT(fusionar(d, &f), 0);
    CHECK_EQ_INT(f.tipo1, TIPO_DEPREDADOR);
    CHECK_EQ_INT(f.tipo2, TIPO_INGENIO);

    /* --- Reparto de ranuras opcionales entre dos donantes --- */
    const Criatura *halcon = por_nombre(&best, "Halc\xC3\xB3n peregrino");
    CHECK(halcon != NULL);
    CHECK_EQ_INT(fusion_slot_options(lobo, aguila, PARTE_EXTRA), 2);    /* solo B */
    CHECK_EQ_INT(fusion_slot_pick(lobo, aguila, PARTE_EXTRA, 0, 0), 1);
    CHECK_EQ_INT(fusion_slot_pick(lobo, aguila, PARTE_EXTRA, 0, 1), WG_PICK_NONE);
    CHECK_EQ_INT(fusion_slot_options(delfin, orca, PARTE_EXTRA), 0);    /* ninguno */
    CHECK_EQ_INT(fusion_slot_pick(delfin, orca, PARTE_EXTRA, 1, 0), WG_PICK_NONE);
    if (halcon) {
        CHECK_EQ_INT(fusion_slot_options(aguila, halcon, PARTE_EXTRA), 3);
        CHECK_EQ_INT(fusion_slot_pick(aguila, halcon, PARTE_EXTRA, 1, 1), 1);  /* off no aplica */
        CHECK_EQ_INT(fusion_slot_pick(aguila, halcon, PARTE_EXTRA, 0, 0), 0);
    }
    CHECK_EQ_INT(fusion_slot_options(morsa, delfin, PARTE_COLA), 2);
    CHECK_EQ_INT(fusion_slot_options(morsa, delfin, PARTE_TORSO), 3);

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

    /* Faltan torso o cabeza -> error. */
    d[PARTE_TORSO] = NULL;
    CHECK(fusionar(d, &f) < 0);

    free(bbuf); free(abuf); free(lbuf);
    WG_TEST_REPORT("fusion");
}
