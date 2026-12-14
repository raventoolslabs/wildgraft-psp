/* test_level.c — Reserva Norte: recorrido posible, rivales ineludibles y esquivables, y verja. */
#include "wg_test.h"
#include "level_map.h"

static LevelMap map;
static unsigned char seen[64][64];

/* ¿Ve la casilla alguno de los rivales de la máscara `who`? */
static int watched(uint16_t beaten, uint16_t who, int x, int y) {
    for (int i = 0; i < map.num_rivals; i++)
        if ((who >> i & 1) && level_sees(&map, beaten, i, x, y)) return 1;
    return 0;
}

/* Recorre el nivel desde (x0,y0) sin pisar lo que ven los rivales de `avoid`. */
static void flood_from(int x0, int y0, uint16_t beaten, uint16_t avoid) {
    static int queue[64 * 64][2];
    int head = 0, tail = 0;
    memset(seen, 0, sizeof seen);
    queue[tail][0] = x0; queue[tail++][1] = y0;
    seen[y0][x0] = 1;
    while (head < tail) {
        int x = queue[head][0], y = queue[head++][1];
        for (int d = 0; d < 4; d++) {
            int dx, dy;
            level_step(d, &dx, &dy);
            int nx = x + dx, ny = y + dy;
            if (level_solid(&map, beaten, nx, ny) || seen[ny][nx]) continue;
            if (watched(beaten, avoid, nx, ny)) continue;
            seen[ny][nx] = 1;
            queue[tail][0] = nx; queue[tail++][1] = ny;
        }
    }
}

static void flood(uint16_t beaten, uint16_t avoid) {
    flood_from(map.info->start_x, map.info->start_y, beaten, avoid);
}

static int exit_reached(void) {
    for (int y = 0; y < map.info->h; y++)
        for (int x = 0; x < map.info->w; x++)
            if (seen[y][x] && level_is_exit(&map, x, y)) return 1;
    return 0;
}

int main(void) {
    long n = 0;
    unsigned char *buf = wg_read_file("data/reserva_norte.bin", &n);
    CHECK(buf && level_open(&map, buf, (size_t)n) == 0);
    if (!buf) WG_TEST_REPORT("level");
    CHECK(level_open(&map, buf, (size_t)n - 1) < 0);
    CHECK(level_open(&map, buf, (size_t)n) == 0);
    CHECK_EQ_INT(map.info->w, 30);
    CHECK_EQ_INT(map.info->h, 17);
    CHECK_EQ_INT(map.num_rivals, 10);
    /* Se combate en el bosque; un valor fuera de rango cae en la sabana neutra. */
    CHECK_EQ_INT(level_scenery(&map), SCENERY_FOREST);
    LevelInfo bad = *map.info;
    LevelMap odd = map;
    bad.scenery = WG_NUM_SCENERIES;
    odd.info = &bad;
    CHECK_EQ_INT(level_scenery(&odd), SCENERY_SAVANNA);
    CHECK(!level_solid(&map, 0, map.info->start_x, map.info->start_y));
    CHECK(level_solid(&map, 0, -1, 0) && level_solid(&map, 0, 0, map.info->h));

    const uint16_t all = 0x3FF, required = map.info->required, optional = all & ~required;
    int num_optional = 0;
    for (int i = 0; i < map.num_rivals; i++) num_optional += optional >> i & 1;
    CHECK_EQ_INT(num_optional, 4);
    CHECK_EQ_INT(required & ~all, 0);
    CHECK(level_exit_open(&map, required) && level_exit_open(&map, all));
    CHECK(!level_exit_open(&map, 0) && !level_exit_open(&map, optional));
    flood(0x1FF, 0);
    CHECK(!exit_reached());
    flood(required, 0);
    CHECK(exit_reached());

    /* A los cuatro optativos se les esquiva en la misma ida, y también a la vuelta. */
    flood(required, optional);
    CHECK(exit_reached());
    int bx, by, bdir;
    CHECK(level_beside(&map, CELL_EXIT, &bx, &by, &bdir));
    flood_from(bx, by, required, optional);
    CHECK(seen[map.info->start_y][map.info->start_x]);

    /* Cada obligatorio corta el paso, y al pararse ante él ya se ha visto a los anteriores. */
    for (int i = 0; i < map.num_rivals; i++) {
        if (!(required >> i & 1)) continue;
        flood(all, (uint16_t)(1u << i));
        CHECK(!exit_reached());
        for (int j = i + 1; j < map.num_rivals; j++) {
            int dx, dy;
            level_step(map.rivals[j].dir, &dx, &dy);
            CHECK(!seen[map.rivals[j].y + dy][map.rivals[j].x + dx]);
        }
    }

    for (int i = 0; i < map.num_rivals; i++) {
        const LevelRival *r = &map.rivals[i];
        int dx, dy;
        level_step(r->dir, &dx, &dy);
        CHECK_EQ_INT(level_rival_at(&map, r->x, r->y), i);
        CHECK_EQ_INT(level_spotted_by(&map, 0, r->x + dx, r->y + dy), i);
        CHECK(level_spotted_by(&map, (uint16_t)(1u << i), r->x + dx, r->y + dy) != i);
        level_step(level_opposite(r->dir), &dx, &dy);
        CHECK(!level_sees(&map, 0, i, r->x + dx, r->y + dy));
    }
    /* Se entra por el sur y se vuelve por la verja, siempre sobre suelo. */
    int x, y, dir;
    CHECK(level_beside(&map, CELL_ENTRANCE, &x, &y, &dir));
    CHECK(x == map.info->start_x && y == map.info->start_y && dir == map.info->start_dir);
    CHECK(level_beside(&map, CELL_EXIT, &x, &y, &dir));
    CHECK(dir == DIR_RIGHT && level_spotted_by(&map, all, x, y) < 0);
    CHECK(!level_beside(&map, CELL_HEALER, &x, &y, &dir));

    int xp = 0;
    for (int i = 0; i < map.num_rivals; i++) {
        const LevelRival *r = &map.rivals[i];
        CHECK_EQ_INT(r->sprite, i);
        CHECK(r->first < r->last && r->level >= 1 && r->xp > 0);
        xp += r->xp;
    }
    CHECK_EQ_INT(xp, 200);
    free(buf);
    WG_TEST_REPORT("level");
}
