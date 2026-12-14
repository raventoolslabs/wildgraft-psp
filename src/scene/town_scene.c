/* town_scene.c — Isla Coral, el Telar y la entrada y la taquilla de la reserva (ver town_scene.h).
 * Los mapas, personajes y diálogos son datos (core/town.h). */
#include "town_scene.h"
#include "explore_ui.h"
#include "../psp/audio.h"
#include "../psp/gfx.h"
#include "../psp/sprite.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <ctype.h>
#include <stdio.h>

#define TILE WALKER_TILE
#define GLOW_SECS  2.2f    /* lo que dura el escáner hasta que se apagan sus campanas */
#define LEAVE_STEP 0.15f    /* segundos por casilla, como walker.c */

static const Place *place(const TownScene *s) {
    return app_place(s->app);
}

/* `after` de town.h para el mapa actual. */
static int after(const AppContext *app, int map) {
    return app->visit.fused && progress_after(&app->progress, map);
}

static void talk(TownScene *s, int dialog) {
    s->phase = TOWN_TALK;
    s->dialog = dialog;
    s->page = 0;
}

static int find_rival(const Town *t) {
    for (int i = 0; i < t->num_npcs; i++)
        if (t->npcs[i].sprite == NPC_RIVAL) return i;
    return -1;
}

/* ¿Te ve el rival? */
static void check_rival(TownScene *s) {
    const Town *t = &s->app->town;
    Place *at = app_place(s->app);
    int i = town_rival_sees(t, at->zone, after(s->app, at->zone), at->x, at->y);
    if (i < 0) return;
    s->phase = TOWN_ALERT;
    s->timer = EXPLORE_ALERT_SECS;
    s->rival = i;
    at->dir = (uint8_t)level_opposite(t->npcs[i].dir);
}

void town_scene_init(TownScene *s, AppContext *app) {
    TownVisit *v = &app->visit;
    Place *at = app_place(app);
    *s = (TownScene){ 0 };
    s->app = app;
    s->rival = find_rival(&app->town);
    walker_init(&s->walker, &at->x, &at->y, &at->dir);
    if (v->pending_dialog < 0 && at->zone == ZONE_LAB && !v->met) v->pending_dialog = TOWN_DLG_WELCOME;
    if (at->zone == ZONE_LAB) v->met = 1;
    if (v->pending_dialog == TOWN_DLG_WAKE) wg_sfx_play(WG_SFX_HEAL);   /* despierta ya curado */
    if (v->pending_dialog >= 0) talk(s, v->pending_dialog);
    else check_rival(s);
    v->pending_dialog = -1;
}

static int solid(const void *ctx, int x, int y) {
    AppContext *app = (AppContext *)ctx;
    int map = app_place(app)->zone;
    return town_solid(&app->town, map, after(app, map), x, y);
}

static void challenge(TownScene *s) {
    talk(s, s->app->progress.rival == RIVAL_UNMET ? TOWN_DLG_RIVAL : TOWN_DLG_REMATCH);
}

static int healthy(const AppContext *app) {
    Fusion f;
    return app_fusion_from_save(app, &app->progress.creation, &f) &&
           progress_healthy(&app->progress, &f, &app->ataques);
}

static void interact(TownScene *s, int x, int y) {
    const Town *t = &s->app->town;
    const Place *at = place(s);
    int done = after(s->app, at->zone), i = town_npc_at(t, at->zone, done, x, y);
    if (i < 0 && level_cell(&t->maps[at->zone], x, y) == 'O')   /* por encima del mostrador */
        i = town_npc_at(t, at->zone, done, 2 * x - at->x, 2 * y - at->y);
    if (i < 0) return;
    if (t->npcs[i].sprite == NPC_RIVAL) challenge(s);
    else talk(s, t->npcs[i].dialog[done]);
}

