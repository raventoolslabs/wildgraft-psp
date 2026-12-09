/* combat.c — Lógica de combate (C99 puro, aritmética entera determinista). */
#include "combat.h"

#define WG_NO_ESTADO 0xFF

int combat_vida_max(const Criatura *base, int nivel) {
    /* Fórmula tipo RPG: base de VIDA escala con el nivel.
     * vida = (base.vida * 2 * nivel)/100 + nivel + 10 */
    if (nivel < 1) nivel = 1;
    return (base->vida * 2 * nivel) / 100 + nivel + 10;
}

void combatiente_init(Combatiente *c, const Criatura *base, int nivel) {
    c->base = base;
    c->vida_act = combat_vida_max(base, nivel);
    c->estado = WG_NO_ESTADO;
}

int combat_damage(const DamageInput *in) {
    if (in->mult10 <= 0 || in->potencia <= 0)
        return 0;
    int level = in->nivel < 1 ? 1 : in->nivel;
    int def = in->def < 1 ? 1 : in->def;

    /* base = ((2*nivel/5 + 2) * potencia * atq / def) / 50 + 2 */
    int64_t base = ((int64_t)(2 * level / 5 + 2) * in->potencia * in->atq) / def;
    base = base / 50 + 2;

    /* STAB (mismo tipo): ×1.5 */
    if (in->stab)
        base = base * 3 / 2;

    /* efectividad de tipo (×10) */
    base = base * in->mult10 / 10;

    /* variación de daño (85..100) */
    int roll = in->roll;
    if (roll < 85) roll = 85;
    if (roll > 100) roll = 100;
    base = base * roll / 100;

    if (base < 1) base = 1; /* si hay algún daño, mínimo 1 */
    return (int)base;
}
