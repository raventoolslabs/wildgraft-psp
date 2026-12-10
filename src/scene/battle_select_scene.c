/* battle_select_scene.c — «Iniciar partida» (provisional): lista de creaciones
 * guardadas con su ficha y preview 3D; ✕ arranca un combate de prueba contra una
 * fusión aleatoria. */
#include "battle_select_scene.h"
#include "../core/battle.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <psprtc.h>
#include <stdio.h>

#define COL_BOX    0xff05090bu
#define COL_PANELO 0xff0c1218u
#define COL_BORDE  0x40b4b89fu
#define COL_SEP    0x26b4b89fu

#define HDR_H 22
#define BAR_Y 246
/* Lista (izquierda) y ficha (derecha). */
#define LX 6
#define LY 28
#define LW 226
#define LH 212
#define ROW_Y   (LY + 20)
#define ROW_H   24
#define ROW_VIS 7
#define FX 238
#define FY 28
#define FW 236
#define FH 212
#define M3X (FX + 2)
#define M3Y (FY + 2)
#define M3W (FW - 4)
#define M3H 88
#define X0 (FX + 8)
#define X1 (FX + FW - 8)

#define STAT_MAX 120

static void load_preview(BattleSelectScene *s) {
    s->preview_ok = s->mont_ok = 0;
    if (s->sel >= (int)s->app->guardados.count) return;
    s->preview_ok = app_fusion_from_save(s->app, &s->app->guardados.items[s->sel], &s->preview);
    if (s->preview_ok)
        s->mont_ok = app_montar_fusion(0, &s->preview, s->mesh, &s->mont, NULL);
}

void battle_select_scene_init(BattleSelectScene *s, AppContext *app) {
    s->app = app;
    s->sel = 0;
    s->t = 0.0f;
    s->rot = 0.6f;
    load_preview(s);
}

/* Prepara las dos fusiones del combate: la elegida y una aleatoria. */
static int start_battle(BattleSelectScene *s) {
    AppContext *app = s->app;
    if (!s->preview_ok) return 0;
    u64 tick;
    sceRtcGetCurrentTick(&tick);
    app->battle_seed = (uint32_t)(tick ^ (tick >> 32));
    Rng r;
    rng_seed(&r, app->battle_seed);
    Guardado g;
    save_random(&r, &app->bestiario, &g);
    app->battle_fusion[0] = s->preview;
    if (!app_fusion_from_save(app, &g, &app->battle_fusion[1])) return 0;
    app->battle_seed = rng_next(&r);
    return 1;
}

SceneId battle_select_scene_update(BattleSelectScene *s, const WgInput *in, float dt) {
    int n = s->app->guardados.count;
    if (in->pressed & PSP_CTRL_CIRCLE) return SCENE_TITLE;
    if (n > 0) {
        int prev = s->sel;
        if (in->pressed & PSP_CTRL_UP)   s->sel = (s->sel + n - 1) % n;
        if (in->pressed & PSP_CTRL_DOWN) s->sel = (s->sel + 1) % n;
        if (s->sel != prev) load_preview(s);
        if ((in->pressed & PSP_CTRL_CROSS) && start_battle(s)) return SCENE_BATTLE;
    }
    s->t += dt;
    return SCENE_STAY;
}

static void draw_list(const BattleSelectScene *s) {
    const AppContext *app = s->app;
    const Guardados *G = &app->guardados;
    char buf[48], name[32], na[24], nb[24];

    wg_ui_rect(LX, LY, LW, LH, COL_PANELO);
    wg_ui_border(LX, LY, LW, LH, 1, COL_BORDE);
    wg_text_draw_scaled(LX + 7, LY + 5, WG_COL_TEAL, "CREACIONES GUARDADAS", 0.7f);
    snprintf(buf, sizeof buf, "%d/%d", G->count, WG_GUARDADOS_MAX);
    wg_text_draw_scaled(LX + LW - 7 - wg_text_width(buf, 0.7f), LY + 5, WG_COL_TENUE, buf, 0.7f);

    if (G->count == 0) {
        const char *l1 = "Aun no tienes creaciones.";
        const char *l2 = "Crea una en el Laboratorio de ADN.";
        wg_text_draw_scaled(LX + (LW - wg_text_width(l1, 0.7f)) / 2, LY + LH / 2 - 10, WG_COL_APAGADO, l1, 0.7f);
        wg_text_draw_scaled(LX + (LW - wg_text_width(l2, 0.7f)) / 2, LY + LH / 2 + 2, WG_COL_APAGADO, l2, 0.7f);
        return;
    }
    int top = s->sel - ROW_VIS / 2;
    if (top > (int)G->count - ROW_VIS) top = (int)G->count - ROW_VIS;
    if (top < 0) top = 0;
    for (int r = 0; r < ROW_VIS && top + r < (int)G->count; r++) {
        int i = top + r, y = ROW_Y + r * ROW_H;
        int on = (i == s->sel);
        if (on) {
            wg_ui_rect(LX + 3, y - 1, LW - 6, ROW_H - 2, 0x2a3cf0c8);
            wg_ui_rect(LX + 3, y - 1, 2, ROW_H - 2, WG_COL_LIMA);
        }
        const Guardado *g = &G->items[i];
        wg_ascii_fold(g->nombre, name, sizeof name);
        wg_text_draw_scaled(LX + 10, y, on ? 0xffffffffu : WG_COL_TEXTO, name, 1.0f);
        wg_ascii_fold(app_criatura(app, g->donante_a)->nombre, na, sizeof na);
        wg_ascii_fold(app_criatura(app, g->donante_b)->nombre, nb, sizeof nb);
        int x = LX + 10;
        wg_text_draw_scaled(x, y + 11, WG_COL_CIAN, na, 0.7f);
        x += wg_text_width(na, 0.7f);
        wg_text_draw_scaled(x, y + 11, WG_COL_TENUE, " x ", 0.7f);
        x += wg_text_width(" x ", 0.7f);
        wg_text_draw_scaled(x, y + 11, WG_COL_NARANJA, nb, 0.7f);
    }
}

