/* adpcm.c — Decodificador IMA ADPCM (ver adpcm.h). */
#include "adpcm.h"

static const int16_t STEP[89] = {
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66,
    73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408,
    449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630,
    9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767
};
static const int8_t INDEX[8] = { -1, -1, -1, -1, 2, 4, 6, 8 };

int music_header_check(const MusicHeader *h) {
    if (h->magic != WG_MAGIC_MUSIC || h->version != 1) return -1;
    if (h->channels != 2 || h->block_samples != WG_MUSIC_SAMPLES || h->rate != 44100) return -2;
    return h->loop_start < h->blocks ? 0 : -3;
}

static inline int decode_nibble(int code, int *pred, int *index) {
    int step = STEP[*index], delta = step >> 3;
    if (code & 4) delta += step;
    if (code & 2) delta += step >> 1;
    if (code & 1) delta += step >> 2;
    int p = (code & 8) ? *pred - delta : *pred + delta;
    if (p > 32767) p = 32767;
    else if (p < -32768) p = -32768;
    int i = *index + INDEX[code & 7];
    *index = i < 0 ? 0 : i > 88 ? 88 : i;
    return *pred = p;
}

void music_decode(const MusicBlock *b, int16_t *out, int gain0, int gain1) {
    int pl = b->ch[0].predictor, pr = b->ch[1].predictor;
    /* Un fichero dañado no debe leer fuera de la tabla. */
    int il = b->ch[0].index > 88 ? 88 : b->ch[0].index;
    int ir = b->ch[1].index > 88 ? 88 : b->ch[1].index;
    int unity = gain0 == 32768 && gain1 == 32768;
    for (int i = 0; i < WG_MUSIC_SAMPLES; i++) {
        int c = b->data[i];
        int l = decode_nibble(c & 15, &pl, &il), r = decode_nibble(c >> 4, &pr, &ir);
        if (!unity) {
            int g = gain0 + (gain1 - gain0) * i / WG_MUSIC_SAMPLES;
            l = l * g / 32768;
            r = r * g / 32768;
        }
        *out++ = (int16_t)l;
        *out++ = (int16_t)r;
    }
}
