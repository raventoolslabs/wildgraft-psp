/* combat_scene.c — Combate contra un doctor o el rival (ver combat_scene.h). La lógica vive en
 * core/battle.c; aquí se elige ataque, se narran los eventos del turno uno a uno
 * y se dibuja la escena del mockup: rival arriba a la derecha, tu creación abajo
 * a la izquierda de espaldas, rejilla de ataques + descripción abajo. */
#include "combat_scene.h"
#include "../psp/audio.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <ctype.h>
#include <stdio.h>
#include <string.h>

#define EVENT_SECS   1.4f    /* un mensaje avanza solo tras este tiempo */
#define HP_ANIM_SECS 0.6f    /* una barra entera se vacía en este tiempo */
#define HIT_SECS     0.4f

#define HDR_H  22
#define BAR_Y  246
#define LOW_Y  174           /* zona inferior: ataques / mensajes */

/* Cajas 3D, sin marco. La tuya, más cerca de la cámara: grande y bajando hasta el
 * menú de ataques, que la tapa. */
#define R3X 232
#define R3Y 24
#define R3W 244
#define R3H 112
#define P3X 0
#define P3Y 40
#define P3W 240
#define P3H 192
/* Tamaño percibido en altos de su caja. La tuya, en píxeles, 1,8 veces la del
 * rival: está delante y se ve de espaldas (más estrecha). */
#define RIVAL_SIZE  0.68f
#define PLAYER_SIZE (RIVAL_SIZE * 1.8f * R3H / P3H)
/* Cámara alejada con perspectiva plana: lo que apunta a la cámara no se agranda
 * ni se sale de su caja. */
#define CAM_DIST    2.5f
/* Pies sobre el suelo del escenario: la cámara lo mira desde su misma inclinación
 * y cada bestia apoya en su fila (la meseta del rival y el primer plano tuyo; la
 * tuya sube si el panel de ataques la taparía demasiado). */
#define CAM_PITCH     0.35f
#define RIVAL_FEET_Y  120
#define PLAYER_FEET_Y 204
#define RIVAL_ROT  -2.3f     /* de frente, mirando a la izquierda */
#define PLAYER_ROT  0.9f     /* de espaldas, mirando a la derecha */

/* Paneles de estado. */
#define RPX 8
#define RPY 30
#define PPX 302
#define PPY 134
#define PW  170
#define PH  38

/* Rejilla de ataques y descripción. */
#define GX  6
#define GY  (LOW_Y + 4)
#define CW  151
#define CH  31
#define DX  320
#define DW  154
#define DH  65

/* Panel del resultado. */
#define RESULT_X 120
#define RESULT_W 240

#define COL_HP_OK   WG_COL_LIMA
#define COL_HP_MID  0xff3cc2f0u   /* #f0c23c */
#define COL_HP_LOW  0xff5a6affu   /* #ff6a5a */
#define COL_BLANCO  0xffffffffu

/* Color de cada tipo (orden de TipoID), para rombos y etiquetas. */
static const unsigned int TYPE_COLOR[WG_NUM_TIPOS] = {
    0xffe8d84fu, /* Marino      #4fd8e8 */
    0xffffc8b6u, /* Aéreo       #b6c8ff */
    0xff6a9ac7u, /* Subterráneo #c79a6a */
    0xffffe8a8u, /* Glaciar     #a8e8ff */
    0xff6ac8f0u, /* Desértico   #f0c86a */
    0xff6ab88fu, /* Pantano     #8fb86a */
    0xff6a7affu, /* Depredador  #ff7a6a */
    0xffb4b89fu, /* Coraza      #9fb8b4 */
    0xffff8cc5u, /* Veneno      #c58cff */
    0xffa8d9e8u, /* Sigilo      #e8d9a8 */
    0xff4ae1ffu, /* Velocidad   #ffe14a */
    0xff80a0d0u, /* Coloso      #d0a080 */
    0xff3cf0c8u, /* Enjambre    #c8f03c */
    0xffffb07fu, /* Ingenio     #7fb0ff */
    0xffd09affu, /* Sensorial   #ff9ad0 */
};

/* Etiqueta corta del estado principal en el panel, por EstadoID. */
static const char *const STATUS_TAG[WG_NUM_ESTADOS] = {
    "ENV", "ENV+", "PAR", "CONG", "DESH", "CONF", "ATUR", "SANG", "ATRAP", "MIEDO"
};

static unsigned int type_color(uint8_t t) {
    return t < WG_NUM_TIPOS ? TYPE_COLOR[t] : WG_COL_APAGADO;
}

/* ------------------------------------------------------------------ lógica -- */

