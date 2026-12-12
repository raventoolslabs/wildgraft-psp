/* level_scene.c — Reserva explorable (ver level_scene.h). Las reglas de paso y
 * visión están en core/level_map.c; la posición vive en app->progress. */
#include "level_scene.h"
#include "explore_ui.h"
#include "../psp/gfx.h"
#include "../psp/sprite.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <stdio.h>

#define TILE WALKER_TILE
#define ALERT_SECS 0.6f

#define COL_PIP    0xff868a6fu   /* #6f8a86 */

static void open_dialog(LevelScene *s, LevelDialog d, int rival) {
    s->phase = LEVEL_DIALOG;
    s->dialog = d;
    s->rival = rival;
}

/* Al quedarse quieto en una casilla: ¿te ve alguien?, ¿es la salida? */
static void check_tile(LevelScene *s) {
    Progress *p = &s->app->progress;
    const LevelMap *m = &s->app->level;
    int i = level_spotted_by(m, p->beaten, p->x, p->y);
    if (i >= 0) {
        s->phase = LEVEL_ALERT;
        s->rival = i;
        s->alert_t = ALERT_SECS;
        p->dir = (uint8_t)level_opposite(m->rivals[i].dir);
    } else if (level_is_exit(m, p->x, p->y)) {
        open_dialog(s, DLG_CLEAR, -1);
    }
}

void level_scene_init(LevelScene *s, AppContext *app) {
    *s = (LevelScene){ 0 };
    s->app = app;
    s->rival = -1;
    walker_init(&s->walker, &app->progress.x, &app->progress.y, &app->progress.dir);
    if (app->battle_won) {
        app->battle_won = 0;
        open_dialog(s, DLG_WON, app->battle_rival);
    } else {
        check_tile(s);
    }
}

static int solid(const void *ctx, int x, int y) {
    const AppContext *app = (const AppContext *)ctx;
    return level_solid(&app->level, app->progress.beaten, x, y);
}

static void walk(LevelScene *s, const WgInput *in, float dt) {
    const Progress *p = &s->app->progress;
    WalkerState st = walker_update(&s->walker, in, dt);
    if (st == WALKER_MOVING) return;
    if (st == WALKER_ARRIVED) {
        check_tile(s);
        if (s->phase != LEVEL_WALK) return;
    }
    if (walker_start(&s->walker, solid, s->app) > 0) return;
    if (in->pressed & PSP_CTRL_CROSS) {
        int x, y;
        walker_facing(&s->walker, &x, &y);
        int i = level_rival_at(&s->app->level, x, y);
        if (i >= 0) open_dialog(s, (p->beaten & (1u << i)) ? DLG_TALK : DLG_CHALLENGE, i);
    } else if (in->pressed & PSP_CTRL_START) {
        s->phase = LEVEL_MENU;
        s->menu_sel = 0;
    }
}

/* Aparta al protagonista de la salida: al cargar una partida terminada se puede
 * seguir andando en vez de ver otra vez el diálogo final. */
static void leave_exit(AppContext *app) {
    Progress *p = &app->progress;
    const LevelMap *m = &app->level;
    for (int d = 0; d < 4; d++) {
        int dx, dy;
        level_step(d, &dx, &dy);
        int x = p->x + dx, y = p->y + dy;
        if (level_is_exit(m, x, y) || level_solid(m, p->beaten, x, y)) continue;
        p->x = (uint8_t)x;
        p->y = (uint8_t)y;
        p->dir = (uint8_t)d;
        return;
    }
}

