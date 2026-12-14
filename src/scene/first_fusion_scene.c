/* first_fusion_scene.c — Primera fusión (ver first_fusion_scene.h). */
#include "first_fusion_scene.h"
#include "../psp/audio.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <stdio.h>
#include <string.h>

#define PI 3.14159265358979f

#define HDR_H 22
#define BAR_Y 246
#define COL_BOX    0xff05090bu   /* interior de las cajas */
#define COL_PANELO 0xff0c1218u   /* panel opaco */
#define COL_BORDE  0x40b4b89fu
#define COL_OFF_TEXT 0xff80928fu /* #8f9280: legible, pero no disponible */

/* Cápsulas (arriba), caja de la fusión (izquierda) y reparto (derecha). */
#define CAP_X(i) (6 + (i) * 94)
#define CAP_Y 27
#define CAP_W 92
#define CAP_H 75
#define FX 6
#define FY 106
#define FW 206
#define FH 136
#define PX 216
#define PY 106
#define PW 258
#define PH 136
#define ROW_Y(p) (PY + 23 + (p) * 22)

static const unsigned int DONOR_COLOR[2] = { WG_COL_CIAN, WG_COL_NARANJA };

/* ------------------------------------------------------------------ lógica -- */

static int both_chosen(const FirstFusionScene *s) {
    return s->donor[0] >= 0 && s->donor[1] >= 0;
}

static const Criatura *donor(const FirstFusionScene *s, int k) {
    return app_criatura(s->app, s->donor[k]);
}

static int slot_options(const FirstFusionScene *s, int p) {
    return both_chosen(s) ? fusion_slot_options(donor(s, 0), donor(s, 1), p) : 0;
}

/* Guardado (sin nombre) con lo elegido ahora. */
static void current_creation(const FirstFusionScene *s, Guardado *g) {
    memset(g, 0, sizeof *g);
    g->donante_a = (uint16_t)s->donor[0];
    g->donante_b = (uint16_t)s->donor[1];
    for (int p = 0; p < WG_NUM_PARTES; p++)
        g->pick[p] = (uint8_t)fusion_slot_pick(donor(s, 0), donor(s, 1), p, s->pref[p], s->part_off);
}

static int can_weave(const FirstFusionScene *s) {
    if (!both_chosen(s)) return 0;
    Guardado g;
    current_creation(s, &g);
    return fusion_uses_both(g.pick);
}

static void refresh_preview(FirstFusionScene *s) {
    s->mont_ok = 0;
    if (!both_chosen(s)) return;
    Guardado g;
    const Mesh *src[WG_NUM_PARTES];
    current_creation(s, &g);
    app_fusion_from_save(s->app, &g, &s->preview);
    for (int p = 0; p < WG_NUM_PARTES; p++)
        src[p] = g.pick[p] != WG_PICK_NONE && s->mesh_ok[g.pick[p]] ? &s->mesh[g.pick[p]] : NULL;
    s->mont_ok = montar(src, &s->mont) == 0;
}

static void load_donors(FirstFusionScene *s) {
    for (int k = 0; k < 2; k++)
        s->mesh_ok[k] = both_chosen(s) && app_load_model(k, donor(s, k)->id, &s->mesh[k]);
    refresh_preview(s);
}

void first_fusion_scene_init(FirstFusionScene *s, AppContext *app) {
    if (s->visit != app->visit.id) {             /* partida nueva: empezar de cero */
        *s = (FirstFusionScene){ 0 };
        s->visit = app->visit.id;
        s->donor[0] = s->donor[1] = -1;
        s->pref[PARTE_CABEZA] = s->pref[PARTE_EXTRA] = 1;
    }
    s->app = app;
    s->naming = 0;
    s->on_parts = both_chosen(s);
    s->row = 0;
    load_donors(s);                              /* el resultado ocupó los slots */
}