/* Ataques, VIDA y PP de la partida, en el panel y la rejilla. */
static void sync_player(CombatScene *s) {
    progress_load_fighter(&s->app->progress, &s->battle.side[WG_SIDE_PLAYER], &s->app->ataques);
}

static int foe_level(const AppContext *app) {
    return app->battle_foe == WG_FOE_RIVAL ? WG_RIVAL_LEVEL : app->level.rivals[app->battle_foe].level;
}

void combat_scene_init(CombatScene *s, AppContext *app) {
    memset(s, 0, sizeof(*s));
    s->app = app;
    battle_init(&s->battle, &app->battle_fusion[0], app->progress.level,
                &app->battle_fusion[1], foe_level(app), &app->ataques,
                &app->estados, &app->tipos, app->battle_seed);
    sync_player(s);
    for (int i = 0; i < 2; i++) {
        s->hp_target[i] = s->battle.side[i].hp;
        s->hp_shown[i] = (float)s->hp_target[i];
    }
    /* Cada fusión usa ≤2 donantes: jugador en slots 0-1, rival a continuación. */
    int used = 0;
    s->mont_ok[0] = app_montar_fusion(0, &app->battle_fusion[0], s->mesh, &s->mont[0], &used);
    s->mont_ok[1] = app_montar_fusion(used, &app->battle_fusion[1], s->mesh, &s->mont[1], NULL);
}

/* Al mostrar un evento: la barra va hacia la VIDA que deja y el modelo parpadea. */
static void show_event(CombatScene *s) {
    const BattleEvent *e = &s->ev[s->ev_i];
    s->ev_t = 0.0f;
    s->hp_target[e->side] = e->hp_after;
    if (e->type == EV_DAMAGE || e->type == EV_SELF_HIT || e->type == EV_RESIDUAL)
        s->hit_t[e->side] = HIT_SECS;
}

static void win(CombatScene *s) {
    AppContext *app = s->app;
    Progress *p = &app->progress;
    progress_store_fighter(p, &s->battle.side[WG_SIDE_PLAYER]);
    s->level_before = p->level;
    s->hp_gained = -p->hp;
    s->gained = progress_win(p, app->battle_foe, &app->level, &app->battle_fusion[WG_SIDE_PLAYER]);
    s->hp_gained += p->hp;
    app_progress_save(app);
}

static void next_event(CombatScene *s) {
    if (++s->ev_i < s->ev_n) { show_event(s); return; }
    int w = battle_winner(&s->battle);
    if (w >= 0) {
        s->phase = COMBAT_END;
        wg_music_play(WG_MUSIC_NONE);
        s->outcome = (w == WG_SIDE_PLAYER) ? COMBAT_WIN : COMBAT_LOSE;
        if (s->outcome == COMBAT_WIN) win(s);
        else app_defeat(s->app);
    } else {
        s->phase = COMBAT_MENU;
    }
}

static void play_turn(CombatScene *s, int move) {
    s->ev_n = battle_turn(&s->battle, move, battle_ai_choice(&s->battle), s->ev, WG_BATTLE_EVENTS);
    s->ev_i = 0;
    if (s->ev_n > 0) { s->phase = COMBAT_EVENTS; show_event(s); }
}

/* Tras la victoria: siguiente ataque por aprender o, si no quedan, de vuelta al mapa. */
static SceneId continue_learning(CombatScene *s) {
    Progress *p = &s->app->progress;
    const Fusion *f = &s->app->battle_fusion[WG_SIDE_PLAYER];
    s->learn_id = progress_next_move(p, f);
    s->forgot_id = 0;
    s->warn = 0;
    if (!s->learn_id) {
        if (s->app->battle_foe != WG_FOE_RIVAL) return SCENE_LEVEL;
        s->app->visit.pending_dialog = TOWN_DLG_RIVAL_BEATEN;
        return SCENE_TOWN;
    }
    int n = progress_num_moves(p);
    if (n < WG_BATTLE_MOVES && progress_learn(p, f, n, &s->app->ataques) == 0) {
        app_progress_save(s->app);
        s->phase = COMBAT_LEARNED;
    } else {
        s->phase = COMBAT_LEARN;
        s->sel = 0;
    }
    sync_player(s);
    return SCENE_STAY;
}

