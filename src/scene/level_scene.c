/* level_scene.c — Reserva explorable (ver level_scene.h). Las reglas de paso y
 * visión están en core/level_map.c; la posición vive en app->progress. */
#include "level_scene.h"
#include "explore_ui.h"
#include "../psp/audio.h"
#include "../psp/gfx.h"
#include "../psp/sprite.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <stdio.h>

#define TILE WALKER_TILE

static void open_dialog(LevelScene *s, LevelDialog d, int rival) {
    s->phase = LEVEL_DIALOG;
    s->dialog = d;
    s->rival = rival;
}

/* Al quedarse quieto en una casilla, ¿te ve alguien? */
static void check_tile(LevelScene *s) {
    Progress *p = &s->app->progress;
    const LevelMap *m = &s->app->level;
    int i = level_spotted_by(m, p->beaten, p->at.x, p->at.y);
    if (i < 0) return;
    s->phase = LEVEL_ALERT;
    s->rival = i;
    s->alert_t = EXPLORE_ALERT_SECS;
    p->at.dir = (uint8_t)level_opposite(m->rivals[i].dir);
}

void level_scene_init(LevelScene *s, AppContext *app) {
    Place *at = &app->progress.at;
    *s = (LevelScene){ 0 };
    s->app = app;
    s->rival = -1;
    walker_init(&s->walker, &at->x, &at->y, &at->dir);
    check_tile(s);
}

static int solid(const void *ctx, int x, int y) {
    const AppContext *app = (const AppContext *)ctx;
    return level_solid(&app->level, app->progress.beaten, x, y);
}

static SceneId walk(LevelScene *s, const WgInput *in, float dt) {
    const Progress *p = &s->app->progress;
    WalkerState st = walker_update(&s->walker, in, dt);
    if (st == WALKER_MOVING) return SCENE_STAY;
    if (st == WALKER_ARRIVED) {
        SceneId next = app_travel(s->app, level_cell(&s->app->level, p->at.x, p->at.y));
        if (next != SCENE_STAY) return next;
        check_tile(s);
        if (s->phase != LEVEL_WALK) return SCENE_STAY;
    }
    if (walker_start(&s->walker, solid, s->app) > 0) return SCENE_STAY;
    if (in->pressed & PSP_CTRL_CROSS) {
        int x, y;
        walker_facing(&s->walker, &x, &y);
        int i = level_rival_at(&s->app->level, x, y);
        if (i >= 0) open_dialog(s, (p->beaten & (1u << i)) ? DLG_TALK : DLG_CHALLENGE, i);
    } else if (in->pressed & PSP_CTRL_START) {
        s->phase = LEVEL_MENU;
        s->menu_sel = 0;
    }
    return SCENE_STAY;
}

SceneId level_scene_update(LevelScene *s, const WgInput *in, float dt) {
    AppContext *app = s->app;
    switch (s->phase) {
    case LEVEL_WALK:
        return walk(s, in, dt);
    case LEVEL_ALERT:
        s->alert_t -= dt;
        if (s->alert_t <= 0.0f) open_dialog(s, DLG_CHALLENGE, s->rival);
        break;
    case LEVEL_DIALOG:
        if (!(in->pressed & PSP_CTRL_CROSS)) break;
        if (s->dialog == DLG_CHALLENGE)
            return app_prepare_battle(app, s->rival) ? SCENE_BATTLE : SCENE_TITLE;
        s->phase = LEVEL_WALK;
        s->rival = -1;
        check_tile(s);
        break;
    case LEVEL_MENU:
        if (in->pressed & (PSP_CTRL_UP | PSP_CTRL_DOWN)) { s->menu_sel ^= 1; wg_sfx_play(WG_SFX_CURSOR); }
        if ((in->pressed & PSP_CTRL_CROSS) && s->menu_sel == 1) {
            app_progress_save(app);
            return SCENE_TITLE;
        }
        if (in->pressed & (PSP_CTRL_CROSS | PSP_CTRL_CIRCLE | PSP_CTRL_START)) s->phase = LEVEL_WALK;
        break;
    }
    return SCENE_STAY;
}

/* ------------------------------------------------------------------ dibujo -- */

static void draw_dialog(const LevelScene *s, int top) {
    const LevelRival *r = &s->app->level.rivals[s->rival];
    char name[40], text[96], meta[24];
    wg_ascii_fold(r->name, name, sizeof name);
    wg_ascii_fold(r->line, text, sizeof text);
    snprintf(meta, sizeof meta, "NIVEL %d", r->level);
    DialogBox box = { WG_COL_NARANJA, "DOCTOR DEL TELAR A LA VISTA!", meta, name, text, "Combatir", NULL };
    if (s->dialog == DLG_TALK)
        box = (DialogBox){ WG_COL_TEAL, "YA DERROTADO", "", name,
                           "Buen combate. Tu criatura esta muy bien tejida.", "Cerrar", NULL };
    explore_draw_dialog(&box, top);
}

void level_scene_render(LevelScene *s, float fps) {
    (void)fps;
    const Progress *p = &s->app->progress;
    const LevelMap *m = &s->app->level;
    int px, py, cam_x, cam_y;
    walker_pixel(&s->walker, &px, &py);
    walker_camera(&s->walker, m, &cam_x, &cam_y);

    wg_gfx_begin();
    wg_text_begin();
    wg_sprite_map(s->app->level_tex, cam_x, cam_y);
    if (!level_exit_open(m, p->beaten)) explore_draw_gate(m, cam_x, cam_y);

    /* Por filas de arriba abajo: el de más abajo tapa al de detrás. */
    for (int row = 0; row < m->info->h; row++) {
        for (int i = 0; i < m->num_rivals; i++) {
            const LevelRival *r = &m->rivals[i];
            if (r->y != row) continue;
            walker_draw_doctor(s->app, r->sprite, r->dir, r->x * TILE - cam_x, r->y * TILE - cam_y);
        }
        if (row == walker_row(&s->walker))
            walker_draw_hero(s->app, p->hero, p->at.dir, walker_frame(&s->walker), px - cam_x, py - cam_y);
    }

    if (s->phase == LEVEL_ALERT)
        explore_draw_alert(m->rivals[s->rival].x * TILE - cam_x, m->rivals[s->rival].y * TILE - cam_y);
    explore_draw_place(m);
    if (s->phase == LEVEL_DIALOG) draw_dialog(s, py - cam_y > 136);
    if (s->phase == LEVEL_MENU) explore_draw_pause(s->menu_sel, "Guardar y salir");

    wg_gfx_finish();
    wg_gfx_present();
}
