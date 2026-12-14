/* test_sfx.c — Efectos de sonido: formato, volumen y que empiecen y acaben sin chasquido. */
#include "wg_test.h"
#include "sfx.h"
#include <string.h>

/* El reproductor no tiene límite de duración, pero el búfer de RAM sí (SFX_POOL en audio.c). */
#define MAX_SAMPLES (4 * WG_SFX_RATE)

static long check_sfx(const char *path) {
    long n = 0;
    unsigned char *file = wg_read_file(path, &n);
    CHECK(file != NULL);
    if (!file) return 0;
    SfxHeader h;
    memcpy(&h, file, sizeof h);
    CHECK_EQ_INT(sfx_header_check(&h, n), 0);
    CHECK(h.samples <= MAX_SAMPLES);
    const int16_t *x = (const int16_t *)(file + sizeof h);
    int peak = 0;
    for (uint32_t i = 0; i < h.samples; i++) if (abs(x[i]) > peak) peak = abs(x[i]);
    printf("  %s: %u muestras, pico %d\n", path, (unsigned)h.samples, peak);
    CHECK(peak > 3000);                 /* suena */
    CHECK(peak < 29204);                /* -1 dBFS: hay margen al sumarse a la música */
    CHECK(abs(x[0]) < 2000);            /* empieza desde casi cero */
    CHECK(abs(x[h.samples - 1]) < 64);  /* y se apaga del todo: cortar ahí no chasquea */

    /* Una cabecera que no cuadra con el fichero se rechaza. */
    CHECK(sfx_header_check(&h, n - 2) != 0);
    SfxHeader bad = h;
    bad.channels = 2;
    CHECK(sfx_header_check(&bad, n) != 0);
    bad = h;
    bad.magic = 0;
    CHECK(sfx_header_check(&bad, n) != 0);
    free(file);
    return (long)h.samples;
}

int main(void) {
    long total = check_sfx("sfx/cursor.bin") + check_sfx("sfx/door.bin") + check_sfx("sfx/heal.bin");
    CHECK(total <= MAX_SAMPLES);
    WG_TEST_REPORT("sfx");
}