static SceneId learn_update(CombatScene *s, unsigned int pressed) {
    Progress *p = &s->app->progress;
    const Fusion *f = &s->app->battle_fusion[WG_SIDE_PLAYER];
    if (pressed & (PSP_CTRL_LEFT | PSP_CTRL_RIGHT)) { s->sel ^= 1; s->warn = 0; }
    if (pressed & (PSP_CTRL_UP | PSP_CTRL_DOWN))    { s->sel ^= 2; s->warn = 0; }
    if (pressed & (PSP_CTRL_LEFT | PSP_CTRL_RIGHT | PSP_CTRL_UP | PSP_CTRL_DOWN)) wg_sfx_play(WG_SFX_CURSOR);
    if (pressed & PSP_CTRL_CROSS) {
        uint16_t old = p->moves[s->sel];
        if (progress_learn(p, f, s->sel, &s->app->ataques) != 0) { s->warn = 1; return SCENE_STAY; }
        s->forgot_id = old;
        app_progress_save(s->app);
        sync_player(s);
        s->phase = COMBAT_LEARNED;
    } else if (pressed & PSP_CTRL_CIRCLE) {
        progress_learn(p, f, -1, &s->app->ataques);
        app_progress_save(s->app);
        return continue_learning(s);
    }
    return SCENE_STAY;
}

SceneId combat_scene_update(CombatScene *s, const WgInput *in, float dt) {
    unsigned int p = in->pressed;
    s->t += dt;
    for (int i = 0; i < 2; i++) {
        float step = s->battle.side[i].hp_max * dt / HP_ANIM_SECS;
        if (s->hp_shown[i] > s->hp_target[i] + step) s->hp_shown[i] -= step;
        else s->hp_shown[i] = (float)s->hp_target[i];
        if (s->hit_t[i] > 0.0f) s->hit_t[i] -= dt;
    }

    switch (s->phase) {
    case COMBAT_MENU: {
        const Fighter *me = &s->battle.side[WG_SIDE_PLAYER];
        if (p & (PSP_CTRL_LEFT | PSP_CTRL_RIGHT)) s->sel ^= 1;
        if (p & (PSP_CTRL_UP | PSP_CTRL_DOWN))    s->sel ^= 2;
        if (p & (PSP_CTRL_LEFT | PSP_CTRL_RIGHT | PSP_CTRL_UP | PSP_CTRL_DOWN)) wg_sfx_play(WG_SFX_CURSOR);
        if (p & PSP_CTRL_CROSS) {
            if (!fighter_has_pp(me)) play_turn(s, -1);   /* solo queda el comodín */
            else if (s->sel < me->num_moves && me->moves[s->sel].pp > 0) play_turn(s, s->sel);
        }
        /* TODO: △ Objetos (WGPSP-6). */
        break;
    }
    case COMBAT_EVENTS:
        s->ev_t += dt;
        if ((p & PSP_CTRL_CROSS) || s->ev_t >= EVENT_SECS) next_event(s);
        break;
    case COMBAT_END:
        if (p & PSP_CTRL_CROSS) return s->outcome == COMBAT_WIN ? continue_learning(s) : SCENE_TOWN;
        break;
    case COMBAT_LEARN:
        return learn_update(s, p);
    case COMBAT_LEARNED:
        if (p & PSP_CTRL_CROSS) return continue_learning(s);
        break;
    }
    return SCENE_STAY;
}

/* ------------------------------------------------------------------ textos -- */

static void fighter_name(const CombatScene *s, int side, char *out, int cap) {
    char name[40];
    wg_ascii_fold(s->battle.side[side].name, name, sizeof name);
    snprintf(out, (size_t)cap, side == WG_SIDE_RIVAL ? "%s rival" : "%s", name);
}

static void attack_name(const CombatScene *s, uint16_t id, char *out, int cap) {
    const Ataque *a = ataque_por_id(&s->app->ataques, id);
    wg_ascii_fold(a ? a->nombre : "?", out, cap);
}

static void status_name(const CombatScene *s, int st, char *out, int cap) {
    const Dataset *ds = &s->app->estados;
    for (uint16_t i = 0; i < ds->count; i++) {
        const Estado *e = (const Estado *)dataset_record(ds, i);
        if (e->id == st) { wg_ascii_fold(e->nombre, out, cap); return; }
    }
    snprintf(out, (size_t)cap, "%s", st < WG_NUM_ESTADOS ? STATUS_TAG[st] : "?");
}

