/* combat.h — Lógica de combate por turnos (C99 puro, determinista). */
#ifndef WG_COMBAT_H
#define WG_COMBAT_H

#include "dataset.h"
#include "typechart.h"

/* VIDA máxima calculada para un nivel dado (fórmula estilo RPG). */
int combat_vida_max(const Criatura *base, int nivel);

/* Igual, a partir de la VIDA base suelta (las fusiones no son una Criatura). */
int combat_max_hp(int base_hp, int level);

/* Entrada para el cálculo de daño. */
typedef struct {
    int nivel;          /* nivel del atacante */
    int potencia;       /* potencia del ataque */
    int atq;            /* ATQ (físico) o ESP (especial) del atacante */
    int def;            /* DEF (físico) o ESP (especial) del defensor */
    int stab;           /* 1 si el tipo del ataque coincide con el atacante */
    int mult10;         /* efectividad de tipo ×10 (ver typechart) */
    int roll;           /* variación de daño 85..100 (100 = máximo, determinista) */
} DamageInput;

/* Daño final (>=0). 0 si la efectividad es 0; mínimo 1 si hay algo de daño. */
int combat_damage(const DamageInput *in);

#endif /* WG_COMBAT_H */
