/* level_scene.c — Reserva explorable (ver level_scene.h). Las reglas de paso y
 * visión están en core/level_map.c; la posición vive en app->progress. */
#include "level_scene.h"
#include "../psp/gfx.h"
#include "../psp/sprite.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <ctype.h>
#include <stdio.h>

#define TILE 32
#define STEP_SECS  0.15f
#define ALERT_SECS 0.6f

#define COL_HUD    0xc7100d06u   /* rgba(6,13,16,.78) */
#define COL_DIALOG 0xf0100e05u   /* rgba(5,14,16,.94) */
#define COL_PIP    0xff868a6fu   /* #6f8a86 */

static const unsigned int DIR_BUTTON[4] = {
    PSP_CTRL_UP, PSP_CTRL_DOWN, PSP_CTRL_LEFT, PSP_CTRL_RIGHT
};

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
    s->want_dir = -1;
    if (app->battle_won) {
        app->battle_won = 0;
        open_dialog(s, DLG_WON, app->battle_rival);
    } else {
        check_tile(s);
    }
}

static int held_direction(LevelScene *s, const WgInput *in) {
    for (int d = 0; d < 4; d++)
        if (in->pressed & DIR_BUTTON[d]) s->want_dir = d;
    if (s->want_dir >= 0 && (in->buttons & DIR_BUTTON[s->want_dir])) return s->want_dir;
    for (int d = 0; d < 4; d++)
        if (in->buttons & DIR_BUTTON[d]) return s->want_dir = d;
    return s->want_dir = -1;
}

