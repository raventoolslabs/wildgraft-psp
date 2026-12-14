/* town.h — Zonas con personajes y diálogos: Isla Coral, el Telar y la entrada y
 * la taquilla de la reserva (C99 puro).
 *
 * El blob lo genera tools/convert_data.py desde data/dialogos.csv y
 * data/niveles/<mapa>_personajes.csv: BlobHeader (count = personajes, reserved0 =
 * diálogos, reserved1 = frases) + TownNpc + TownDialog (a múltiplo de 4) + TownLine.
 * Los mapas son LevelMap normales, sin rivales.
 *
 * `after` = ya ha pasado lo que cambia el mapa: en la isla y el Telar, la primera
 * fusión; en la taquilla, la victoria contra el rival (que entonces ya no está).
 */
#ifndef WG_TOWN_H
#define WG_TOWN_H

#include "level_map.h"

#define WG_MAGIC_TOWN 0x314E5457u  /* "WTN1" */

/* Estos enum van en el mismo orden que las listas de convert_data.py. */
enum { ZONE_ISLAND = 0, ZONE_LAB, ZONE_TICKETS, ZONE_ENTRANCE, TOWN_NUM_MAPS,
       ZONE_RESERVE = TOWN_NUM_MAPS, WG_NUM_ZONES };   /* la reserva no es un mapa de Town */
enum { NPC_NAKAYAMA = 0, NPC_LIA, NPC_FISHER, NPC_GUARD, NPC_CLERK, NPC_GUIDE, NPC_RIVAL, WG_NUM_NPC_SPRITES };
enum { TOWN_DLG_ARRIVAL = 0, TOWN_DLG_GATE, TOWN_DLG_WELCOME, TOWN_DLG_FAREWELL,
       TOWN_DLG_LOOM_IDLE, TOWN_DLG_HEALER_IDLE, TOWN_DLG_WAKE, TOWN_DLG_TURNSTILE,
       TOWN_DLG_RIVAL, TOWN_DLG_REMATCH, TOWN_DLG_RIVAL_BEATEN, TOWN_NUM_EVENTS };

/* Casilla de una zona. */
typedef struct { uint8_t zone, x, y, dir; } Place;

typedef struct {
    uint8_t map, x, y, dir;
    uint8_t sprite;               /* NPC_* */
    uint8_t dialog[2];            /* antes y después (`after`) */
    uint8_t _pad;
    char    name[24];
} TownNpc;                        /* 32 bytes */

typedef struct { uint8_t first, count; } TownDialog;

/* Hablan las máquinas, no un personaje. */
enum { TOWN_SPEAKER_HEALER = 0xFD, TOWN_SPEAKER_TURNSTILE, TOWN_SPEAKER_LOOM };
typedef struct {
    uint8_t speaker;              /* índice de personaje o TOWN_SPEAKER_* */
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
int town_npc_at(const Town *t, int map, int after, int x, int y);

/* ¿Está ese personaje? El rival se marcha al vencerlo. */
int town_npc_present(const TownNpc *n, int after);

/* Índice del rival si ve la casilla (en línea recta, sin obstáculos), o -1. */
int town_rival_sees(const Town *t, int map, int after, int x, int y);

/* ¿Casilla intransitable? La salida de la isla se abre con la primera fusión; el
 * torno de la taquilla sigue cerrado. */
int town_solid(const Town *t, int map, int after, int x, int y);

/* Frase `page` del diálogo, o NULL si ya no quedan. */
const TownLine *town_line(const Town *t, int dialog, int page);

/* Zona a la que lleva pisar `cell` en `zone`, y junto a qué símbolo se aparece
 * en ella (level_beside). -1 si no lleva a ninguna. */
int zone_link(int zone, char cell, char *arrive);

/* 1 si la zona es un interior (el Telar, la entrada o la taquilla): entrar o salir de
 * ella es cruzar una puerta, aunque la casilla del mapa sea una salida. */
int zone_indoor(int zone);

#endif /* WG_TOWN_H */
