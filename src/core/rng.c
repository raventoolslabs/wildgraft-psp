/* rng.c — xorshift32 (ver rng.h). */
#include "rng.h"

void rng_seed(Rng *r, uint32_t seed) {
    r->s = seed ? seed : 0x9E3779B9u;   /* xorshift se queda en 0 para siempre */
}

uint32_t rng_next(Rng *r) {
    uint32_t x = r->s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return r->s = x;
}

int rng_range(Rng *r, int lo, int hi) {
    if (hi <= lo) return lo;
    return lo + (int)(rng_next(r) % (uint32_t)(hi - lo + 1));
}

int rng_chance(Rng *r, int pct) {
    if (pct >= 100) return 1;
    if (pct <= 0) return 0;
    return rng_range(r, 0, 99) < pct;
}
