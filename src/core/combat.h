/* combat.h — Lógica de combate por turnos (C99 puro, determinista). */
#ifndef WG_COMBAT_H
#define WG_COMBAT_H

#include "dataset.h"
#include "typechart.h"

/* Estado de un combatiente en combate. */
typedef struct {
    const Criatura *base;
    int32_t vida_act;   /* VIDA actual (puede superar 255, por eso int32) */
    uint8_t estado;     /* EstadoID, o 0xFF si ninguno */
} Combatiente;

/* Inicializa un combatiente a partir de su criatura base y un nivel. */
void combatiente_init(Combatiente *c, const Criatura *base, int nivel);

/* VIDA máxima calculada para un nivel dado (fórmula estilo RPG). */
int combat_vida_max(const Criatura *base, int nivel);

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