/* Texto (una o dos líneas) del evento actual. */
static void event_text(const CombatScene *s, char *l1, char *l2, int cap) {
    const BattleEvent *e = &s->ev[s->ev_i];
    char who[48], what[40];
    fighter_name(s, e->side, who, sizeof who);
    l2[0] = '\0';
    switch (e->type) {
    case EV_USE:
        attack_name(s, e->attack_id, what, sizeof what);
        snprintf(l1, (size_t)cap, "%s usa %s.", who, what);
        break;
    case EV_MISS:
        snprintf(l1, (size_t)cap, "El ataque de %s falla.", who);
        break;
    case EV_DAMAGE:
        snprintf(l1, (size_t)cap, "%s pierde %d de VIDA.", who, e->value);
        if (e->mult10 > 10)      snprintf(l2, (size_t)cap, "Es muy eficaz.");
        else if (e->mult10 < 10) snprintf(l2, (size_t)cap, "No es muy eficaz...");
        break;
    case EV_SELF_HIT:
        snprintf(l1, (size_t)cap, "%s esta confundido.", who);
        snprintf(l2, (size_t)cap, "Se golpea a si mismo: -%d.", e->value);
        break;
    case EV_NO_EFFECT:
        snprintf(l1, (size_t)cap, "No tiene ningun efecto.");
        break;
    case EV_STATUS:
        status_name(s, e->status, what, sizeof what);
        snprintf(l1, (size_t)cap, "%s queda %s.", who, what);
        break;
    case EV_STATUS_FAIL:
        snprintf(l1, (size_t)cap, "No afecta a %s.", who);
        break;
    case EV_CANT_ACT:
        status_name(s, e->status, what, sizeof what);
        snprintf(l1, (size_t)cap, "%s no puede actuar:", who);
        snprintf(l2, (size_t)cap, "esta %s.", what);
        break;
    case EV_STATUS_END:
        status_name(s, e->status, what, sizeof what);
        snprintf(l1, (size_t)cap, "%s ya no esta %s.", who, what);
        break;
    case EV_RESIDUAL:
        status_name(s, e->status, what, sizeof what);
        snprintf(l1, (size_t)cap, "%s sufre por estar %s:", who, what);
        snprintf(l2, (size_t)cap, "-%d de VIDA.", e->value);
        break;
    case EV_ATK_DOWN:
        snprintf(l1, (size_t)cap, "Baja el ATQ de %s.", who);
        break;
    case EV_FAINT:
        snprintf(l1, (size_t)cap, "%s no puede seguir.", who);
        break;
    default:
        l1[0] = '\0';
    }
}

static void upper(char *s) {
    for (; *s; s++) *s = (char)toupper((unsigned char)*s);
}

/* ------------------------------------------------------------------ dibujo -- */

static unsigned int hp_color(float ratio) {
    return ratio > 0.5f ? COL_HP_OK : ratio > 0.2f ? COL_HP_MID : COL_HP_LOW;
}

static void status_panel(const CombatScene *s, int side, int x, int y) {
    const Fighter *f = &s->battle.side[side];
    int player = (side == WG_SIDE_PLAYER);
    char buf[48], name[40];

    wg_ui_rect(x, y, PW, PH, 0x99000000u);
    wg_ui_rect(player ? x + PW - 2 : x, y, 2, PH, player ? WG_COL_LIMA : WG_COL_NARANJA);
    int x0 = x + 7, x1 = x + PW - 7;

    snprintf(buf, sizeof buf, "NV %d", f->level);
    int wlv = wg_text_width(buf, 0.7f);
    wg_text_draw_scaled(x1 - wlv, y + 6, WG_COL_APAGADO, buf, 0.7f);
    wg_ascii_fold(f->name, name, sizeof name);
    float sn = wg_text_fit(name, x1 - x0 - wlv - 6, 1.0f);
    wg_text_draw_scaled(x0, sn > 0.95f ? y + 3 : y + 6, COL_BLANCO, name, sn);

    char types[40];
    snprintf(types, sizeof types, f->type2 == TIPO_NINGUNO ? "%s" : "%s / %s",
             wg_tipo_nombre(f->type1), wg_tipo_nombre(f->type2));
    wg_text_draw_scaled(x0, y + 15, WG_COL_CALIDO, types, 0.7f);
    if (f->status != WG_NO_STATUS || f->confused_turns) {
        const char *tag = STATUS_TAG[f->status != WG_NO_STATUS ? f->status : EST_CONFUNDIDO];
        int wt = wg_text_width(tag, 0.7f);
        wg_ui_rect(x1 - wt - 4, y + 15, wt + 4, 10, 0xc05a6affu);
        wg_text_draw_scaled(x1 - wt - 2, y + 15, COL_BLANCO, tag, 0.7f);
    }

    int yb = y + 26;
    wg_text_draw_scaled(x0, yb, WG_COL_APAGADO, "VIDA", 0.7f);
    int bx = x0 + 28, bw = x1 - bx;
    if (player) {
        snprintf(buf, sizeof buf, "%d/%d", (int)(s->hp_shown[side] + 0.5f), f->hp_max);
        int wh = wg_text_width(buf, 0.7f);
        wg_text_draw_scaled(x1 - wh, yb, COL_BLANCO, buf, 0.7f);
        bw -= wh + 6;
    }
    float r = f->hp_max > 0 ? s->hp_shown[side] / (float)f->hp_max : 0.0f;
    unsigned int c = hp_color(r);
    wg_ui_rect(bx, yb + 3, bw, 4, 0x14ffffffu);
    wg_ui_rect(bx, yb + 3, (int)(bw * r + 0.5f), 4, c);
}

