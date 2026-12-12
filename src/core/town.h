/* town.h — Isla Coral: personajes y diálogos del pueblo y del Telar (C99 puro).
 *
 * El blob lo genera tools/convert_data.py desde data/dialogos.csv y
 * data/niveles/<mapa>_personajes.csv: BlobHeader (count = personajes, reserved0 =
 * diálogos, reserved1 = frases) + TownNpc + TownDialog (a múltiplo de 4) + TownLine.
 * Los mapas son LevelMap normales, sin rivales.
 */
#ifndef WG_TOWN_H
#define WG_TOWN_H

#include "level_map.h"

#define WG_MAGIC_TOWN 0x314E5457u  /* "WTN1" */

/* Estos enum van en el mismo orden que las listas de convert_data.py. */
enum { TOWN_MAP_ISLAND = 0, TOWN_MAP_LAB, TOWN_NUM_MAPS };
enum { NPC_NAKAYAMA = 0, NPC_LIA, NPC_FISHER, NPC_GUARD, WG_NUM_NPC_SPRITES };
enum { TOWN_DLG_ARRIVAL = 0, TOWN_DLG_GATE, TOWN_DLG_WELCOME, TOWN_DLG_FAREWELL,
       TOWN_DLG_LOOM_IDLE, TOWN_NUM_EVENTS };

typedef struct {
    uint8_t map, x, y, dir;
    uint8_t sprite;               /* NPC_* */
    uint8_t dialog[2];            /* antes y después de la primera fusión */
    uint8_t _pad;
    char    name[24];
} TownNpc;                        /* 32 bytes */

typedef struct { uint8_t first, count; } TownDialog;

#define TOWN_SPEAKER_LOOM 0xFF    /* habla la máquina, no un personaje */
typedef struct {
    uint8_t speaker;              /* índice de personaje o TOWN_SPEAKER_LOOM */
    uint8_t _pad[3];
    char    text[108];            /* UTF-8 */
} TownLine;                       /* 112 bytes */

typedef struct {
    const TownNpc    *npcs;
    const TownDialog *dialogs;
    const TownLine   *lines;
    int num_npcs, num_dialogs, num_lines;
    LevelMap maps[TOWN_NUM_MAPS]; /* los abre el llamante con level_open */
} Town;

/* Interpreta el blob sin copiarlo (no toca `maps`). 0 = ok, <0 = no válido. */
int town_open(Town *t, const void *buf, size_t size);

/* Índice del personaje en esa casilla, o -1. */
int town_npc_at(const Town *t, int map, int x, int y);

/* ¿Casilla intransitable? La salida lo es hasta tener la primera fusión. */
int town_solid(const Town *t, int map, int fused, int x, int y);

/* Frase `page` del diálogo, o NULL si ya no quedan. */
const TownLine *town_line(const Town *t, int dialog, int page);

/* Casilla de la puerta del mapa. Devuelve 0 si no tiene. */
int town_find_door(const Town *t, int map, int *x, int *y);

#endif /* WG_TOWN_H */
