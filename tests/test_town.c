/* test_town.c — Pueblo, Telar, entrada y taquilla: se llega a todas partes, se va y se vuelve
 * entre zonas y los diálogos están completos. */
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
static int found(int map, char symbol, int reach) {
    const LevelMap *m = &town.maps[map];
    for (int y = 0; y < m->info->h; y++)
        for (int x = 0; x < m->info->w; x++)
            if (level_cell(m, x, y) == symbol && (reach ? seen[y][x] : next_to(x, y))) return 1;
    return 0;
}

int main(void) {
    static const char *const FILES[TOWN_NUM_MAPS] = { "data/isla_coral.bin", "data/telar_coral.bin", "data/taquilla_norte.bin",
                                                       "data/entrada_norte.bin" };
    unsigned char *maps[TOWN_NUM_MAPS];
    long n = 0;
    for (int i = 0; i < TOWN_NUM_MAPS; i++) {
        maps[i] = wg_read_file(FILES[i], &n);
        CHECK(maps[i] && level_open(&town.maps[i], maps[i], (size_t)n) == 0);
        CHECK_EQ_INT(town.maps[i].num_rivals, 0);
        CHECK(town.maps[i].info->scenery < WG_NUM_SCENERIES);
        /* La cámara no puede salirse de la textura de 960x544 ni del mapa. */
        CHECK(town.maps[i].info->w >= 15 && town.maps[i].info->w <= 30);
        CHECK(town.maps[i].info->h >= 9 && town.maps[i].info->h <= 17);
    }
    unsigned char *buf = wg_read_file("data/town.bin", &n);
    CHECK(buf && town_open(&town, buf, (size_t)n) == 0);
    CHECK(town_open(&town, buf, (size_t)n - 1) < 0);

    const LevelInfo *island = town.maps[ZONE_ISLAND].info, *lab = town.maps[ZONE_LAB].info;
    CHECK_EQ_INT(level_scenery(&town.maps[ZONE_TICKETS]), SCENERY_FOREST);  /* duelo con el rival */
    int x, y, dir;
    for (int fused = 0; fused < 2; fused++) {
        flood(ZONE_ISLAND, fused, island->start_x, island->start_y);
        CHECK(found(ZONE_ISLAND, CELL_DOOR, 1));
        CHECK_EQ_INT(found(ZONE_ISLAND, CELL_EXIT, 1), fused);
        CHECK(found(ZONE_ISLAND, CELL_EXIT, 0));
        for (int i = 0; i < town.num_npcs; i++)
            if (town.npcs[i].map == ZONE_ISLAND) CHECK(next_to(town.npcs[i].x, town.npcs[i].y));
        /* Al salir del Telar se aparece bajo la puerta, y desde ahí se sigue. */
        CHECK(level_beside(&town.maps[ZONE_ISLAND], CELL_DOOR, &x, &y, &dir));
        CHECK(seen[y][x] && dir == DIR_DOWN);

        flood(ZONE_LAB, fused, lab->start_x, lab->start_y);
        CHECK(found(ZONE_LAB, CELL_DOOR, 1));
        CHECK(found(ZONE_LAB, CELL_MACHINE, 0));
        CHECK(found(ZONE_LAB, CELL_HEALER, 0));
        for (int i = 0; i < town.num_npcs; i++)
            if (town.npcs[i].map == ZONE_LAB) CHECK(next_to(town.npcs[i].x, town.npcs[i].y));
    }

    for (int i = 0; i < town.num_npcs; i++) {
        const TownNpc *c = &town.npcs[i];
        CHECK_EQ_INT(town_npc_at(&town, c->map, 0, c->x, c->y), i);
        CHECK_EQ_INT(town_solid(&town, c->map, 1, c->x, c->y), c->sprite != NPC_RIVAL);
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

    /* Junto a la cápsula se despierta tras perder: a su lado, no detrás. */
    CHECK(level_beside(&town.maps[ZONE_LAB], CELL_HEALER, &x, &y, &dir));
    CHECK(x == 3 && y == 6 && dir == DIR_RIGHT);

    /* Taquilla: el rival te ve nada más entrar y solo se va si lo vences. */
    CHECK(level_beside(&town.maps[ZONE_TICKETS], CELL_DOOR, &x, &y, &dir));
    int rival = town_rival_sees(&town, ZONE_TICKETS, 0, x, y);
    CHECK(rival >= 0 && town.npcs[rival].sprite == NPC_RIVAL);
    CHECK_EQ_INT(town_rival_sees(&town, ZONE_TICKETS, 1, x, y), -1);
    CHECK_EQ_INT(town_rival_sees(&town, ZONE_TICKETS, 0, x, y + 1), -1);
    CHECK_EQ_INT(town_rival_sees(&town, ZONE_ISLAND, 0, 14, 5), -1);
    for (int after = 0; after < 2; after++) {
        flood(ZONE_TICKETS, after, x, y);
        CHECK(found(ZONE_TICKETS, CELL_DOOR, 1));
        CHECK(found(ZONE_TICKETS, CELL_EXIT, 0) && !found(ZONE_TICKETS, CELL_EXIT, 1));
    }

    /* Entrada: de la puerta del pueblo a la de la reserva, con el guía tras el mostrador. */
    const LevelMap *entrance = &town.maps[ZONE_ENTRANCE];
    CHECK(level_beside(entrance, CELL_ENTRANCE, &x, &y, &dir) && dir == DIR_UP);
    flood(ZONE_ENTRANCE, 1, x, y);
    CHECK(found(ZONE_ENTRANCE, CELL_ENTRANCE, 1) && found(ZONE_ENTRANCE, CELL_EXIT, 1));
    CHECK(level_beside(entrance, CELL_EXIT, &x, &y, &dir) && dir == DIR_DOWN && seen[y][x]);
    for (int i = 0; i < town.num_npcs; i++) {
        const TownNpc *c = &town.npcs[i];
        if (c->sprite != NPC_GUIDE) continue;
        CHECK(c->map == ZONE_ENTRANCE && level_cell(entrance, c->x, c->y + 1) == 'O' && seen[c->y + 2][c->x]);
    }

    /* Cada paso entre zonas tiene vuelta y deja en un sitio desde el que seguir. */
    unsigned char *res = wg_read_file("data/reserva_norte.bin", &n);
    LevelMap reserve;
    CHECK(res && level_open(&reserve, res, (size_t)n) == 0);
    int links = 0;
    CHECK(!zone_indoor(ZONE_ISLAND) && !zone_indoor(ZONE_RESERVE));
    CHECK(zone_indoor(ZONE_LAB) && zone_indoor(ZONE_ENTRANCE) && zone_indoor(ZONE_TICKETS));
    for (int z = 0; z < WG_NUM_ZONES; z++)
        for (const char *c = "EDS"; *c; c++) {
            char arrive, back;
            int to = zone_link(z, *c, &arrive);
            if (to < 0) continue;
            links++;
            CHECK(zone_indoor(z) || zone_indoor(to));     /* hoy todo paso cruza una puerta */
            CHECK_EQ_INT(zone_link(to, arrive, &back), z);
            CHECK_EQ_INT(back, *c);
            CHECK(level_beside(to == ZONE_RESERVE ? &reserve : &town.maps[to], arrive, &x, &y, &dir));
        }
    CHECK_EQ_INT(links, 8);
    CHECK_EQ_INT(town.npcs[town_line(&town, TOWN_DLG_RIVAL, 0)->speaker].sprite, NPC_RIVAL);
    CHECK_EQ_INT(town_line(&town, TOWN_DLG_TURNSTILE, 0)->speaker, TOWN_SPEAKER_TURNSTILE);
    free(res);

    for (int i = 0; i < TOWN_NUM_MAPS; i++) free(maps[i]);
    free(buf);
    WG_TEST_REPORT("town");
}