static void attack_cell(const CombatScene *s, int i, int x, int y) {
    const Fighter *me = &s->battle.side[WG_SIDE_PLAYER];
    int on = (i == s->sel);
    wg_ui_rect(x, y, CW, CH, on ? 0x1f3cf0c8u : 0x08ffffffu);
    wg_ui_border(x, y, CW, CH, on ? 2 : 1, on ? WG_COL_LIMA : 0x14ffffffu);
    if (i >= me->num_moves) {
        wg_text_draw_scaled(x + 8, y + 3, WG_COL_DESACTIVADO, "-", 1.0f);
        return;
    }
    const BattleMove *m = &me->moves[i];
    const Ataque *a = ataque_por_id(&s->app->ataques, m->attack_id);
    if (!a) return;
    char name[32], buf[24];
    int empty = (m->pp == 0);

    if (a->potencia) snprintf(buf, sizeof buf, "%d", a->potencia);
    else snprintf(buf, sizeof buf, "-");
    int wp = wg_text_width(buf, 1.0f);
    wg_text_draw_scaled(x + CW - 6 - wp, y + 3, empty ? WG_COL_DESACTIVADO : COL_BLANCO, buf, 1.0f);
    wg_ascii_fold(a->nombre, name, sizeof name);
    float sn = wg_text_fit(name, CW - 12 - wp - 4, 1.0f);
    unsigned int cn = empty ? WG_COL_DESACTIVADO : (on ? COL_BLANCO : WG_COL_TEXTO);
    wg_text_draw_scaled(x + 6, sn > 0.95f ? y + 3 : y + 6, cn, name, sn);

    unsigned int ct = empty ? WG_COL_DESACTIVADO : type_color(a->tipo);
    wg_ui_rombo(x + 9, y + 22, 3, ct);
    wg_text_draw_scaled(x + 15, y + 18, ct, wg_tipo_nombre(a->tipo), 0.7f);
    snprintf(buf, sizeof buf, "PP %d/%d", m->pp, m->pp_max);
    wg_text_draw_scaled(x + CW - 6 - wg_text_width(buf, 0.7f), y + 18,
                        empty ? COL_HP_LOW : WG_COL_TENUE, buf, 0.7f);
}

static void attack_desc(const CombatScene *s, uint16_t id, int x, int y) {
    wg_ui_rect(x, y, DW, DH, 0x4d000000u);
    wg_ui_border(x, y, DW, DH, 1, 0x26c4d45fu);
    const Ataque *a = id ? ataque_por_id(&s->app->ataques, id) : NULL;
    if (!a) return;
    static const char *const CAT[3] = { "FISICO", "ESPECIAL", "ESTADO" };
    char buf[64], name[40];
    int x0 = x + 7, x1 = x + DW - 7;

    unsigned int ct = type_color(a->tipo);
    wg_ui_rombo(x0 + 3, y + 8, 3, ct);
    snprintf(buf, sizeof buf, "%s", wg_tipo_nombre(a->tipo));
    upper(buf);
    wg_text_draw_scaled(x0 + 9, y + 4, ct, buf, 0.7f);
    const char *cat = a->categoria < 3 ? CAT[a->categoria] : "";
    wg_text_draw_scaled(x1 - wg_text_width(cat, 0.7f), y + 4, WG_COL_TENUE, cat, 0.7f);

    wg_ascii_fold(a->nombre, name, sizeof name);
    wg_text_draw_scaled(x0, y + 14, COL_BLANCO, name, wg_text_fit(name, x1 - x0, 1.0f));

    if (a->potencia) snprintf(buf, sizeof buf, "POT %d", a->potencia);
    else snprintf(buf, sizeof buf, "POT -");
    wg_text_draw_scaled(x0, y + 27, WG_COL_APAGADO, buf, 0.7f);
    if (a->precision) snprintf(buf, sizeof buf, "PREC %d%%", a->precision);
    else snprintf(buf, sizeof buf, "PREC -");
    wg_text_draw_scaled(x0 + 60, y + 27, WG_COL_APAGADO, buf, 0.7f);

    char fx[64];
    wg_ascii_fold(a->efecto, fx, sizeof fx);
    if (fx[0] == '\0' || fx[0] == '?' || strcmp(fx, "-") == 0)   /* «—» */
        snprintf(fx, sizeof fx, "Sin efecto adicional.");
    wg_text_draw_wrapped(x0, y + 38, x1 - x0, 2, 10, 0xffbbbfa9u, fx, 0.7f);
}

