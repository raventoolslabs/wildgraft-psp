/* rng.h — Generador pseudoaleatorio xorshift32 (C99 puro). Con la misma semilla
 * repite la secuencia: los tests de combate dependen de ello. */
#ifndef WG_RNG_H
#define WG_RNG_H

#include <stdint.h>

typedef struct { uint32_t s; } Rng;

void     rng_seed(Rng *r, uint32_t seed);
uint32_t rng_next(Rng *r);
/* Entero uniforme en [lo, hi] (ambos incluidos). */
int      rng_range(Rng *r, int lo, int hi);
/* 1 con probabilidad pct/100. */
int      rng_chance(Rng *r, int pct);

#endif /* WG_RNG_H */