/* Elige o devuelve la especie de la cápsula. */
static void toggle_capsule(FirstFusionScene *s, int i) {
    if (s->donor[0] == i) {
        s->donor[0] = s->donor[1];
        s->donor[1] = -1;
    } else if (s->donor[1] == i) {
        s->donor[1] = -1;
    } else if (s->donor[0] < 0) {
        s->donor[0] = i;
    } else {
        s->donor[1] = i;                         /* con dos elegidas, sustituye a B */
        s->part_off = 0;
        s->on_parts = 1;
        s->row = 0;
    }
    load_donors(s);
}

static void change_part(FirstFusionScene *s) {
    int opts = slot_options(s, s->row);
    if (!opts) return;
    if (opts == 3) s->pref[s->row] ^= 1;
    else s->part_off ^= 1;                       /* único donante: con o sin la parte */
    wg_sfx_play(WG_SFX_CURSOR);
    refresh_preview(s);
}

static void move_row(FirstFusionScene *s, int dir) {
    if (dir < 0 && s->row == 0) {
        s->on_parts = 0;
        s->capsule = s->donor[1];
        wg_sfx_play(WG_SFX_CURSOR);
        return;
    }
    int next = s->row + dir;
    if (next < WG_NUM_PARTES && slot_options(s, next)) { s->row = next; wg_sfx_play(WG_SFX_CURSOR); }
}

static SceneId accept_name(FirstFusionScene *s) {
    Guardado g;
    current_creation(s, &g);
    snprintf(g.nombre, sizeof g.nombre, "%s", name_input_value(&s->name));
    app_first_fusion_store(s->app, &g);
    return SCENE_RESULTADO;
}

SceneId first_fusion_scene_update(FirstFusionScene *s, const WgInput *in, float dt) {
    s->t += dt;
    s->rot += dt * 0.8f;
    if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;

    if (s->naming) {
        NameResult r = name_input_update(&s->name, in);
        if (r == NAME_ACCEPTED) return accept_name(s);
        if (r == NAME_CANCELLED) s->naming = 0;
        return SCENE_STAY;
    }
    unsigned p = in->pressed;
    if (p & PSP_CTRL_CIRCLE) return SCENE_TOWN;
    if (!s->on_parts) {
        if (p & PSP_CTRL_LEFT)  s->capsule = (s->capsule + WG_NUM_STARTERS - 1) % WG_NUM_STARTERS;
        if (p & PSP_CTRL_RIGHT) s->capsule = (s->capsule + 1) % WG_NUM_STARTERS;
        if (p & (PSP_CTRL_LEFT | PSP_CTRL_RIGHT)) wg_sfx_play(WG_SFX_CURSOR);
        if (p & PSP_CTRL_CROSS) toggle_capsule(s, s->capsule);
        else if ((p & PSP_CTRL_DOWN) && both_chosen(s)) {
            s->on_parts = 1;
            s->row = 0;
            wg_sfx_play(WG_SFX_CURSOR);
        }
        return SCENE_STAY;
    }
    if (p & (PSP_CTRL_LEFT | PSP_CTRL_RIGHT)) change_part(s);
    if (p & PSP_CTRL_UP)        move_row(s, -1);
    else if (p & PSP_CTRL_DOWN) move_row(s, +1);
    else if ((p & PSP_CTRL_CROSS) && can_weave(s)) {
        name_input_open(&s->name, s->preview.nombre);
        s->naming = 1;
    }
    return SCENE_STAY;
}

/* ------------------------------------------------------------------ dibujo -- */

static void centered(int x, int w, int y, unsigned int c, const char *str, float sc) {
    wg_text_draw_scaled(x + (w - wg_text_width(str, sc)) / 2, y, c, str, sc);
}