static void draw_sheet(const BattleSelectScene *s) {
    const AppContext *app = s->app;
    const Fusion *f = &s->preview;
    char buf[64], name[40];

    wg_ui_marco_hueco(FX, FY, FW, FH, M3X, M3Y, M3W, M3H, COL_PANELO);
    wg_ui_border(FX, FY, FW, FH, 1, COL_BORDE);
    if (!s->preview_ok) return;

    int y = M3Y + M3H + 4;
    wg_ascii_fold(f->nombre, name, sizeof name);
    float sn = wg_text_fit(name, X1 - X0, 1.0f);
    wg_text_draw_scaled(X0, y, 0xffffffffu, name, sn);
    snprintf(buf, sizeof buf, "%s / %s", wg_tipo_nombre(f->tipo1), wg_tipo_nombre(f->tipo2));
    wg_text_draw_scaled(X1 - wg_text_width(buf, 0.7f), y + 3, WG_COL_LIMA, buf, 0.7f);

    y += 15;
    wg_ui_rect(X0, y, X1 - X0, 1, COL_SEP);
    static const char *const LABEL[5] = { "VIDA", "ATQ", "DEF", "VEL", "ESP" };
    const int val[5] = { f->vida, f->atq, f->def, f->vel, f->esp };
    const int bx = X0 + 30, bw = (X1 - 24) - bx;
    for (int i = 0; i < 5; i++) {
        int yy = y + 3 + i * 10;
        wg_text_draw_scaled(X0, yy, WG_COL_APAGADO, LABEL[i], 0.7f);
        wg_ui_rect(bx, yy + 3, bw, 4, COL_SEP);
        int fw = val[i] * bw / STAT_MAX;
        wg_ui_rect(bx, yy + 3, fw > bw ? bw : fw, 4, WG_COL_TEAL);
        snprintf(buf, sizeof buf, "%d", val[i]);
        wg_text_draw_scaled(X1 - wg_text_width(buf, 0.7f), yy, 0xffffffffu, buf, 0.7f);
    }

    /* Los ataques con los que entrará al combate (nivel 1). */
    y += 55;
    wg_ui_rect(X0, y, X1 - X0, 1, COL_SEP);
    wg_text_draw_scaled(X0, y + 3, WG_COL_TEAL, "ATAQUES A NIVEL 1", 0.7f);
    Fighter fi;
    fighter_init(&fi, f, 1, &app->ataques);
    for (int i = 0; i < fi.num_moves; i++) {
        const Ataque *a = ataque_por_id(&app->ataques, fi.moves[i].attack_id);
        if (!a) continue;
        wg_ascii_fold(a->nombre, name, sizeof name);
        int cx = X0 + (i % 2) * ((X1 - X0) / 2);
        wg_text_draw_scaled(cx, y + 14 + (i / 2) * 10, WG_COL_SALMON, name, 0.7f);
    }
}

void battle_select_scene_render(BattleSelectScene *s, float fps) {
    (void)fps;
    wg_gfx_begin();

    wg_text_begin();
    wg_ui_rect(0, 0, 480, 272, WG_COL_FONDO2);
    for (int gx = 0; gx < 480; gx += 16) wg_ui_rect(gx, 0, 1, 272, 0x0dc4d45f);
    for (int gy = 0; gy < 272; gy += 16) wg_ui_rect(0, gy, 480, 1, 0x0dc4d45f);
    if (s->preview_ok) wg_ui_rect(M3X, M3Y, M3W, M3H, COL_BOX);

    wg_gfx_resume_3d();
    if (s->mont_ok)
        wg_gfx_draw_montaje_en_caja(&s->mont, M3X, M3Y, M3W, M3H, s->rot, s->t,
                                    WG_DIBUJO_SUELO | WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO);
    wg_gfx_scissor_full();

    wg_text_begin();
    wg_ui_rect(0, 0, 480, HDR_H, 0xf0060b0f);
    wg_ui_rect(0, HDR_H, 480, 1, 0x333cf0c8);
    wg_ui_rombo(10, HDR_H / 2, 5, WG_COL_LIMA);
    wg_text_draw_scaled(22, 3, WG_COL_LIMA, "INICIAR PARTIDA", 1.0f);
    const char *aux = "ELIGE TU CREACION";
    wg_text_draw_scaled(474 - wg_text_width(aux, 0.7f), 6, WG_COL_TEAL, aux, 0.7f);

    draw_list(s);
    draw_sheet(s);

    wg_ui_rect(0, BAR_Y, 480, 272 - BAR_Y, 0xf0060b0f);
    wg_ui_rect(0, BAR_Y, 480, 1, 0x333cf0c8);
    int hx = 8;
    if (s->app->guardados.count > 0) {
        wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUCETA_V, "Navegar",  WG_COL_APAGADO, 1.0f);
        wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUZ,      "Combatir", WG_COL_APAGADO, 1.0f);
    }
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CIRCULO, "Volver", WG_COL_APAGADO, 1.0f);

    wg_gfx_finish();
    wg_gfx_present();
}
