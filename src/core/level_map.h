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

/* Escenario del combate en la zona: mismo orden que SCENERIES de tools/convert_data.py. */
enum { SCENERY_FOREST = 0, SCENERY_SAVANNA, SCENERY_COAST, SCENERY_PEAKS, SCENERY_CAVE,
       SCENERY_GLACIER, SCENERY_DESERT, SCENERY_SWAMP, WG_NUM_SCENERIES };

/* Símbolos de la rejilla que llevan a otro mapa, o que se usan. */
enum { CELL_EXIT = 'E', CELL_ENTRANCE = 'S', CELL_DOOR = 'D', CELL_MACHINE = 'M', CELL_HEALER = 'H' };

typedef struct {
    uint8_t w, h;
    uint8_t start_x, start_y, start_dir;
    uint8_t scenery;               /* SCENERY_* */
    uint16_t required;             /* máscara de rivales que hay que vencer para salir */
    char    name[24];
} LevelInfo;                       /* 32 bytes */

typedef struct {
    uint8_t x, y, dir;
    uint8_t sprite;                /* columna de assets/doctors.raw */
    uint8_t level, xp;             /* nivel de su fusión y experiencia que da */
    uint8_t first, last;           /* tramo del bestiario (índices) del que teje */
    char    name[28];
    char    line[80];
} LevelRival;                      /* 116 bytes */

typedef struct {
    const LevelInfo  *info;
    const char       *grid;
    const LevelRival *rivals;
    int               num_rivals;
} LevelMap;

/* Interpreta el blob sin copiarlo. 0 = ok, <0 = no válido. */
int  level_open(LevelMap *m, const void *buf, size_t size);

/* Escenario de los combates de la zona; la sabana si el dato no es válido. */
int  level_scenery(const LevelMap *m);

/* Desplazamiento de una casilla en `dir`, y la dirección contraria. */
void level_step(int dir, int *dx, int *dy);
int  level_opposite(int dir);

/* ¿Vencidos todos los obligatorios? A los demás se les puede esquivar. */
int  level_exit_open(const LevelMap *m, uint16_t beaten);
int  level_is_exit(const LevelMap *m, int x, int y);

/* Símbolo de la casilla; fuera del mapa, 'T'. */
char level_cell(const LevelMap *m, int x, int y);

/* Casilla de suelo junto al primer `symbol` de la rejilla, y la dirección que lo
 * deja a la espalda: ahí se aparece al cruzar una puerta. 0 si no hay. */
int  level_beside(const LevelMap *m, char symbol, int *x, int *y, int *dir);

/* Índice del rival en esa casilla, o -1 (los vencidos siguen ahí). */
int  level_rival_at(const LevelMap *m, int x, int y);

/* ¿Casilla intransitable? La salida lo es hasta que se abre. */
int  level_solid(const LevelMap *m, uint16_t beaten, int x, int y);

/* ¿Ve el rival `i` la casilla? En línea recta y sin obstáculos en medio. */
int  level_sees(const LevelMap *m, uint16_t beaten, int i, int x, int y);

/* Primer rival sin vencer que ve la casilla, o -1. */
int  level_spotted_by(const LevelMap *m, uint16_t beaten, int x, int y);

#endif /* WG_LEVEL_MAP_H */