static void draw_capsules(const FirstFusionScene *s) {
    for (int i = 0; i < WG_NUM_STARTERS; i++) {
        int x = CAP_X(i), focus = !s->on_parts && s->capsule == i;
        int k = s->donor[0] == i ? 0 : s->donor[1] == i ? 1 : -1;
        unsigned int color = k < 0 ? WG_COL_APAGADO : DONOR_COLOR[k];
        char name[32], letter[2] = { (char)('A' + k), 0 };
        wg_ui_rect(x, CAP_Y, CAP_W, CAP_H, COL_PANELO);
        if (focus) wg_ui_rect(x, CAP_Y, CAP_W, CAP_H, 0x1a3cf0c8);
        app_draw_starter(s->app, i, x + 2, CAP_Y + 2);
        wg_ui_border(x, CAP_Y, CAP_W, CAP_H, focus ? 2 : 1, focus ? WG_COL_LIMA : k < 0 ? COL_BORDE : color);
        wg_ascii_fold(app_criatura(s->app, i)->nombre, name, sizeof name);
        centered(x, CAP_W, CAP_Y + 58, color, name, 0.7f);
        if (k >= 0) {
            wg_ui_rect(x + 2, CAP_Y + 2, 16, 16, color);
            centered(x + 2, 16, CAP_Y + 3, WG_COL_FONDO, letter, 1.0f);
        }
    }
}

static void draw_parts(const FirstFusionScene *s) {
    char name[2][32] = { "-", "-" }, buf[48];
    Guardado g;
    int ready = both_chosen(s);
    wg_ui_rect(PX, PY, PW, PH, COL_PANELO);
    wg_ui_border(PX, PY, PW, PH, 1, COL_BORDE);
    if (ready) {
        current_creation(s, &g);
        wg_ascii_fold(s->preview.nombre, buf, sizeof buf);
        wg_text_draw(PX + 8, PY + 3, 0xffffffffu, buf);
        if (s->preview.tipo2 == TIPO_NINGUNO) snprintf(buf, sizeof buf, "%s", wg_tipo_nombre(s->preview.tipo1));
        else snprintf(buf, sizeof buf, "%s / %s", wg_tipo_nombre(s->preview.tipo1), wg_tipo_nombre(s->preview.tipo2));
        wg_text_draw_scaled(PX + PW - 8 - wg_text_width(buf, 0.7f), PY + 6, WG_COL_LIMA, buf, 0.7f);
    } else {
        wg_text_draw_scaled(PX + 8, PY + 6, WG_COL_TEAL, "REPARTO DE PARTES", 0.7f);
    }
    for (int k = 0; k < 2; k++)
        if (s->donor[k] >= 0) wg_ascii_fold(donor(s, k)->nombre, name[k], sizeof name[k]);

    for (int p = 0; p < WG_NUM_PARTES; p++) {
        int y = ROW_Y(p), opts = slot_options(s, p), focus = s->on_parts && s->row == p;
        if (focus) {
            wg_ui_rect(PX + 3, y, PW - 6, 21, 0x1a3cf0c8);
            wg_ui_rect(PX + 3, y, 2, 21, WG_COL_LIMA);
        }
        wg_text_draw(PX + 8, y + 2, !opts ? COL_OFF_TEXT : focus ? WG_COL_TEXTO : WG_COL_APAGADO, WG_PARTE_NOMBRE[p]);
        for (int k = 0; k < 2; k++) {
            const int w = 90, h = 17, x = PX + 71 + k * 92;
            int can = (opts >> k) & 1, on = ready && g.pick[p] == k;
            unsigned int c = can ? DONOR_COLOR[k] : WG_COL_DESACTIVADO;
            if (on) wg_ui_rect(x, y + 2, w, h, c);
            else    wg_ui_border(x, y + 2, w, h, 1, c);
            centered(x, w, y + 5, on ? WG_COL_FONDO : can ? c : COL_OFF_TEXT,
                     ready && !can ? "No tiene" : name[k], 0.7f);
        }
    }
}

