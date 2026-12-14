/* hero_select_scene.c — Elegir protagonista; el otro personaje hará de rival. */
#include "hero_select_scene.h"
#include "../psp/audio.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>

#define HDR_H 22
#define BAR_Y 246
#define CARD_W 180
#define CARD_H 208
#define CARD_Y 31
#define NAME_H 34     /* franja del nombre, sobre el retrato */
#define CARD_GAP 24

void hero_select_scene_init(HeroSelectScene *s, AppContext *app) {
    s->app = app;
}

SceneId hero_select_scene_update(HeroSelectScene *s, const WgInput *in, float dt) {
    (void)dt;
    if (in->pressed & (PSP_CTRL_LEFT | PSP_CTRL_RIGHT)) { s->app->hero ^= 1; wg_sfx_play(WG_SFX_CURSOR); }
    if (in->pressed & PSP_CTRL_CIRCLE) return SCENE_TITLE;
    if (in->pressed & PSP_CTRL_CROSS) {
        app_visit_start(s->app);
        return SCENE_TOWN;
    }
    return SCENE_STAY;
}

void hero_select_scene_render(HeroSelectScene *s, float fps) {
    (void)fps;
    wg_gfx_begin();
    wg_text_begin();
    wg_ui_rect(0, 0, 480, 272, WG_COL_FONDO2);
    for (int gx = 0; gx < 480; gx += 16) wg_ui_rect(gx, 0, 1, 272, 0x0dc4d45f);
    for (int gy = 0; gy < 272; gy += 16) wg_ui_rect(0, gy, 480, 1, 0x0dc4d45f);

    wg_ui_rect(0, 0, 480, HDR_H, 0xf0060b0f);
    wg_ui_rect(0, HDR_H, 480, 1, 0x333cf0c8);
    wg_ui_rombo(10, HDR_H / 2, 5, WG_COL_LIMA);
    wg_text_draw_scaled(22, 3, WG_COL_LIMA, "INICIAR PARTIDA", 1.0f);
    const char *aux = "ELIGE PROTAGONISTA";
    wg_text_draw_scaled(474 - wg_text_width(aux, 0.7f), 6, WG_COL_TEAL, aux, 0.7f);

    for (int h = 0; h < WG_NUM_HEROES; h++) {
        int on = (h == s->app->hero);
        int x = (480 - 2 * CARD_W - CARD_GAP) / 2 + h * (CARD_W + CARD_GAP);
        wg_ui_rect(x, CARD_Y, CARD_W, CARD_H, 0xff0c1218);
        if (on) wg_ui_rect(x, CARD_Y, CARD_W, CARD_H, 0x1a3cf0c8);
        app_draw_portrait(s->app, h, x + (CARD_W - WG_PORTRAIT_W) / 2,
                          CARD_Y + CARD_H - WG_PORTRAIT_H, !on);
        wg_ui_rect(x, CARD_Y + CARD_H - NAME_H, CARD_W, NAME_H, 0xff060b0fu);
        wg_ui_border(x, CARD_Y, CARD_W, CARD_H, on ? 2 : 1, on ? WG_COL_LIMA : 0x40b4b89f);
        const char *name = WG_HERO_NAME[h];
        wg_text_draw_scaled(x + (CARD_W - wg_text_width(name, 2.0f)) / 2, CARD_Y + CARD_H - NAME_H + 2,
                            on ? 0xffffffffu : WG_COL_APAGADO, name, 2.0f);
    }

    wg_ui_rect(0, BAR_Y, 480, 272 - BAR_Y, 0xf0060b0f);
    wg_ui_rect(0, BAR_Y, 480, 1, 0x333cf0c8);
    int hx = 10;
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUCETA_H, "Cambiar", WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUZ,      "Elegir",  WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CIRCULO,   "Volver",  WG_COL_APAGADO, 1.0f);

    wg_gfx_finish();
    wg_gfx_present();
}