static void message_box(const CombatScene *s) {
    char l1[96], l2[96];
    wg_ui_rect(GX, GY, 480 - 2 * GX, DH, 0x4d000000u);
    wg_ui_border(GX, GY, 480 - 2 * GX, DH, 1, 0x26c4d45fu);
    wg_ui_rect(GX, GY, 2, DH, s->ev[s->ev_i].side == WG_SIDE_PLAYER ? WG_COL_LIMA : WG_COL_NARANJA);
    event_text(s, l1, l2, sizeof l1);
    int w = 480 - 2 * GX - 24;
    wg_text_draw_scaled(GX + 12, GY + 16, COL_BLANCO, l1, wg_text_fit(l1, w, 1.0f));
    if (l2[0]) wg_text_draw_scaled(GX + 12, GY + 34, WG_COL_CALIDO, l2, wg_text_fit(l2, w, 1.0f));
}

static void centered(int y, unsigned int c, const char *txt, float maxsc) {
    float sc = wg_text_fit(txt, 460, maxsc);
    wg_text_draw_scaled((480 - wg_text_width(txt, sc)) / 2, y, c, txt, sc);
}

/* Barra con su etiqueta, la cifra a la derecha y una nota debajo. */
static void result_bar(int y, const char *label, int value, int total, unsigned int color,
                       const char *note, unsigned int note_color) {
    const int x = RESULT_X + 12, bx = RESULT_X + 46, bw = 120;
    char buf[24];
    wg_text_draw_scaled(x, y, WG_COL_TEAL, label, 0.7f);
    wg_ui_rect(bx, y + 4, bw, 4, 0xff2f3126u);                          /* #26312f */
    wg_ui_rect(bx, y + 4, total > 0 ? bw * value / total : 0, 4, color);
    snprintf(buf, sizeof buf, "%d/%d", value, total);
    wg_text_draw_scaled(RESULT_X + RESULT_W - 11 - wg_text_width(buf, 0.7f), y, WG_COL_TEXTO, buf, 0.7f);
    wg_text_draw_scaled(bx, y + 11, note_color, note, 0.7f);
}

static void win_overlay(const CombatScene *s) {
    const AppContext *app = s->app;
    const Progress *p = &app->progress;
    char name[40], buf[80];
    if (app->battle_foe == WG_FOE_RIVAL) {
        snprintf(buf, sizeof buf, "HAS VENCIDO A TU RIVAL");
    } else {
        wg_ascii_fold(app->level.rivals[app->battle_foe].name, name, sizeof name);
        upper(name);
        snprintf(buf, sizeof buf, "HAS VENCIDO A %s", name);
    }
    centered(46, WG_COL_TEAL, buf, 0.7f);
    centered(56, WG_COL_LIMA, "VICTORIA", 2.0f);
    wg_ui_rect(RESULT_X, 100, RESULT_W, 90, 0xff0c1218u);
    wg_ui_border(RESULT_X, 100, RESULT_W, 90, 1, 0xff363c3au);          /* #3a3c36 */

    int up = p->level > s->level_before;
    wg_ascii_fold(s->battle.side[WG_SIDE_PLAYER].name, name, sizeof name);
    snprintf(buf, sizeof buf, up ? "%s sube al nivel %d!" : "%s sigue en el nivel %d", name, p->level);
    float sc = wg_text_fit(buf, RESULT_W - 23, 1.0f);
    wg_text_draw_scaled(RESULT_X + 12, sc > 0.95f ? 105 : 108, COL_BLANCO, buf, sc);

    int from = progress_xp_for_level(p->level), to = progress_xp_for_level(p->level + 1);
    snprintf(buf, sizeof buf, "+%d EXP", s->gained);
    result_bar(124, "EXP", p->xp - from, to - from, WG_COL_TEAL, buf, WG_COL_CALIDO);
    int hp_max = progress_max_hp(p, &app->battle_fusion[WG_SIDE_PLAYER]);
    if (up) snprintf(buf, sizeof buf, "+%d por subir de nivel", s->hp_gained);
    else snprintf(buf, sizeof buf, "La VIDA no se recupera");
    result_bar(154, "VIDA", p->hp, hp_max, hp_color((float)p->hp / (float)hp_max), buf, WG_COL_APAGADO);

    int hx = (480 - wg_ui_pista_ancho(WG_BOTON_CRUZ, "Continuar", 1.0f)) / 2;
    wg_ui_pista(&hx, 204, WG_BOTON_CRUZ, "Continuar", WG_COL_TEXTO, 1.0f);
}