static SceneId walk(TownScene *s, const WgInput *in, float dt) {
    AppContext *app = s->app;
    const Place *at = place(s);
    const LevelMap *m = &app->town.maps[at->zone];
    WalkerState st = walker_update(&s->walker, in, dt);
    if (st == WALKER_MOVING) return SCENE_STAY;
    if (st == WALKER_ARRIVED) {
        SceneId next = app_travel(app, level_cell(m, at->x, at->y));
        /* main ignora el cambio a la escena en la que ya está: se reinicia aquí. */
        if (next == SCENE_TOWN) {
            town_scene_init(s, app);
            return SCENE_STAY;
        }
        if (next != SCENE_STAY) return next;
        check_rival(s);
        if (s->phase != TOWN_WALK) return SCENE_STAY;
    }
    int x, y, step = walker_start(&s->walker, solid, app);
    if (step > 0) return SCENE_STAY;
    walker_facing(&s->walker, &x, &y);
    char cell = level_cell(m, x, y);
    /* La salida cerrada avisa al chocar, no mientras se mantenga la dirección. */
    if (step < 0 && cell == CELL_EXIT && (st == WALKER_ARRIVED || in->pressed)) {
        talk(s, at->zone == ZONE_TICKETS ? TOWN_DLG_TURNSTILE : TOWN_DLG_GATE);
        return SCENE_STAY;
    }
    if (in->pressed & PSP_CTRL_CROSS) {
        if (cell == CELL_MACHINE) {
            if (!app->visit.fused) return SCENE_FIRST_FUSION;
            talk(s, TOWN_DLG_LOOM_IDLE);
        } else if (cell == CELL_HEALER && !app->visit.fused) {
            talk(s, TOWN_DLG_HEALER_IDLE);
        } else if (cell == CELL_HEALER) {
            s->phase = TOWN_HEALER;
            s->healer = healthy(app) ? HEALER_FULL : HEALER_ASK;
        } else {
            interact(s, x, y);
        }
    } else if (in->pressed & PSP_CTRL_START) {
        s->phase = TOWN_MENU;
        s->menu_sel = 0;
    }
    return SCENE_STAY;
}

static SceneId talk_update(TownScene *s, const WgInput *in) {
    AppContext *app = s->app;
    if (!(in->pressed & PSP_CTRL_CROSS) || town_line(&app->town, s->dialog, ++s->page)) return SCENE_STAY;
    if (s->dialog == TOWN_DLG_RIVAL || s->dialog == TOWN_DLG_REMATCH)
        return app_prepare_battle(app, WG_FOE_RIVAL) ? SCENE_BATTLE : SCENE_TITLE;
    s->phase = TOWN_WALK;
    if (s->dialog == TOWN_DLG_RIVAL_BEATEN && s->rival >= 0) {
        s->phase = TOWN_LEAVE;
        s->timer = 0.0f;
    }
    return SCENE_STAY;
}

/* Segundos que tarda el rival en llegar a la salida de su fila al irse hacia
 * la izquierda (-1 si no hay salida): ahí suena la puerta, como al cruzarla tú. */
static float rival_exit_time(const TownScene *s) {
    const TownNpc *n = &s->app->town.npcs[s->rival];
    const LevelMap *m = &s->app->town.maps[place(s)->zone];
    for (int x = n->x; x >= 0; x--)
        if (level_is_exit(m, x, n->y)) return (float)(n->x - x) * LEAVE_STEP;
    return -1.0f;
}

static void healer_update(TownScene *s, const WgInput *in) {
    if (in->pressed & PSP_CTRL_CROSS) {
        s->phase = s->healer == HEALER_ASK ? TOWN_GLOW : TOWN_WALK;
        s->timer = GLOW_SECS;
        if (s->phase == TOWN_GLOW) {
            app_heal(s->app);
            wg_sfx_play(WG_SFX_HEAL);
        }
    } else if ((in->pressed & PSP_CTRL_CIRCLE) && s->healer == HEALER_ASK) {
        s->phase = TOWN_WALK;
    }
}

SceneId town_scene_update(TownScene *s, const WgInput *in, float dt) {
    AppContext *app = s->app;
    switch (s->phase) {
    case TOWN_WALK:
        return walk(s, in, dt);
    case TOWN_TALK:
        return talk_update(s, in);
    case TOWN_ALERT:
        s->timer -= dt;
        if (s->timer <= 0.0f) challenge(s);
        break;
    case TOWN_HEALER:
        healer_update(s, in);
        break;
    case TOWN_GLOW:
        s->timer -= dt;
        if (s->timer <= 0.0f) {
            s->phase = TOWN_HEALER;
            s->healer = HEALER_DONE;
        }
        break;
    case TOWN_LEAVE: {
        float door = rival_exit_time(s), prev = s->timer;
        s->timer += dt;
        if (door >= 0.0f && prev < door && s->timer >= door) wg_sfx_play(WG_SFX_DOOR);
        if (s->timer >= (app->town.npcs[s->rival].x + 2) * LEAVE_STEP) s->phase = TOWN_WALK;
        break;
    }
    case TOWN_MENU:
        if (in->pressed & (PSP_CTRL_UP | PSP_CTRL_DOWN)) { s->menu_sel ^= 1; wg_sfx_play(WG_SFX_CURSOR); }
        if ((in->pressed & PSP_CTRL_CROSS) && s->menu_sel == 1) {
            if (app->visit.fused) app_progress_save(app);
            return SCENE_TITLE;
        }
        if (in->pressed & (PSP_CTRL_CROSS | PSP_CTRL_CIRCLE | PSP_CTRL_START)) s->phase = TOWN_WALK;
        break;
    }
    return SCENE_STAY;
}

