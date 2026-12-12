/* level_map.h — Nivel explorable por casillas (C99 puro).
 *
 * El blob lo genera tools/convert_data.py desde data/niveles/: BlobHeader +
 * LevelInfo + rejilla (w*h caracteres, a múltiplo de 4) + rivales en orden.
 * `beaten` es siempre la máscara de rivales vencidos (bit i = rival i).
 */
#ifndef WG_LEVEL_MAP_H
#define WG_LEVEL_MAP_H

#include "dataset.h"

#define WG_MAGIC_LEVEL 0x31564C57u /* "WLV1" */
#define WG_LEVEL_MAX_RIVALS 16     /* bits de la máscara */
#define WG_LEVEL_VISION 3          /* casillas que ve un rival */

typedef enum { DIR_UP = 0, DIR_DOWN, DIR_LEFT, DIR_RIGHT } Direction;
enum { HERO_GINA = 0, HERO_BRIAN, WG_NUM_HEROES };

typedef struct {
    uint8_t w, h;
    uint8_t start_x, start_y, start_dir;
    uint8_t _pad[3];
    char    name[24];
} LevelInfo;                       /* 32 bytes */

typedef struct {
    uint8_t x, y, dir, _pad;
    char    title[WG_NUM_HEROES][24];  /* según qué personaje haga de rival */
    char    line[80];
} LevelRival;                      /* 132 bytes */

typedef struct {
    const LevelInfo  *info;
    const char       *grid;
    const LevelRival *rivals;
    int               num_rivals;
} LevelMap;

/* Interpreta el blob sin copiarlo. 0 = ok, <0 = no válido. */
int  level_open(LevelMap *m, const void *buf, size_t size);

/* Desplazamiento de una casilla en `dir`, y la dirección contraria. */
void level_step(int dir, int *dx, int *dy);
int  level_opposite(int dir);

int  level_all_beaten(const LevelMap *m, uint16_t beaten);
int  level_is_exit(const LevelMap *m, int x, int y);
int  level_is_door(const LevelMap *m, int x, int y);
int  level_is_machine(const LevelMap *m, int x, int y);   /* el Telar o una cápsula */

/* Índice del rival en esa casilla, o -1 (los vencidos siguen ahí). */
int  level_rival_at(const LevelMap *m, int x, int y);

/* ¿Casilla intransitable? La salida lo es hasta vencer a todos. */
int  level_solid(const LevelMap *m, uint16_t beaten, int x, int y);

/* ¿Ve el rival `i` la casilla? En línea recta y sin obstáculos en medio. */
int  level_sees(const LevelMap *m, uint16_t beaten, int i, int x, int y);

/* Primer rival sin vencer que ve la casilla, o -1. */
int  level_spotted_by(const LevelMap *m, uint16_t beaten, int x, int y);

#endif /* WG_LEVEL_MAP_H */