static void lose_overlay(const CombatScene *s) {
    char name[40], kicker[64];
    wg_ascii_fold(s->battle.side[WG_SIDE_PLAYER].name, name, sizeof name);
    upper(name);
    snprintf(kicker, sizeof kicker, "%s NO PUEDE SEGUIR", name);
    centered(86, WG_COL_TEAL, kicker, 0.7f);
    centered(96, COL_HP_LOW, "DERROTA", 2.0f);
    centered(133, WG_COL_CALIDO, "Los doctores la llevan al Telar para curarla.", 1.0f);
    centered(151, WG_COL_APAGADO, "CONSERVAS LA EXPERIENCIA Y LOS DOCTORES VENCIDOS", 0.7f);
    int hx = (480 - wg_ui_pista_ancho(WG_BOTON_CRUZ, "Volver al Telar", 1.0f)) / 2;
    wg_ui_pista(&hx, 176, WG_BOTON_CRUZ, "Volver al Telar", WG_COL_TEXTO, 1.0f);
}

static void end_overlay(const CombatScene *s) {
    wg_ui_rect(0, 0, 480, 272, 0xff0c0a04u);
    if (s->outcome == COMBAT_WIN) win_overlay(s);
    else lose_overlay(s);
}

/* Encima de la rejilla, que sigue mostrando los ataques actuales. */
static void learn_panel(const CombatScene *s) {
    char name[40], what[40], buf[96];
    wg_ascii_fold(s->battle.side[WG_SIDE_PLAYER].name, name, sizeof name);
    attack_name(s, s->learn_id, what, sizeof what);
    wg_ui_rect(0, 0, 480, LOW_Y, 0xff0c0a04u);
    centered(14, WG_COL_TEAL, "ATAQUE NUEVO", 0.7f);
    if (s->phase == COMBAT_LEARNED) {
        snprintf(buf, sizeof buf, "%s aprende %s.", name, what);
        centered(28, 0xffffffffu, buf, 1.0f);
        if (s->forgot_id) {
            attack_name(s, s->forgot_id, what, sizeof what);
            snprintf(buf, sizeof buf, "Ha olvidado %s.", what);
            centered(46, WG_COL_APAGADO, buf, 1.0f);
        }
    } else {
        snprintf(buf, sizeof buf, "%s puede aprender %s.", name, what);
        centered(28, 0xffffffffu, buf, 1.0f);
        centered(46, s->warn ? COL_HP_LOW : WG_COL_CALIDO,
                 s->warn ? "Debe conservar algun ataque de dano." : "Que ataque olvida a cambio?", 1.0f);
    }
    attack_desc(s, s->learn_id, (480 - DW) / 2, 84);
}

static void footer(const CombatScene *s) {
    wg_ui_rect(0, BAR_Y, 480, 272 - BAR_Y, 0xf0060b0fu);
    wg_ui_rect(0, BAR_Y, 480, 1, 0x333cf0c8u);
    int y = BAR_Y + 6;
    if (s->phase == COMBAT_EVENTS || s->phase == COMBAT_LEARNED) {
        int hx = 480 - 10 - wg_ui_pista_ancho(WG_BOTON_CRUZ, "Continuar", 1.0f);
        wg_ui_pista(&hx, y, WG_BOTON_CRUZ, "Continuar", WG_COL_APAGADO, 1.0f);
        return;
    }
    if (s->phase == COMBAT_LEARN) {
        int hx = 10;
        wg_ui_pista(&hx, y, WG_BOTON_CRUCETA, "Mover", WG_COL_APAGADO, 1.0f);
        hx = 480 - 10 - wg_ui_pista_ancho(WG_BOTON_CRUZ, "Olvidar", 1.0f) - 12
           - wg_ui_pista_ancho(WG_BOTON_CIRCULO, "No aprenderlo", 1.0f);
        wg_ui_pista(&hx, y, WG_BOTON_CRUZ,    "Olvidar",       WG_COL_APAGADO, 1.0f);
        wg_ui_pista(&hx, y, WG_BOTON_CIRCULO, "No aprenderlo", WG_COL_APAGADO, 1.0f);
        return;
    }
    if (s->phase != COMBAT_MENU) return;
    int hx = 10;
    wg_ui_pista(&hx, y, WG_BOTON_CRUCETA, "Mover", WG_COL_APAGADO, 1.0f);
    int w = wg_ui_pista_ancho(WG_BOTON_CRUZ, "Elegir", 1.0f)
          + wg_ui_pista_ancho(WG_BOTON_TRIANGULO, "Objetos", 1.0f) + 12;
    hx = 480 - 10 - w;
    wg_ui_pista(&hx, y, WG_BOTON_CRUZ,      "Elegir",  WG_COL_APAGADO, 1.0f);
    /* TODO: objetos (WGPSP-6); de momento se muestra desactivado. */
    wg_ui_pista(&hx, y, WG_BOTON_TRIANGULO, "Objetos", WG_COL_DESACTIVADO, 1.0f);
}