/* ------------------------------------------------------------------ dibujo -- */

static void draw_goal(int map) {
    const char *goal = map == ZONE_ISLAND ? "Entra en el Telar" : "Usa el Telar";
    int w = wg_text_width(goal, 1.0f) + 16, x = WG_SCR_W - 6 - w;
    wg_ui_rect(x, 5, w, 17, EXPLORE_COL_HUD);
    wg_ui_rect(x + w - 2, 5, 2, 17, WG_COL_LIMA);
    wg_text_draw(x + 8, 6, WG_COL_CALIDO, goal);
}

static void place_name(const TownScene *s, char *out, int cap) {
    wg_ascii_fold(s->app->town.maps[place(s)->zone].info->name, out, cap);
    for (char *c = out; *c; c++) *c = (char)toupper((unsigned char)*c);
}

static void draw_healer(const TownScene *s, int top) {
    const Progress *p = &s->app->progress;
    Fusion f;
    char kicker[32], name[40], text[128];
    if (!app_fusion_from_save(s->app, &p->creation, &f)) return;
    place_name(s, kicker, sizeof kicker);
    wg_ascii_fold(f.nombre, name, sizeof name);
    if (s->healer == HEALER_ASK)
        snprintf(text, sizeof text, "%s tiene %d/%d de VIDA. Quieres curarla? Tambien recupera los PP.",
                 name, p->hp, progress_max_hp(p, &f));
    else
        snprintf(text, sizeof text, s->healer == HEALER_DONE ? "%s ha recuperado toda la VIDA y los PP."
                                                             : "%s ya tiene toda la VIDA.", name);
    int ask = s->healer == HEALER_ASK;
    explore_draw_dialog(&(DialogBox){ WG_COL_TEAL, kicker, "", "Capsula de curacion", text,
                                      ask ? "Curar" : "Cerrar", ask ? "Ahora no" : NULL }, top);
}

static void draw_dialog(const TownScene *s, int top) {
    const Town *t = &s->app->town;
    const TownLine *line = town_line(t, s->dialog, s->page);
    if (!line) return;
    int pages = t->dialogs[s->dialog].count, last = s->page + 1 == pages;
    int fight = s->dialog == TOWN_DLG_RIVAL || s->dialog == TOWN_DLG_REMATCH;
    unsigned int color = s->dialog == TOWN_DLG_GATE ? WG_COL_NARANJA : WG_COL_TEAL;
    char kicker[32], who[48], text[120], meta[16] = "";
    place_name(s, kicker, sizeof kicker);
    wg_ascii_fold(line->text, text, sizeof text);
    if (pages > 1) snprintf(meta, sizeof meta, "%d/%d", s->page + 1, pages);

    if (line->speaker == TOWN_SPEAKER_HEALER) {
        snprintf(who, sizeof who, "Capsula de curacion");
    } else if (line->speaker == TOWN_SPEAKER_TURNSTILE) {
        snprintf(who, sizeof who, "Torno");
        color = WG_COL_NARANJA;
    } else if (line->speaker == TOWN_SPEAKER_LOOM) {
        wg_ascii_fold(t->maps[ZONE_LAB].info->name, who, sizeof who);
    } else {
        const TownNpc *n = &t->npcs[line->speaker];
        char name[32];
        wg_ascii_fold(n->name, name, sizeof name);
        snprintf(who, sizeof who, "%s", name);
        if (n->sprite == NPC_NAKAYAMA) color = WG_COL_LIMA;
        if (n->sprite == NPC_RIVAL) {
            color = WG_COL_NARANJA;
            snprintf(who, sizeof who, "%s, %s", WG_HERO_NAME[!s->app->hero], name);
        }
    }
    if (fight) {
        snprintf(kicker, sizeof kicker, "TU RIVAL TE RETA!");
        snprintf(meta, sizeof meta, "NIVEL %d", WG_RIVAL_LEVEL);
    }
    explore_draw_dialog(&(DialogBox){ color, kicker, meta, who, text,
                                      !last ? "Continuar" : fight ? "Combatir" : "Cerrar", NULL }, top);
}

