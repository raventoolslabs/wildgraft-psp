/* walker.c — Andar por casillas (ver walker.h). */
#include "walker.h"
#include "../psp/gfx.h"
#include "../psp/ui.h"
#include <pspctrl.h>

#define TILE WALKER_TILE
#define STEP_SECS 0.15f

static const unsigned int DIR_BUTTON[4] = {
    PSP_CTRL_UP, PSP_CTRL_DOWN, PSP_CTRL_LEFT, PSP_CTRL_RIGHT
};

void walker_init(Walker *w, uint8_t *x, uint8_t *y, uint8_t *dir) {
    *w = (Walker){ 0 };
    w->x = x;
    w->y = y;
    w->dir = dir;
    w->want_dir = -1;
}

static int held_direction(int want, const WgInput *in) {
    for (int d = 0; d < 4; d++)
        if (in->pressed & DIR_BUTTON[d]) want = d;
    if (want >= 0 && (in->buttons & DIR_BUTTON[want])) return want;
    for (int d = 0; d < 4; d++)
        if (in->buttons & DIR_BUTTON[d]) return d;
    return -1;
}

WalkerState walker_update(Walker *w, const WgInput *in, float dt) {
    w->want_dir = held_direction(w->want_dir, in);
    if (!w->moving) {
        w->move_t = 1.0f;
        return WALKER_IDLE;
    }
    w->move_t += dt / STEP_SECS;
    if (w->move_t < 1.0f) return WALKER_MOVING;
    w->moving = 0;
    return WALKER_ARRIVED;
}

int walker_start(Walker *w, WalkerSolid solid, const void *ctx) {
    if (w->want_dir < 0) return 0;
    int x, y;
    *w->dir = (uint8_t)w->want_dir;
    walker_facing(w, &x, &y);
    if (solid(ctx, x, y)) return -1;
    w->from_x = *w->x;
    w->from_y = *w->y;
    *w->x = (uint8_t)x;
    *w->y = (uint8_t)y;
    w->moving = 1;
    /* Lo que sobró del paso anterior: sin tirones al encadenarlos. */
    float extra = w->move_t - 1.0f;
    w->move_t = extra < 0.0f ? 0.0f : extra < 0.9f ? extra : 0.9f;
    w->steps++;
    return 1;
}

void walker_facing(const Walker *w, int *x, int *y) {
    int dx, dy;
    level_step(*w->dir, &dx, &dy);
    *x = *w->x + dx;
    *y = *w->y + dy;
}

void walker_pixel(const Walker *w, int *x, int *y) {
    *x = *w->x * TILE;
    *y = *w->y * TILE;
    if (w->moving) {
        float left = 1.0f - w->move_t;
        if (left < 0.0f) left = 0.0f;
        *x += (int)((w->from_x - *w->x) * TILE * left);
        *y += (int)((w->from_y - *w->y) * TILE * left);
    }
}

/* Media casilla de zancada y media con los pies juntos, alternando el pie: sin
 * la postura intermedia, al encadenar pasos parece que patina. */
int walker_frame(const Walker *w) {
    if (!w->moving || w->move_t >= 0.5f) return 0;
    return 1 + (w->steps & 1);
}

int walker_row(const Walker *w) {
    return w->moving && w->from_y > *w->y ? w->from_y : *w->y;
}

static int clampi(int v, int lo, int hi) {
    return v < lo ? lo : v > hi ? hi : v;
}

void walker_camera(const Walker *w, const LevelMap *m, int *cam_x, int *cam_y) {
    int x, y;
    walker_pixel(w, &x, &y);
    *cam_x = clampi(x + TILE / 2 - WG_SCR_W / 2, 0, m->info->w * TILE - WG_SCR_W);
    *cam_y = clampi(y + 4 - WG_SCR_H / 2, 0, m->info->h * TILE - WG_SCR_H);
}

static int on_screen(int x, int y) {
    return x >= -TILE && y >= -TILE && x <= WG_SCR_W + TILE && y <= WG_SCR_H + TILE;
}

static void draw_shadow(int x, int y) {
    static const struct { int y, h, w; } SHADOW[5] = {
        { 23, 1, 12 }, { 24, 1, 18 }, { 25, 4, 22 }, { 29, 1, 18 }, { 30, 1, 12 }
    };
    for (int i = 0; i < 5; i++)
        wg_ui_rect(x + (TILE - SHADOW[i].w) / 2, y + SHADOW[i].y, SHADOW[i].w, SHADOW[i].h, 0x4d000000u);
}

void walker_draw_hero(const AppContext *app, int hero, int dir, int frame, int x, int y) {
    if (!on_screen(x, y)) return;
    draw_shadow(x, y);
    /* El cuerpo sube 1 px en la zancada; la sombra se queda en el suelo. */
    app_draw_hero(app, hero, dir, frame, x + (TILE - WG_SPR_W) / 2,
                  y + TILE - 3 - WG_SPR_H - (frame != 0), 1, 0);
}

void walker_draw_npc(const AppContext *app, int sprite, int dir, int x, int y) {
    if (!on_screen(x, y)) return;
    draw_shadow(x, y);
    app_draw_npc(app, sprite, dir, x + (TILE - WG_SPR_W) / 2, y + TILE - 3 - WG_SPR_H);
}

void walker_draw_doctor(const AppContext *app, int sprite, int dir, int x, int y) {
    if (!on_screen(x, y)) return;
    draw_shadow(x, y);
    app_draw_doctor(app, sprite, dir, x + (TILE - WG_SPR_W) / 2, y + TILE - 3 - WG_SPR_H);
}
