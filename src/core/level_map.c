/* level_map.c — Nivel por casillas (ver level_map.h). */
#include "level_map.h"
#include <string.h>

typedef char assert_level_info[(sizeof(LevelInfo) == 32) ? 1 : -1];
typedef char assert_level_rival[(sizeof(LevelRival) == 116) ? 1 : -1];

int level_open(LevelMap *m, const void *buf, size_t size) {
    const BlobHeader *h = (const BlobHeader *)buf;
    if (!buf || size < sizeof(*h) + sizeof(LevelInfo)) return -1;
    if (h->magic != WG_MAGIC_LEVEL || h->version != 4) return -2;
    if (h->record_size != sizeof(LevelRival) || h->count > WG_LEVEL_MAX_RIVALS) return -3;
    const LevelInfo *info = (const LevelInfo *)(h + 1);
    size_t cells = ((size_t)info->w * info->h + 3) & ~(size_t)3;
    if (size < sizeof(*h) + sizeof(*info) + cells + (size_t)h->count * sizeof(LevelRival)) return -4;
    m->info = info;
    m->grid = (const char *)(info + 1);
    m->rivals = (const LevelRival *)(const void *)(m->grid + cells);
    m->num_rivals = h->count;
    return 0;
}

int level_scenery(const LevelMap *m) {
    return m->info->scenery < WG_NUM_SCENERIES ? m->info->scenery : SCENERY_SAVANNA;
}

void level_step(int dir, int *dx, int *dy) {
    *dx = dir == DIR_RIGHT ? 1 : dir == DIR_LEFT ? -1 : 0;
    *dy = dir == DIR_DOWN ? 1 : dir == DIR_UP ? -1 : 0;
}

int level_opposite(int dir) {
    return dir ^ 1;
}

int level_exit_open(const LevelMap *m, uint16_t beaten) {
    return (beaten & m->info->required) == m->info->required;
}

char level_cell(const LevelMap *m, int x, int y) {
    if (x < 0 || y < 0 || x >= m->info->w || y >= m->info->h) return 'T';
    return m->grid[y * m->info->w + x];
}

int level_is_exit(const LevelMap *m, int x, int y) {
    return level_cell(m, x, y) == CELL_EXIT;
}

static int is_floor(char c) {
    return c != '\0' && strchr(".fg:s=", c) != NULL;
}

int level_beside(const LevelMap *m, char symbol, int *x, int *y, int *dir) {
    for (int cy = 0; cy < m->info->h; cy++)
        for (int cx = 0; cx < m->info->w; cx++) {
            if (level_cell(m, cx, cy) != symbol) continue;
            for (int d = DIR_RIGHT; d >= DIR_UP; d--) {   /* mejor al lado que detrás */
                int dx, dy;
                level_step(d, &dx, &dy);
                if (!is_floor(level_cell(m, cx + dx, cy + dy))) continue;
                *x = cx + dx;
                *y = cy + dy;
                *dir = d;
                return 1;
            }
        }
    return 0;
}

int level_rival_at(const LevelMap *m, int x, int y) {
    for (int i = 0; i < m->num_rivals; i++)
        if (m->rivals[i].x == x && m->rivals[i].y == y) return i;
    return -1;
}

int level_solid(const LevelMap *m, uint16_t beaten, int x, int y) {
    char c = level_cell(m, x, y);
    if (strchr("TPWRBOMH", c)) return 1;
    if (c == CELL_EXIT && !level_exit_open(m, beaten)) return 1;
    return level_rival_at(m, x, y) >= 0;
}

int level_sees(const LevelMap *m, uint16_t beaten, int i, int x, int y) {
    const LevelRival *r = &m->rivals[i];
    int dx, dy;
    level_step(r->dir, &dx, &dy);
    for (int s = 1; s <= WG_LEVEL_VISION; s++) {
        int cx = r->x + dx * s, cy = r->y + dy * s;
        if (level_solid(m, beaten, cx, cy)) return 0;
        if (cx == x && cy == y) return 1;
    }
    return 0;
}

int level_spotted_by(const LevelMap *m, uint16_t beaten, int x, int y) {
    for (int i = 0; i < m->num_rivals; i++)
        if (!(beaten & (1u << i)) && level_sees(m, beaten, i, x, y)) return i;
    return -1;
}