static void draw_help(const FirstFusionScene *s) {
    int hx = 8, y = BAR_Y + 6;
    wg_ui_rect(0, BAR_Y, 480, 272 - BAR_Y, 0xf0060b0f);
    wg_ui_rect(0, BAR_Y, 480, 1, 0x333cf0c8);
    if (!s->on_parts) {
        int chosen = s->donor[0] == s->capsule || s->donor[1] == s->capsule;
        wg_ui_pista(&hx, y, WG_BOTON_CRUCETA_H, "Especie", WG_COL_APAGADO, 1.0f);
        wg_ui_pista(&hx, y, WG_BOTON_CRUZ, chosen ? "Quitar" : "Elegir", WG_COL_APAGADO, 1.0f);
        if (both_chosen(s)) wg_ui_pista(&hx, y, WG_BOTON_CRUCETA_V, "Partes", WG_COL_APAGADO, 1.0f);
        wg_ui_pista(&hx, y, WG_BOTON_CIRCULO, "Volver", WG_COL_APAGADO, 1.0f);
        return;
    }
    int ok = can_weave(s);
    wg_ui_pista(&hx, y, WG_BOTON_CRUCETA_V, "Navegar", WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, y, WG_BOTON_CRUCETA_H, "Cambiar", WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, y, WG_BOTON_CRUZ, "Tejer", ok ? WG_COL_APAGADO : COL_OFF_TEXT, 1.0f);
    wg_ui_pista(&hx, y, WG_BOTON_CIRCULO, "Volver", WG_COL_APAGADO, 1.0f);
    if (!ok) {
        const char *warn = "Usa una parte de cada especie";
        wg_text_draw_scaled(472 - wg_text_width(warn, 0.7f), y + 3, WG_COL_SALMON, warn, 0.7f);
    }
}

void first_fusion_scene_render(FirstFusionScene *s, float fps) {
    (void)fps;
    wg_gfx_begin();

    wg_text_begin();
    wg_ui_rect(0, 0, 480, 272, WG_COL_FONDO2);
    for (int gx = 0; gx < 480; gx += 16) wg_ui_rect(gx, 0, 1, 272, 0x0dc4d45f);
    for (int gy = 0; gy < 272; gy += 16) wg_ui_rect(0, gy, 480, 1, 0x0dc4d45f);
    wg_ui_rect(FX, FY, FW, FH, COL_BOX);

    wg_gfx_resume_3d();
    if (s->mont_ok)
        wg_gfx_draw_montaje_en_caja(&s->mont, FX + 1, FY + 1, FW - 2, FH - 2, s->rot, s->t, WG_DIBUJO_CONTORNO);
    wg_gfx_scissor_full();

    wg_text_begin();
    wg_ui_border(FX, FY, FW, FH, 1, COL_BORDE);
    if (!both_chosen(s)) {
        char hint[56] = "El Telar unira sus partes";
        if (s->donor[0] >= 0) {
            char name[32];
            wg_ascii_fold(donor(s, 0)->nombre, name, sizeof name);
            snprintf(hint, sizeof hint, "%s ya esta en el Telar", name);
        }
        centered(FX, FW, FY + 47, WG_COL_TEXTO, s->donor[0] < 0 ? "Elige dos especies" : "Elige otra especie", 1.0f);
        centered(FX, FW, FY + 66, WG_COL_APAGADO, hint, 0.7f);
    }
    wg_ui_rect(0, 0, 480, HDR_H, 0xf0060b0f);
    wg_ui_rect(0, HDR_H, 480, 1, 0x333cf0c8);
    wg_ui_rombo(10, HDR_H / 2, 5, WG_COL_LIMA);
    wg_text_draw_scaled(22, 3, WG_COL_LIMA, "TELAR", 1.0f);
    const char *aux = "TU PRIMERA FUSION";
    wg_text_draw_scaled(474 - wg_text_width(aux, 0.7f), 6, WG_COL_TEAL, aux, 0.7f);
    draw_capsules(s);
    draw_parts(s);
    draw_help(s);
    if (s->naming) name_input_render(&s->name, "NOMBRA TU PRIMERA CREACION");

    wg_gfx_finish();
    wg_gfx_present();
}
