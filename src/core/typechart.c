/* typechart.c — Efectividad de tipos (C99 puro). */
#include "typechart.h"

int tipo_mult10(const TablaTipos *t, uint8_t atacante, uint8_t defensor) {
    if (atacante >= WG_NUM_TIPOS || defensor >= WG_NUM_TIPOS)
        return 10; /* tipo inválido -> neutro */
    return t->m[atacante][defensor];
}

int tipo_mult10_dual(const TablaTipos *t, uint8_t atacante,
                     uint8_t def1, uint8_t def2) {
    int r = tipo_mult10(t, atacante, def1);
    if (def2 != TIPO_NINGUNO && def2 < WG_NUM_TIPOS) {
        /* combinar: (r/10) * (e2/10) -> volver a escala ×10 */
        int e2 = tipo_mult10(t, atacante, def2);
        r = r * e2 / 10;
    }
    return r;
}
