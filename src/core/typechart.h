/* typechart.h — Efectividad de tipos (C99 puro). Multiplicadores ×10. */
#ifndef WG_TYPECHART_H
#define WG_TYPECHART_H

#include "dataset.h"

/* Multiplicador (×10) de un tipo atacante contra UN tipo defensor.
 * Devuelve 5, 10 o 20 (0.5x, 1.0x, 2.0x). */
int tipo_mult10(const TablaTipos *t, uint8_t atacante, uint8_t defensor);

/* Multiplicador combinado (×10) contra un defensor de 1 o 2 tipos.
 * def2 puede ser TIPO_NINGUNO. Ej.: 2.0x y 2.0x -> 40 (4.0x). */
int tipo_mult10_dual(const TablaTipos *t, uint8_t atacante,
                     uint8_t def1, uint8_t def2);

#endif /* WG_TYPECHART_H */
