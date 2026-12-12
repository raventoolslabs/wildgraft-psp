/* town_scene.c — Isla Coral explorable (ver town_scene.h). Los mapas, personajes
 * y diálogos son datos (core/town.h). */
#include "town_scene.h"
#include "explore_ui.h"
#include "../psp/gfx.h"
#include "../psp/sprite.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <ctype.h>
#include <stdio.h>

#define TILE WALKER_TILE

static void talk(TownScene *s, int dialog) {
    s->phase = TOWN_TALK;
    s->dialog = dialog;
    s->page = 0;
}

void town_scene_init(TownScene *s, AppContext *app) {
    TownVisit *v = &app->visit;
    *s = (TownScene){ 0 };
    s->app = app;
    walker_init(&s->walker, &v->x, &v->y, &v->dir);
    if (v->pending_dialog >= 0) talk(s, v->pending_dialog);
    v->pending_dialog = -1;
}

static int solid(const void *ctx, int x, int y) {
    const AppContext *app = (const AppContext *)ctx;
    return town_solid(&app->town, app->visit.map, app->visit.fused, x, y);
}

/* Cruza la puerta: al Telar se entra por su casilla de inicio; al pueblo se sale
 * justo debajo de la puerta. */
static void use_door(TownScene *s) {
    AppContext *app = s->app;
    TownVisit *v = &app->visit;
    if (v->map == TOWN_MAP_ISLAND) {
        const LevelInfo *lab = app->town.maps[TOWN_MAP_LAB].info;
        v->map = TOWN_MAP_LAB;
        v->x = lab->start_x;
        v->y = lab->start_y;
        v->dir = lab->start_dir;
        if (!v->met) talk(s, TOWN_DLG_WELCOME);
        v->met = 1;
    } else {
        int x, y;
        if (!town_find_door(&app->town, TOWN_MAP_ISLAND, &x, &y)) return;
        v->map = TOWN_MAP_ISLAND;
        v->x = (uint8_t)x;
        v->y = (uint8_t)(y + 1);
        v->dir = DIR_DOWN;
    }
}

static SceneId walk(TownScene *s, const WgInput *in, float dt) {
    AppContext *app = s->app;
    TownVisit *v = &app->visit;
    const LevelMap *m = &app->town.maps[v->map];
    WalkerState st = walker_update(&s->walker, in, dt);
    if (st == WALKER_MOVING) return SCENE_STAY;
    if (st == WALKER_ARRIVED) {
        if (level_is_exit(m, v->x, v->y)) return SCENE_LEVEL;
        if (level_is_door(m, v->x, v->y)) {
            use_door(s);
            return SCENE_STAY;
        }
    }
    int x, y, step = walker_start(&s->walker, solid, app);
    if (step > 0) return SCENE_STAY;
    walker_facing(&s->walker, &x, &y);
    /* La verja cerrada avisa al chocar, no mientras se mantenga la dirección. */
    if (step < 0 && level_is_exit(m, x, y) && (st == WALKER_ARRIVED || in->pressed)) {
        talk(s, TOWN_DLG_GATE);
        return SCENE_STAY;
    }
    if (in->pressed & PSP_CTRL_CROSS) {
        int i = town_npc_at(&app->town, v->map, x, y);
        if (i >= 0) talk(s, app->town.npcs[i].dialog[v->fused]);
        else if (level_is_machine(m, x, y)) {
            if (!v->fused) return SCENE_FIRST_FUSION;
            talk(s, TOWN_DLG_LOOM_IDLE);
        }
    } else if (in->pressed & PSP_CTRL_START) {
        s->phase = TOWN_MENU;
        s->menu_sel = 0;
    }
    return SCENE_STAY;
}

SceneId town_scene_update(TownScene *s, const WgInput *in, float dt) {
    switch (s->phase) {
    case TOWN_WALK:
        return walk(s, in, dt);
    case TOWN_TALK:
        if ((in->pressed & PSP_CTRL_CROSS) && !town_line(&s->app->town, s->dialog, ++s->page))
            s->phase = TOWN_WALK;
        break;
    case TOWN_MENU:
        if (in->pressed & (PSP_CTRL_UP | PSP_CTRL_DOWN)) s->menu_sel ^= 1;
        if ((in->pressed & PSP_CTRL_CROSS) && s->menu_sel == 1) return SCENE_TITLE;
        if (in->pressed & (PSP_CTRL_CROSS | PSP_CTRL_CIRCLE | PSP_CTRL_START)) s->phase = TOWN_WALK;
        break;
    }
    return SCENE_STAY;
}

