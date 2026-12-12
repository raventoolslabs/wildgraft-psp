/* progress.h — Progreso de la partida (C99 puro). Se guarda 1:1 en
 * `ms0:/PSP/GAME/wildgraft/progress.bin`. */
#ifndef WG_PROGRESS_H
#define WG_PROGRESS_H

#include "battle.h"
#include "level_map.h"
#include "saves.h"
#include "town.h"

#define WG_MAGIC_PROGRESS   0x31504757u /* "WGP1" */
#define WG_VERSION_PROGRESS 2    /* 2: zonas, experiencia, VIDA y PP */
#define WG_MAX_LEVEL        50

/* Contra quién se combate: un doctor (0..WG_LEVEL_MAX_RIVALS-1) o el rival. */
#define WG_FOE_RIVAL    WG_LEVEL_MAX_RIVALS
#define WG_RIVAL_LEVEL  4
#define WG_RIVAL_XP     50

/* Progress.rival */
enum { RIVAL_UNMET = 0, RIVAL_MET, RIVAL_BEATEN };

typedef struct {
    uint32_t magic;
    uint16_t version;
    uint16_t beaten;                   /* máscara de doctores vencidos */
    uint8_t  hero;                     /* HERO_* */
    uint8_t  level;
    uint8_t  learn_next;               /* próximo ataque de la fusión por ofrecer */
    uint8_t  rival;                    /* RIVAL_* */
    Place    at;
    Guardado creation;                 /* copia: borrarla en el Telar no afecta */
    uint16_t hp;                       /* VIDA que le queda */
    uint16_t moves[WG_BATTLE_MOVES];   /* ataques activos, seguidos; 0 = hueco */
    uint8_t  pp[WG_BATTLE_MOVES];      /* PP que le quedan a cada uno */
    uint16_t xp;                       /* experiencia total */
    uint16_t _pad;
    uint32_t seed;                     /* azar de fusiones rivales y combates */
} Progress;                            /* 64 bytes */

/* Experiencia total para estar en `level`: subir del N al N+1 cuesta 20·N. */
int  progress_xp_for_level(int level);
int  progress_level_for_xp(int xp);

/* Partida nueva a nivel 1 en `at`. `f` es la fusión de `creation`. */
void progress_init(Progress *p, int hero, const Guardado *creation, const Fusion *f,
                   const Dataset *attacks, Place at, uint32_t seed);

/* ¿Es `buf` una partida utilizable? 0 = sí, <0 = no. */
int  progress_validate(const void *buf, size_t size, const Dataset *bestiary,
                       const Dataset *attacks, const Town *town, const LevelMap *reserve);

int  progress_max_hp(const Progress *p, const Fusion *f);

/* `after` de town.h para la zona `map`, con la primera fusión ya hecha. */
int  progress_after(const Progress *p, int map);

/* Fusión al azar del doctor, de su tramo del bestiario. Repite el sorteo si resiste
 * todos los ataques de daño de la partida: sería un combate sin salida. */
int  progress_draw_foe(const Progress *p, const LevelRival *doctor, Rng *r, const Dataset *bestiary,
                       const Dataset *attacks, const TablaTipos *types, Guardado *out);

/* Deja al luchador listo para combatir con los ataques, VIDA y PP de la partida,
 * y al revés: lo que le queda tras el combate. Los estados no se conservan. */
void progress_load_fighter(const Progress *p, Fighter *f, const Dataset *attacks);
void progress_store_fighter(Progress *p, const Fighter *f);

/* Victoria contra `foe`: lo marca y suma su experiencia, una sola vez. Al subir
 * de nivel, la VIDA aumenta lo mismo que la máxima. Devuelve lo ganado. */
int  progress_win(Progress *p, int foe, const LevelMap *reserve, const Fusion *f);

/* Cápsula de curación: VIDA y PP al máximo. */
int  progress_healthy(const Progress *p, const Fusion *f, const Dataset *attacks);
void progress_heal(Progress *p, const Fusion *f, const Dataset *attacks);

/* Derrota: se despierta en `bed`, ya curado y sin perder nada. */
void progress_defeat(Progress *p, const Fusion *f, const Dataset *attacks, Place bed);

int  progress_num_moves(const Progress *p);

/* Siguiente ataque que la creación puede aprender ya a su nivel, o 0. */
uint16_t progress_next_move(const Progress *p, const Fusion *f);

/* Resuelve el ataque pendiente: lo pone en `slot` (hueco u ocupado) o lo
 * descarta si slot < 0. El nuevo llega con los PP llenos. Devuelve 0, o <0 (sin cambios) si la creación se
 * quedaría sin ningún ataque de daño. */
int  progress_learn(Progress *p, const Fusion *f, int slot, const Dataset *attacks);

#endif /* WG_PROGRESS_H */
