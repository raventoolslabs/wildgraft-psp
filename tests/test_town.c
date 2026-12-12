/* test_town.c — Isla Coral: se llega a todas partes, la salida exige la primera
 * fusión y los diálogos están completos. */
#include "wg_test.h"
#include "town.h"

static Town town;
static unsigned char seen[64][64];

static void flood(int map, int fused, int x, int y) {
    static int queue[64 * 64][2];
    int head = 0, tail = 0;
    memset(seen, 0, sizeof seen);
    queue[tail][0] = x; queue[tail++][1] = y;
    seen[y][x] = 1;
    while (head < tail) {
        int cx = queue[head][0], cy = queue[head++][1];
        for (int d = 0; d < 4; d++) {
            int dx, dy;
            level_step(d, &dx, &dy);
            if (town_solid(&town, map, fused, cx + dx, cy + dy) || seen[cy + dy][cx + dx]) continue;
            seen[cy + dy][cx + dx] = 1;
            queue[tail][0] = cx + dx; queue[tail++][1] = cy + dy;
        }
    }
}

static int next_to(int x, int y) {
    for (int d = 0; d < 4; d++) {
        int dx, dy;
        level_step(d, &dx, &dy);
        if (x + dx >= 0 && y + dy >= 0 && seen[y + dy][x + dx]) return 1;
    }
    return 0;
}

/* ¿Se pisa (reach = 1) o se toca (reach = 0) alguna casilla de ese tipo? */
static int found(int map, int (*is)(const LevelMap *, int, int), int reach) {
    const LevelMap *m = &town.maps[map];
    for (int y = 0; y < m->info->h; y++)
        for (int x = 0; x < m->info->w; x++)
            if (is(m, x, y) && (reach ? seen[y][x] : next_to(x, y))) return 1;
    return 0;
}

int main(void) {
    static const char *const FILES[TOWN_NUM_MAPS] = { "data/isla_coral.bin", "data/telar_coral.bin" };
    unsigned char *maps[TOWN_NUM_MAPS];
    long n = 0;
    for (int i = 0; i < TOWN_NUM_MAPS; i++) {
        maps[i] = wg_read_file(FILES[i], &n);
        CHECK(maps[i] && level_open(&town.maps[i], maps[i], (size_t)n) == 0);
        CHECK_EQ_INT(town.maps[i].num_rivals, 0);
        /* La cámara no puede salirse de la textura de 960x544 ni del mapa. */
        CHECK(town.maps[i].info->w >= 15 && town.maps[i].info->w <= 30);
        CHECK(town.maps[i].info->h >= 9 && town.maps[i].info->h <= 17);
    }
    unsigned char *buf = wg_read_file("data/town.bin", &n);
    CHECK(buf && town_open(&town, buf, (size_t)n) == 0);
    CHECK(town_open(&town, buf, (size_t)n - 1) < 0);

    const LevelInfo *island = town.maps[TOWN_MAP_ISLAND].info, *lab = town.maps[TOWN_MAP_LAB].info;
    int x, y;
    for (int fused = 0; fused < 2; fused++) {
        flood(TOWN_MAP_ISLAND, fused, island->start_x, island->start_y);
        CHECK(found(TOWN_MAP_ISLAND, level_is_door, 1));
        CHECK_EQ_INT(found(TOWN_MAP_ISLAND, level_is_exit, 1), fused);
        CHECK(found(TOWN_MAP_ISLAND, level_is_exit, 0));
        for (int i = 0; i < town.num_npcs; i++)
            if (town.npcs[i].map == TOWN_MAP_ISLAND) CHECK(next_to(town.npcs[i].x, town.npcs[i].y));
        /* Al salir del Telar se aparece bajo la puerta, y desde ahí se sigue. */
        CHECK(town_find_door(&town, TOWN_MAP_ISLAND, &x, &y));
        CHECK(seen[y + 1][x]);

        flood(TOWN_MAP_LAB, fused, lab->start_x, lab->start_y);
        CHECK(found(TOWN_MAP_LAB, level_is_door, 1));
        CHECK(found(TOWN_MAP_LAB, level_is_machine, 0));
        for (int i = 0; i < town.num_npcs; i++)
            if (town.npcs[i].map == TOWN_MAP_LAB) CHECK(next_to(town.npcs[i].x, town.npcs[i].y));
    }

    for (int i = 0; i < town.num_npcs; i++) {
        const TownNpc *c = &town.npcs[i];
        CHECK_EQ_INT(town_npc_at(&town, c->map, c->x, c->y), i);
        CHECK(town_solid(&town, c->map, 1, c->x, c->y));
        CHECK(!level_solid(&town.maps[c->map], 0, c->x, c->y));
    }
    for (int d = 0; d < town.num_dialogs; d++) {
        int pages = 0;
        while (town_line(&town, d, pages)) CHECK(town_line(&town, d, pages++)->text[0] != '\0');
        CHECK_EQ_INT(pages, town.dialogs[d].count);
    }
    CHECK(town_line(&town, town.num_dialogs, 0) == NULL);
    CHECK_EQ_INT(town.npcs[town_line(&town, TOWN_DLG_WELCOME, 0)->speaker].sprite, NPC_NAKAYAMA);
    CHECK_EQ_INT(town_line(&town, TOWN_DLG_LOOM_IDLE, 0)->speaker, TOWN_SPEAKER_LOOM);

    for (int i = 0; i < TOWN_NUM_MAPS; i++) free(maps[i]);
    free(buf);
    WG_TEST_REPORT("town");
}
