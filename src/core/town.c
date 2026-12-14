/* town.c — Personajes, diálogos y pasos entre zonas (ver town.h). */
#include "town.h"
#include <string.h>

typedef char assert_town_npc[(sizeof(TownNpc) == 32) ? 1 : -1];
typedef char assert_town_dialog[(sizeof(TownDialog) == 2) ? 1 : -1];
typedef char assert_town_line[(sizeof(TownLine) == 112) ? 1 : -1];

int town_open(Town *t, const void *buf, size_t size) {
    const BlobHeader *h = (const BlobHeader *)buf;
    if (!buf || size < sizeof(*h)) return -1;
    if (h->magic != WG_MAGIC_TOWN || h->version != 1) return -2;
    if (h->record_size != sizeof(TownNpc) || h->reserved0 < TOWN_NUM_EVENTS || h->reserved1 > 255) return -3;
    size_t npcs = h->count * sizeof(TownNpc);
    size_t dialogs = (h->reserved0 * sizeof(TownDialog) + 3) & ~(size_t)3;
    if (size < sizeof(*h) + npcs + dialogs + h->reserved1 * sizeof(TownLine)) return -4;
    const uint8_t *p = (const uint8_t *)(h + 1);
    t->npcs = (const TownNpc *)p;
    t->dialogs = (const TownDialog *)(p + npcs);
    t->lines = (const TownLine *)(p + npcs + dialogs);
    t->num_npcs = h->count;
    t->num_dialogs = h->reserved0;
    t->num_lines = (int)h->reserved1;

    for (int i = 0; i < t->num_npcs; i++) {
        const TownNpc *n = &t->npcs[i];
        if (n->map >= TOWN_NUM_MAPS || n->dir > DIR_RIGHT || n->sprite >= WG_NUM_NPC_SPRITES) return -5;
        if (n->dialog[0] >= t->num_dialogs || n->dialog[1] >= t->num_dialogs) return -5;
    }
    for (int i = 0; i < t->num_dialogs; i++)
        if (!t->dialogs[i].count || t->dialogs[i].first + t->dialogs[i].count > t->num_lines) return -6;
    for (int i = 0; i < t->num_lines; i++) {
        const TownLine *l = &t->lines[i];
        if (l->speaker < TOWN_SPEAKER_HEALER && l->speaker >= t->num_npcs) return -7;
        if (!memchr(l->text, '\0', sizeof(l->text))) return -7;
    }
    return 0;
}

int town_npc_present(const TownNpc *n, int after) {
    return n->sprite != NPC_RIVAL || !after;
}

int town_npc_at(const Town *t, int map, int after, int x, int y) {
    for (int i = 0; i < t->num_npcs; i++) {
        const TownNpc *n = &t->npcs[i];
        if (n->map == map && n->x == x && n->y == y && town_npc_present(n, after)) return i;
    }
    return -1;
}

int town_solid(const Town *t, int map, int after, int x, int y) {
    const LevelMap *m = &t->maps[map];
    if (level_is_exit(m, x, y) && (!after || map == ZONE_TICKETS)) return 1;
    return level_solid(m, 0, x, y) || town_npc_at(t, map, after, x, y) >= 0;
}

int town_rival_sees(const Town *t, int map, int after, int x, int y) {
    for (int i = 0; i < t->num_npcs; i++) {
        const TownNpc *n = &t->npcs[i];
        if (n->map != map || n->sprite != NPC_RIVAL || !town_npc_present(n, after)) continue;
        int dx, dy, cx = n->x, cy = n->y;
        level_step(n->dir, &dx, &dy);
        while (!town_solid(t, map, after, cx += dx, cy += dy))
            if (cx == x && cy == y) return i;
    }
    return -1;
}

const TownLine *town_line(const Town *t, int dialog, int page) {
    if (dialog < 0 || dialog >= t->num_dialogs || page < 0 || page >= t->dialogs[dialog].count) return NULL;
    return &t->lines[t->dialogs[dialog].first + page];
}

int zone_indoor(int zone) {
    return zone == ZONE_LAB || zone == ZONE_ENTRANCE || zone == ZONE_TICKETS;
}

int zone_link(int zone, char cell, char *arrive) {
    static const struct { uint8_t from, to; char cell, arrive; } LINKS[] = {
        { ZONE_ISLAND,   ZONE_LAB,      CELL_DOOR,     CELL_DOOR },
        { ZONE_LAB,      ZONE_ISLAND,   CELL_DOOR,     CELL_DOOR },
        { ZONE_ISLAND,   ZONE_ENTRANCE, CELL_EXIT,     CELL_ENTRANCE },
        { ZONE_ENTRANCE, ZONE_ISLAND,   CELL_ENTRANCE, CELL_EXIT },
        { ZONE_ENTRANCE, ZONE_RESERVE,  CELL_EXIT,     CELL_ENTRANCE },
        { ZONE_RESERVE,  ZONE_ENTRANCE, CELL_ENTRANCE, CELL_EXIT },
        { ZONE_RESERVE,  ZONE_TICKETS,  CELL_EXIT,     CELL_DOOR },
        { ZONE_TICKETS,  ZONE_RESERVE,  CELL_DOOR,     CELL_EXIT },
    };
    for (size_t i = 0; i < sizeof LINKS / sizeof LINKS[0]; i++)
        if (LINKS[i].from == zone && LINKS[i].cell == cell) {
            *arrive = LINKS[i].arrive;
            return LINKS[i].to;
        }
    return -1;
}