/* El personaje que está al lado se vuelve hacia el protagonista al hablar. */
static int npc_dir(const TownScene *s, const TownNpc *n) {
    const Place *at = place(s);
    if (s->phase != TOWN_TALK) return n->dir;
    for (int d = 0; d < 4; d++) {
        int dx, dy;
        level_step(d, &dx, &dy);
        if (n->x + dx == at->x && n->y + dy == at->y) return d;
    }
    return n->dir;
}

/* El rival sale del mapa vencido: no está en town_npc_present, pero aún se ve
 * mientras habla y camina hacia el torno. */
static int rival_leaving(const TownScene *s) {
    return s->phase == TOWN_LEAVE || (s->phase == TOWN_TALK && s->dialog == TOWN_DLG_RIVAL_BEATEN);
}

static void draw_rival(const TownScene *s, const TownNpc *n, int cam_x, int cam_y) {
    int x = n->x * TILE - cam_x, dir = n->dir, frame = 0;
    if (s->phase == TOWN_LEAVE) {
        float t = s->timer / LEAVE_STEP;
        int step = (int)t;
        x -= (int)(t * TILE);
        dir = DIR_LEFT;
        frame = t - (float)step < 0.5f ? 1 + (step & 1) : 0;
    }
    walker_draw_hero(s->app, !s->app->hero, dir, frame, x, n->y * TILE - cam_y);
}

static void draw_glow(const LevelMap *m, int cam_x, int cam_y) {
    for (int y = 0; y < m->info->h; y++)
        for (int x = 0; x < m->info->w; x++)
            if (level_cell(m, x, y) == CELL_HEALER) {      /* esquina de la cápsula, de 2x2 */
                wg_ui_rect(x * TILE - cam_x, y * TILE - cam_y + 6, 54, 32, 0x733cf0c8u);
                return;
            }
}

/* Torno abierto, con su luz en verde, mientras pasa el rival. */
static void draw_turnstile(const LevelMap *m, int cam_x, int cam_y) {
    for (int y = 0; y < m->info->h; y++)
        for (int x = 0; x < m->info->w; x++)
            if (level_is_exit(m, x, y)) {
                wg_ui_rect(x * TILE - cam_x, y * TILE - cam_y + 3, 21, 28, 0xff4f8096u);   /* #96804f */
                wg_ui_rect(x * TILE - cam_x + 24, y * TILE - cam_y - 2, 5, 5, WG_COL_LIMA);
            }
}

void town_scene_render(TownScene *s, float fps) {
    (void)fps;
    const AppContext *app = s->app;
    const Place *at = place(s);
    const LevelMap *m = &app->town.maps[at->zone];
    int px, py, cam_x, cam_y, done = after(app, at->zone);
    walker_pixel(&s->walker, &px, &py);
    walker_camera(&s->walker, m, &cam_x, &cam_y);

    wg_gfx_begin();
    wg_text_begin();
    wg_sprite_map(app->town_tex[at->zone], cam_x, cam_y);
    if (!app->visit.fused) explore_draw_gate(m, cam_x, cam_y);
    if (s->phase == TOWN_GLOW) draw_glow(m, cam_x, cam_y);
    if (s->phase == TOWN_LEAVE) draw_turnstile(m, cam_x, cam_y);
    for (int row = 0; row < m->info->h; row++) {
        for (int i = 0; i < app->town.num_npcs; i++) {
            const TownNpc *n = &app->town.npcs[i];
            if (n->map != at->zone || n->y != row) continue;
            if (n->sprite != NPC_RIVAL)
                walker_draw_npc(app, n->sprite, npc_dir(s, n), n->x * TILE - cam_x, n->y * TILE - cam_y);
            else if (town_npc_present(n, done) || rival_leaving(s))
                draw_rival(s, n, cam_x, cam_y);
        }
        if (row == walker_row(&s->walker))
            walker_draw_hero(app, app->hero, at->dir, walker_frame(&s->walker), px - cam_x, py - cam_y);
    }
    if (s->phase == TOWN_ALERT)
        explore_draw_alert(app->town.npcs[s->rival].x * TILE - cam_x, app->town.npcs[s->rival].y * TILE - cam_y);

    explore_draw_place(m);
    if (!app->visit.fused) draw_goal(at->zone);
    int top = py - cam_y > 136;
    if (s->phase == TOWN_TALK) draw_dialog(s, top);
    if (s->phase == TOWN_HEALER) draw_healer(s, top);
    if (s->phase == TOWN_MENU) explore_draw_pause(s->menu_sel, app->visit.fused ? "Guardar y salir" : "Salir al titulo");

    wg_gfx_finish();
    wg_gfx_present();
}