SceneId level_scene_update(LevelScene *s, const WgInput *in, float dt) {
    AppContext *app = s->app;
    switch (s->phase) {
    case LEVEL_WALK:
        walk(s, in, dt);
        break;
    case LEVEL_ALERT:
        s->alert_t -= dt;
        if (s->alert_t <= 0.0f) open_dialog(s, DLG_CHALLENGE, s->rival);
        break;
    case LEVEL_DIALOG:
        if (!(in->pressed & PSP_CTRL_CROSS)) break;
        if (s->dialog == DLG_CHALLENGE)
            return app_prepare_battle(app, s->rival) ? SCENE_BATTLE : SCENE_TITLE;
        if (s->dialog == DLG_CLEAR) {
            leave_exit(app);
            app_progress_save(app);
            return SCENE_TITLE;
        }
        s->phase = LEVEL_WALK;
        s->rival = -1;
        check_tile(s);
        break;
    case LEVEL_MENU:
        if (in->pressed & (PSP_CTRL_UP | PSP_CTRL_DOWN)) s->menu_sel ^= 1;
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

static void draw_hud(const LevelScene *s) {
    const Progress *p = &s->app->progress;
    const LevelMap *m = &s->app->level;
    char buf[32];

    explore_draw_place(m);
    int won = 0;
    for (int i = 0; i < m->num_rivals; i++) won += (p->beaten >> i) & 1;
    snprintf(buf, sizeof buf, "%d/%d", won, m->num_rivals);
    int wc = wg_text_width(buf, 1.0f);
    char lvl[12];
    snprintf(lvl, sizeof lvl, "NV %d", p->level);
    int wl = wg_text_width(lvl, 1.0f);
    int w = 8 + wl + 8 + m->num_rivals * 9 + 4 + wc + 8;
    int x = WG_SCR_W - 6 - w;
    wg_ui_rect(x, 5, w, 17, EXPLORE_COL_HUD);
    wg_ui_rect(x + w - 2, 5, 2, 17, WG_COL_LIMA);
    wg_text_draw(x + 8, 6, WG_COL_CALIDO, lvl);
    int px = x + 8 + wl + 8;
    for (int i = 0; i < m->num_rivals; i++, px += 9) {
        wg_ui_rombo(px + 4, 13, 4, i < won ? WG_COL_LIMA : COL_PIP);
        if (i >= won) wg_ui_rombo(px + 4, 13, 2, 0xff100d06u);
    }
    wg_text_draw(px + 4, 6, 0xffffffffu, buf);
}

static void draw_dialog(const LevelScene *s, int top) {
    const AppContext *app = s->app;
    const LevelMap *m = &app->level;
    const char *kicker = "", *action = "Continuar";
    unsigned int color = WG_COL_LIMA;
    char who[48] = "", title[80] = "", text[120] = "", meta[24] = "", creation[32];

    if (s->rival >= 0) {
        int other = !app->progress.hero;
        char job[32];
        wg_ascii_fold(m->rivals[s->rival].title[other], job, sizeof job);
        snprintf(who, sizeof who, "%s, %s", WG_HERO_NAME[other], job);
        snprintf(title, sizeof title, "%s", who);
    }
    switch (s->dialog) {
    case DLG_CHALLENGE:
        kicker = "RIVAL A LA VISTA!";
        action = "Combatir";
        color = WG_COL_NARANJA;
        snprintf(meta, sizeof meta, "NIVEL %d", app->progress.level);
        wg_ascii_fold(m->rivals[s->rival].line, text, sizeof text);
        break;
    case DLG_WON:
        kicker = "COMBATE GANADO";
        snprintf(meta, sizeof meta, "NIVEL %d", app->progress.level);
        snprintf(title, sizeof title, "Has vencido a %s", who);
        wg_ascii_fold(app->battle_fusion[0].nombre, creation, sizeof creation);
        snprintf(text, sizeof text, "%s ha subido al nivel %d.", creation, app->progress.level);
        break;
    case DLG_TALK:
        kicker = "YA DERROTADO";
        action = "Cerrar";
        color = WG_COL_TEAL;
        snprintf(text, sizeof text, "%s", level_all_beaten(m, app->progress.beaten)
                 ? "Buen combate. La verja de la salida ya esta abierta."
                 : "Buen combate. La salida esta mas adelante.");
        break;
    case DLG_CLEAR:
        kicker = "ZONA COMPLETADA";
        action = "Volver al titulo";
        wg_ascii_fold(m->info->name, creation, sizeof creation);
        snprintf(meta, sizeof meta, "%d/%d RIVALES", m->num_rivals, m->num_rivals);
        snprintf(title, sizeof title, "%s superada", creation);
        snprintf(text, sizeof text, "Has vencido a todos los rivales de la zona.");
        break;
    }
    explore_draw_dialog(&(DialogBox){ color, kicker, meta, title, text, action }, top);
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
    if (!level_all_beaten(m, p->beaten)) explore_draw_gate(m, cam_x, cam_y);

    /* Por filas de arriba abajo: el de más abajo tapa al de detrás. */
    for (int row = 0; row < m->info->h; row++) {
        for (int i = 0; i < m->num_rivals; i++) {
            const LevelRival *r = &m->rivals[i];
            if (r->y != row) continue;
            walker_draw_hero(s->app, !p->hero, r->dir, 0, r->x * TILE - cam_x, r->y * TILE - cam_y,
                             (p->beaten >> i) & 1);
        }
        if (row == walker_row(&s->walker))
            walker_draw_hero(s->app, p->hero, p->dir, walker_frame(&s->walker), px - cam_x, py - cam_y, 0);
    }

    if (s->phase == LEVEL_ALERT) {
        int ax = m->rivals[s->rival].x * TILE - cam_x + 7;
        int ay = m->rivals[s->rival].y * TILE - cam_y - 45;
        wg_ui_rect(ax, ay, 18, 20, 0xff121007u);
        wg_ui_rect(ax + 2, ay + 2, 14, 16, 0xffffffffu);
        wg_ui_rect(ax + 8, ay + 4, 3, 8, 0xff2a3ad2u);      /* #d23a2a */
        wg_ui_rect(ax + 8, ay + 14, 3, 2, 0xff2a3ad2u);
    }
    draw_hud(s);
    if (s->phase == LEVEL_DIALOG) draw_dialog(s, py - cam_y > 136);
    if (s->phase == LEVEL_MENU) explore_draw_pause(s->menu_sel, "Guardar y salir");

    wg_gfx_finish();
    wg_gfx_present();
}