/* ------------------------------------------------------------------ dibujo -- */

static void draw_goal(const TownVisit *v) {
    const char *goal = v->fused ? "Ve a la Reserva Norte"
                     : v->map == TOWN_MAP_ISLAND ? "Entra en el Telar" : "Usa el Telar";
    int w = wg_text_width(goal, 1.0f) + 16, x = WG_SCR_W - 6 - w;
    wg_ui_rect(x, 5, w, 17, EXPLORE_COL_HUD);
    wg_ui_rect(x + w - 2, 5, 2, 17, WG_COL_LIMA);
    wg_text_draw(x + 8, 6, WG_COL_CALIDO, goal);
}

static void draw_dialog(const TownScene *s, int top) {
    const Town *t = &s->app->town;
    const TownLine *line = town_line(t, s->dialog, s->page);
    if (!line) return;
    int loom = line->speaker == TOWN_SPEAKER_LOOM, pages = t->dialogs[s->dialog].count;
    char kicker[32], who[32], text[120], meta[16] = "";
    wg_ascii_fold(loom ? t->maps[TOWN_MAP_LAB].info->name : t->npcs[line->speaker].name, who, sizeof who);
    wg_ascii_fold(t->maps[s->app->visit.map].info->name, kicker, sizeof kicker);
    for (char *c = kicker; *c; c++) *c = (char)toupper((unsigned char)*c);
    wg_ascii_fold(line->text, text, sizeof text);
    if (pages > 1) snprintf(meta, sizeof meta, "%d/%d", s->page + 1, pages);
    explore_draw_dialog(&(DialogBox){
        .color = s->dialog == TOWN_DLG_GATE ? WG_COL_NARANJA
               : !loom && t->npcs[line->speaker].sprite == NPC_NAKAYAMA ? WG_COL_LIMA : WG_COL_TEAL,
        .kicker = kicker, .meta = meta, .title = who, .text = text,
        .action = s->page + 1 < pages ? "Continuar" : "Cerrar" }, top);
}

/* El personaje que está al lado se vuelve hacia el protagonista al hablar. */
static int npc_dir(const TownScene *s, const TownNpc *n) {
    const TownVisit *v = &s->app->visit;
    if (s->phase != TOWN_TALK) return n->dir;
    for (int d = 0; d < 4; d++) {
        int dx, dy;
        level_step(d, &dx, &dy);
        if (n->x + dx == v->x && n->y + dy == v->y) return d;
    }
    return n->dir;
}

void town_scene_render(TownScene *s, float fps) {
    (void)fps;
    const AppContext *app = s->app;
    const TownVisit *v = &app->visit;
    const LevelMap *m = &app->town.maps[v->map];
    int px, py, cam_x, cam_y;
    walker_pixel(&s->walker, &px, &py);
    walker_camera(&s->walker, m, &cam_x, &cam_y);

    wg_gfx_begin();
    wg_text_begin();
    wg_sprite_map(app->town_tex[v->map], cam_x, cam_y);
    if (!v->fused) explore_draw_gate(m, cam_x, cam_y);
    for (int row = 0; row < m->info->h; row++) {
        for (int i = 0; i < app->town.num_npcs; i++) {
            const TownNpc *n = &app->town.npcs[i];
            if (n->map == v->map && n->y == row)
                walker_draw_npc(app, n->sprite, npc_dir(s, n), n->x * TILE - cam_x, n->y * TILE - cam_y);
        }
        if (row == walker_row(&s->walker))
            walker_draw_hero(app, app->hero, v->dir, walker_frame(&s->walker), px - cam_x, py - cam_y, 0);
    }

    explore_draw_place(m);
    draw_goal(v);
    if (s->phase == TOWN_TALK) draw_dialog(s, py - cam_y > 136);
    if (s->phase == TOWN_MENU) explore_draw_pause(s->menu_sel, "Salir al titulo");

    wg_gfx_finish();
    wg_gfx_present();
}