static void walk(LevelScene *s, const WgInput *in, float dt) {
    Progress *p = &s->app->progress;
    const LevelMap *m = &s->app->level;
    int dir = held_direction(s, in);
    float extra = 0.0f;

    if (s->moving) {
        s->move_t += dt / STEP_SECS;
        if (s->move_t < 1.0f) return;
        extra = s->move_t - 1.0f;            /* sin tirones al encadenar pasos */
        s->moving = 0;
        check_tile(s);
        if (s->phase != LEVEL_WALK) return;
    }
    if (dir >= 0) {
        int dx, dy;
        level_step(dir, &dx, &dy);
        p->dir = (uint8_t)dir;
        if (!level_solid(m, p->beaten, p->x + dx, p->y + dy)) {
            s->from_x = p->x;
            s->from_y = p->y;
            p->x = (uint8_t)(p->x + dx);
            p->y = (uint8_t)(p->y + dy);
            s->moving = 1;
            s->move_t = extra < 0.9f ? extra : 0.9f;
            s->steps++;
            return;
        }
    }
    if (in->pressed & PSP_CTRL_CROSS) {
        int dx, dy;
        level_step(p->dir, &dx, &dy);
        int i = level_rival_at(m, p->x + dx, p->y + dy);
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

/* Posición del protagonista en el mapa, en píxeles. */
static void player_pixel(const LevelScene *s, int *x, int *y) {
    const Progress *p = &s->app->progress;
    *x = p->x * TILE;
    *y = p->y * TILE;
    if (s->moving) {
        float left = 1.0f - s->move_t;
        if (left < 0.0f) left = 0.0f;
        *x += (int)((s->from_x - p->x) * TILE * left);
        *y += (int)((s->from_y - p->y) * TILE * left);
    }
}

/* Media casilla de zancada y media con los pies juntos, alternando el pie: sin
 * la postura intermedia, al encadenar pasos parece que patina. */
static int walk_frame(const LevelScene *s) {
    if (!s->moving || s->move_t >= 0.5f) return 0;
    return 1 + (s->steps & 1);
}

static int clampi(int v, int lo, int hi) {
    return v < lo ? lo : v > hi ? hi : v;
}

static void draw_character(const LevelScene *s, int hero, int dir, int frame,
                           int x, int y, int faded) {
    if (x < -TILE || y < -TILE || x > WG_SCR_W + TILE || y > WG_SCR_H + TILE) return;
    static const struct { int y, h, w; } SHADOW[5] = {
        { 23, 1, 12 }, { 24, 1, 18 }, { 25, 4, 22 }, { 29, 1, 18 }, { 30, 1, 12 }
    };
    for (int i = 0; i < 5; i++)
        wg_ui_rect(x + (TILE - SHADOW[i].w) / 2, y + SHADOW[i].y, SHADOW[i].w, SHADOW[i].h, 0x4d000000u);
    /* El cuerpo sube 1 px en la zancada; la sombra se queda en el suelo. */
    app_draw_hero(s->app, hero, dir, frame, x + (TILE - WG_SPR_W) / 2,
                  y + TILE - 3 - WG_SPR_H - (frame != 0), 1, faded);
}

static void draw_gate(const LevelMap *m, int cam_x, int cam_y) {
    for (int ty = 0; ty < m->info->h; ty++)
        for (int tx = 0; tx < m->info->w; tx++) {
            if (!level_is_exit(m, tx, ty)) continue;
            int x = tx * TILE - cam_x, y = ty * TILE - cam_y;
            if (x <= -TILE || y <= -TILE || x >= WG_SCR_W || y >= WG_SCR_H) continue;
            wg_ui_rect(x, y, TILE, TILE, 0xff2a4a6bu);                          /* #6b4a2a */
            for (int k = 0; k < 4; k++) wg_ui_rect(x, y + 2 + k * 8, TILE, 4, 0xff38628au); /* #8a6238 */
            wg_ui_rect(x, y, 2, TILE, 0xff14263au);                             /* #3a2614 */
            wg_ui_rect(x + TILE - 2, y, 2, TILE, 0xff14263au);
        }
}

static void draw_hud(const LevelScene *s) {
    const Progress *p = &s->app->progress;
    const LevelMap *m = &s->app->level;
    char name[32], buf[32];

    wg_ascii_fold(m->info->name, name, sizeof name);
    for (char *c = name; *c; c++) *c = (char)toupper((unsigned char)*c);
    wg_ui_rect(6, 5, wg_text_width(name, 1.0f) + 16, 17, COL_HUD);
    wg_ui_rect(6, 5, 2, 17, WG_COL_LIMA);
    wg_text_draw(14, 6, WG_COL_LIMA, name);

    int won = 0;
    for (int i = 0; i < m->num_rivals; i++) won += (p->beaten >> i) & 1;
    snprintf(buf, sizeof buf, "%d/%d", won, m->num_rivals);
    int wc = wg_text_width(buf, 1.0f);
    char lvl[12];
    snprintf(lvl, sizeof lvl, "NV %d", p->level);
    int wl = wg_text_width(lvl, 1.0f);
    int w = 8 + wl + 8 + m->num_rivals * 9 + 4 + wc + 8;
    int x = WG_SCR_W - 6 - w;
    wg_ui_rect(x, 5, w, 17, COL_HUD);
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
    const int x = 8, w = WG_SCR_W - 16, h = 84, y = top ? 28 : WG_SCR_H - 6 - h;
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
    wg_ui_rect(x, y, w, h, COL_DIALOG);
    wg_ui_border(x, y, w, h, 1, color);
    wg_text_draw_scaled(x + 9, y + 5, color, kicker, 0.7f);
    wg_text_draw_scaled(x + w - 9 - wg_text_width(meta, 0.7f), y + 5, WG_COL_CALIDO, meta, 0.7f);
    wg_text_draw_scaled(x + 9, y + 16, 0xffffffffu, title, wg_text_fit(title, w - 18, 1.0f));
    wg_text_draw_wrapped(x + 9, y + 33, w - 18, 2, 15, 0xffd4d8c9u, text, 1.0f);
    int hx = x + w - 9 - wg_ui_pista_ancho(WG_BOTON_CRUZ, action, 1.0f);
    wg_ui_pista(&hx, y + h - 18, WG_BOTON_CRUZ, action, WG_COL_TEXTO, 1.0f);
}

static void draw_menu(const LevelScene *s) {
    static const char *const ITEM[2] = { "Continuar", "Guardar y salir" };
    const int w = 200, h = 96, x = (WG_SCR_W - w) / 2, y = (WG_SCR_H - h) / 2;
    wg_ui_rect(0, 0, WG_SCR_W, WG_SCR_H, 0x80000000u);
    wg_ui_rect(x, y, w, h, 0xff1d1a0bu);
    wg_ui_border(x, y, w, h, 2, WG_COL_LIMA);
    wg_text_draw_scaled(x + (w - wg_text_width("PAUSA", 0.7f)) / 2, y + 8, WG_COL_TEAL, "PAUSA", 0.7f);
    for (int i = 0; i < 2; i++) {
        int on = (i == s->menu_sel), iy = y + 26 + i * 22;
        if (on) wg_ui_rect(x + 8, iy, w - 16, 20, WG_COL_LIMA);
        wg_text_draw(x + (w - wg_text_width(ITEM[i], 1.0f)) / 2, iy + 3,
                     on ? WG_COL_FONDO : WG_COL_TEXTO, ITEM[i]);
    }
    int hx = x + (w - wg_ui_pista_ancho(WG_BOTON_CRUCETA_V, "Navegar", 0.7f) - 12
                  - wg_ui_pista_ancho(WG_BOTON_CRUZ, "Elegir", 0.7f)) / 2;
    wg_ui_pista(&hx, y + h - 15, WG_BOTON_CRUCETA_V, "Navegar", WG_COL_APAGADO, 0.7f);
    wg_ui_pista(&hx, y + h - 15, WG_BOTON_CRUZ, "Elegir", WG_COL_APAGADO, 0.7f);
}

void level_scene_render(LevelScene *s, float fps) {
    (void)fps;
    const Progress *p = &s->app->progress;
    const LevelMap *m = &s->app->level;
    int px, py;
    player_pixel(s, &px, &py);
    int cam_x = clampi(px + TILE / 2 - WG_SCR_W / 2, 0, m->info->w * TILE - WG_SCR_W);
    int cam_y = clampi(py + 4 - WG_SCR_H / 2, 0, m->info->h * TILE - WG_SCR_H);

    wg_gfx_begin();
    wg_text_begin();
    wg_sprite_map(s->app->level_tex, cam_x, cam_y);
    if (!level_all_beaten(m, p->beaten)) draw_gate(m, cam_x, cam_y);

    /* Por filas de arriba abajo: el de más abajo tapa al de detrás. */
    int player_row = s->moving && s->from_y > p->y ? s->from_y : p->y;
    for (int row = 0; row < m->info->h; row++) {
        for (int i = 0; i < m->num_rivals; i++) {
            const LevelRival *r = &m->rivals[i];
            if (r->y != row) continue;
            draw_character(s, !p->hero, r->dir, 0, r->x * TILE - cam_x, r->y * TILE - cam_y,
                           (p->beaten >> i) & 1);
        }
        if (row == player_row)
            draw_character(s, p->hero, p->dir, walk_frame(s), px - cam_x, py - cam_y, 0);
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
    if (s->phase == LEVEL_MENU) draw_menu(s);

    wg_gfx_finish();
    wg_gfx_present();
}
