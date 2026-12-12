/* test_adpcm.c — Música: formato, decodificación y continuidad del bucle. */
#include "wg_test.h"
#include "adpcm.h"
#include <math.h>

static int peak(const int16_t *x, int n) {
    int p = 0;
    for (int i = 0; i < n; i++) if (abs(x[i]) > p) p = abs(x[i]);
    return p;
}

/* Diferencia entre dos bloques, en dB respecto al primero. */
static double diff_db(const int16_t *a, const int16_t *b) {
    double e = 0, d = 0;
    for (int i = 0; i < 2 * WG_MUSIC_SAMPLES; i++) {
        e += (double)a[i] * a[i];
        d += (double)(a[i] - b[i]) * (a[i] - b[i]);
    }
    return 10 * log10((d + 1) / (e + 1));
}

int main(void) {
    static int16_t a[2 * WG_MUSIC_SAMPLES], b[2 * WG_MUSIC_SAMPLES], first[2 * WG_MUSIC_SAMPLES];
    long n = 0;
    unsigned char *file = wg_read_file("music/battle.bin", &n);
    CHECK(file != NULL);
    if (!file) WG_TEST_REPORT("adpcm");

    const MusicHeader *h = (const MusicHeader *)file;
    const MusicBlock *blk = (const MusicBlock *)(file + sizeof *h);
    CHECK_EQ_INT(music_header_check(h), 0);
    CHECK_EQ_INT(n, (long)(sizeof *h + h->blocks * sizeof *blk));
    MusicHeader bad = *h;
    bad.loop_start = bad.blocks;
    CHECK(music_header_check(&bad) != 0);
    bad = *h;
    bad.magic++;
    CHECK(music_header_check(&bad) != 0);

    /* Compases exactos: 48 de 70560 muestras. */
    CHECK_EQ_INT((h->blocks - h->loop_start) * WG_MUSIC_SAMPLES, 48 * 70560);

    /* Suena, no satura y el paso entre bloques varía como el resto de la señal. */
    int loud = 0, clipped = 0, prev[2] = { 0, 0 };
    double inside = 0, between = 0;
    for (uint32_t i = 0; i < h->blocks; i++) {
        music_decode(&blk[i], a, 32768, 32768);
        int p = peak(a, 2 * WG_MUSIC_SAMPLES);
        loud += p > 2000;
        clipped += p >= 32767;
        for (int c = 0; c < 2; c++) {
            if (i) between += abs(a[c] - prev[c]);
            for (int k = 1; k < WG_MUSIC_SAMPLES; k++) inside += abs(a[2 * k + c] - a[2 * k - 2 + c]);
            prev[c] = a[2 * (WG_MUSIC_SAMPLES - 1) + c];
        }
    }
    CHECK(loud > (int)h->blocks * 95 / 100);
    CHECK_EQ_INT(clipped, 0);
    inside /= 2.0 * h->blocks * (WG_MUSIC_SAMPLES - 1);
    between /= 2.0 * (h->blocks - 1);
    printf("  variacion media: %.0f dentro, %.0f entre bloques\n", inside, between);
    CHECK(between < inside * 1.2);

    /* El empalme: tras el último bloque va loop_start, que debe continuar a loop_start - 1. */
    music_decode(&blk[h->blocks - 1], a, 32768, 32768);
    music_decode(&blk[h->loop_start - 1], b, 32768, 32768);
    double seam = diff_db(b, a);
    printf("  empalme del bucle: %.1f dB\n", seam);
    CHECK(seam < -20.0);

    /* Fundido: de volumen entero a silencio dentro del bloque. */
    music_decode(&blk[h->loop_start], first, 32768, 32768);
    music_decode(&blk[h->loop_start], a, 32768, 0);
    CHECK_EQ_INT(a[0], first[0]);
    CHECK(abs(a[2 * WG_MUSIC_SAMPLES - 1]) <= 32767 / WG_MUSIC_SAMPLES + 1);
    music_decode(&blk[h->loop_start], a, 0, 0);
    CHECK_EQ_INT(peak(a, 2 * WG_MUSIC_SAMPLES), 0);

    /* Índice de paso fuera de rango: no debe leer fuera de la tabla. */
    MusicBlock broken = blk[0];
    broken.ch[0].index = broken.ch[1].index = 255;
    music_decode(&broken, a, 32768, 32768);

    free(file);
    WG_TEST_REPORT("adpcm");
}
