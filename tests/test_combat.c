/* test_combat.c — Verifica VIDA máxima y cálculo de daño (determinista). */
#include "wg_test.h"
#include "../src/core/combat.h"
#include "../src/core/dataset.h"

int main(void) {
    /* VIDA máxima: fórmula (vida*2*nivel)/100 + nivel + 10. */
    Criatura c = {0};
    c.vida = 60;
    CHECK_EQ_INT(combat_vida_max(&c, 50), (60 * 2 * 50) / 100 + 50 + 10); /* = 120 */
    CHECK_EQ_INT(combat_vida_max(&c, 1), (60 * 2 * 1) / 100 + 1 + 10);    /* = 11 */
    CHECK_EQ_INT(combat_vida_max(&c, 0), combat_vida_max(&c, 1));         /* clamp a 1 */

    Combatiente cb;
    combatiente_init(&cb, &c, 50);
    CHECK_EQ_INT(cb.vida_act, 120);
    CHECK_EQ_INT(cb.estado, 0xFF);

    /* Daño determinista (roll=100, sin STAB, neutro):
     * base = ((2*50/5+2) * 80 * 100 / 100)/50 + 2 = (22*80)/50 + 2 = 35 + 2 = 37. */
    DamageInput in = {0};
    in.nivel = 50; in.potencia = 80; in.atq = 100; in.def = 100;
    in.stab = 0; in.mult10 = 10; in.roll = 100;
    CHECK_EQ_INT(combat_damage(&in), 37);

    /* STAB (×1.5): 37 -> base previa 35*3/2=52, +... recomputar:
     * base=(22*80)/50+2=37; con STAB: 37 no, el STAB se aplica sobre base entera.
     * base=37; stab -> 37*3/2 = 55. */
    in.stab = 1;
    CHECK_EQ_INT(combat_damage(&in), 55);

    /* Súper efectivo (×2) sin STAB: 37*20/10 = 74. */
    in.stab = 0; in.mult10 = 20;
    CHECK_EQ_INT(combat_damage(&in), 74);

    /* Inmune (×0): 0 daño. */
    in.mult10 = 0;
    CHECK_EQ_INT(combat_damage(&in), 0);

    /* Poco efectivo (×0.5): 37*5/10 = 18. */
    in.mult10 = 5;
    CHECK_EQ_INT(combat_damage(&in), 18);

    /* roll por debajo de 85 se clampa a 85; potencia 0 => 0. */
    in.mult10 = 10; in.roll = 0;
    CHECK_EQ_INT(combat_damage(&in), 37 * 85 / 100); /* = 31 */
    in.potencia = 0;
    CHECK_EQ_INT(combat_damage(&in), 0);

    WG_TEST_REPORT("combat");
}