/* Parpadea mientras dura el golpe. */
static int visible(const CombatScene *s, int side) {
    float h = s->hit_t[side];
    return h <= 0.0f || ((int)(h * 20.0f) & 1) == 0;
}

void combat_scene_render(CombatScene *s, float fps) {
    (void)fps;
    wg_gfx_begin();

    /* PASE A (2D): el escenario de la zona o, si no cargó, fondo con rejilla. */
    wg_text_begin();
    if (s->app->battle_scenery) {
        app_draw_scenery(s->app);
        wg_ui_rect(0, WG_SCENERY_H, 480, 272 - WG_SCENERY_H, 0xff0b0903u);
    } else {
        wg_ui_rect(0, 0, 480, 272, WG_COL_FONDO);
        wg_ui_vgrad(0, 0, 480, 150, 0x262f3012u, 0x00000000u);
        for (int gx = 0; gx < 480; gx += 16) wg_ui_rect(gx, 0, 1, 272, 0x0dc4d45f);
        for (int gy = 0; gy < 272; gy += 16) wg_ui_rect(0, gy, 480, 1, 0x0dc4d45f);
    }

    /* PASE B (3D): el rival; luego la capa delantera, que tapa la base de sus patas,
     * y tu bestia, que baja hasta la zona del menú. */
    wg_gfx_resume_3d();
    if (s->mont_ok[1] && visible(s, WG_SIDE_RIVAL))
        wg_gfx_draw_montaje_en_suelo(&s->mont[1], R3X, R3Y, R3W, R3H, RIVAL_ROT, s->t + 0.7f,
                                     WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO, RIVAL_SIZE, CAM_DIST,
                                     CAM_PITCH, RIVAL_FEET_Y, 0);
    wg_gfx_scissor_full();
    if (s->app->battle_scenery) {
        wg_text_begin();
        app_draw_scenery_front(s->app);
        wg_gfx_resume_3d();
    }
    if (s->mont_ok[0] && visible(s, WG_SIDE_PLAYER))
        wg_gfx_draw_montaje_en_suelo(&s->mont[0], P3X, P3Y, P3W, P3H, PLAYER_ROT, s->t,
                                     WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO, PLAYER_SIZE, CAM_DIST,
                                     CAM_PITCH, PLAYER_FEET_Y, LOW_Y);
    wg_gfx_scissor_full();

    /* PASE C (2D): toda la interfaz encima. */
    wg_text_begin();
    wg_ui_rect(0, 0, 480, HDR_H, 0x99000000u);
    wg_ui_rect(0, HDR_H, 480, 1, 0x333cf0c8u);
    wg_ui_rombo(12, HDR_H / 2, 4, WG_COL_LIMA);
    wg_text_draw_track(24, 3, WG_COL_LIMA, "COMBATE", 1.0f, 1);

    status_panel(s, WG_SIDE_RIVAL, RPX, RPY);
    status_panel(s, WG_SIDE_PLAYER, PPX, PPY);

    wg_ui_rect(0, LOW_Y, 480, BAR_Y - LOW_Y, 0xff0b0903u);   /* opaco: tapa a tu bestia */
    wg_ui_rect(0, LOW_Y, 480, 1, 0x333cf0c8u);
    if (s->phase == COMBAT_EVENTS) {
        message_box(s);
    } else {
        for (int i = 0; i < WG_BATTLE_MOVES; i++)
            attack_cell(s, i, GX + (i & 1) * (CW + 6), GY + (i >> 1) * (CH + 3));
        const Fighter *me = &s->battle.side[WG_SIDE_PLAYER];
        attack_desc(s, s->sel < me->num_moves ? me->moves[s->sel].attack_id : 0, DX, GY);
    }
    footer(s);

    if (s->phase == COMBAT_LEARN || s->phase == COMBAT_LEARNED) learn_panel(s);
    if (s->phase == COMBAT_END) end_overlay(s);

    wg_gfx_finish();
    wg_gfx_present();
}
