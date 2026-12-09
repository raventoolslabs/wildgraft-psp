/* test_typechart.c — Verifica la matriz de efectividad cargada de tipos.bin. */
#include "wg_test.h"
#include "../src/core/typechart.h"

int main(void) {
    long size = 0;
    unsigned char *buf = wg_read_file("data/tipos.bin", &size);
    CHECK(buf != NULL);
    if (!buf) WG_TEST_REPORT("typechart");

    TablaTipos t;
    CHECK_EQ_INT(tipos_open(&t, buf, (size_t)size), 0);

    /* Valores conocidos de data/tipos.csv (×10). */
    CHECK_EQ_INT(tipo_mult10(&t, TIPO_MARINO, TIPO_INGENIO), 5);    /* 0.5x */
    CHECK_EQ_INT(tipo_mult10(&t, TIPO_INGENIO, TIPO_MARINO), 20);   /* 2.0x */
    CHECK_EQ_INT(tipo_mult10(&t, TIPO_MARINO, TIPO_SUBTERRANEO), 20);/* 2.0x */
    CHECK_EQ_INT(tipo_mult10(&t, TIPO_MARINO, TIPO_MARINO), 10);    /* neutro */

    /* Doble tipo: Ingenio vs (Marino 2.0 / Depredador 0.5) -> 1.0x = 10. */
    CHECK_EQ_INT(tipo_mult10_dual(&t, TIPO_INGENIO, TIPO_MARINO, TIPO_DEPREDADOR), 10);
    /* Doble tipo doblemente súper efectivo: Ingenio vs (Marino 2.0 / Veneno 2.0) -> 4.0x = 40. */
    CHECK_EQ_INT(tipo_mult10_dual(&t, TIPO_INGENIO, TIPO_MARINO, TIPO_VENENO), 40);
    /* Doble tipo con uno ausente == un solo tipo. */
    CHECK_EQ_INT(tipo_mult10_dual(&t, TIPO_INGENIO, TIPO_MARINO, TIPO_NINGUNO), 20);

    /* Toda celda es 5, 10 o 20. */
    for (int a = 0; a < WG_NUM_TIPOS; ++a)
        for (int d = 0; d < WG_NUM_TIPOS; ++d) {
            int v = tipo_mult10(&t, (uint8_t)a, (uint8_t)d);
            CHECK(v == 5 || v == 10 || v == 20);
        }

    free(buf);
    WG_TEST_REPORT("typechart");
}
