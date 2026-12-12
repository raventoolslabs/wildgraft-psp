/* progress.h — Progreso de la partida (C99 puro). Se guarda 1:1 en
 * `ms0:/PSP/GAME/wildgraft/progress.bin`. */
#ifndef WG_PROGRESS_H
#define WG_PROGRESS_H

#include "battle.h"
#include "level_map.h"
#include "saves.h"

#define WG_MAGIC_PROGRESS   0x31504757u /* "WGP1" */
#define WG_VERSION_PROGRESS 1
#define WG_MAX_LEVEL        50

typedef struct {
    uint32_t magic;
    uint16_t version;
    uint16_t beaten;                   /* máscara de rivales vencidos */
    uint8_t  hero;                     /* HERO_* */
    uint8_t  level;
    uint8_t  x, y, dir;
    uint8_t  learn_next;               /* próximo ataque de la fusión por ofrecer */
    uint8_t  _pad[2];
    Guardado creation;                 /* copia: borrarla en el laboratorio no afecta */
    uint16_t moves[WG_BATTLE_MOVES];   /* ataques activos, seguidos; 0 = hueco */
    uint16_t _pad2;
    uint32_t seed;                     /* azar de fusiones rivales y combates */
} Progress;                            /* 56 bytes */

/* Partida nueva a nivel 1. `f` es la fusión de `creation`. */
void progress_init(Progress *p, int hero, const Guardado *creation, const Fusion *f,
                   const LevelMap *map, uint32_t seed);

/* ¿Es `buf` una partida utilizable? 0 = sí, <0 = no. */
int  progress_validate(const void *buf, size_t size, const Dataset *bestiary,
                       const Dataset *attacks, const LevelMap *map);

/* Victoria contra `rival`: lo marca y sube un nivel (una sola vez por rival). */
void progress_win(Progress *p, int rival);

int  progress_num_moves(const Progress *p);

/* Siguiente ataque que la creación puede aprender ya a su nivel, o 0. */
uint16_t progress_next_move(const Progress *p, const Fusion *f);

/* Resuelve el ataque pendiente: lo pone en `slot` (hueco u ocupado) o lo
 * descarta si slot < 0. Devuelve 0, o <0 (sin cambios) si la creación se
 * quedaría sin ningún ataque de daño. */
int  progress_learn(Progress *p, const Fusion *f, int slot, const Dataset *attacks);

#endif /* WG_PROGRESS_H */
