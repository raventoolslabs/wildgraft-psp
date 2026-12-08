/* title_scene.c — Pantalla inicial con logo y menú. */
#include "title_scene.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include <pspctrl.h>
#include <math.h>

#define PI 3.14159265358979f

static const struct { const char *label; SceneId target; } MENU[] = {
    { "Laboratorio de ADN", SCENE_LAB },
    { "Bestiario",          SCENE_BESTIARIO },
    { "Salir",              SCENE_QUIT },
};
#define MENU_N ((int)(sizeof(MENU) / sizeof(MENU[0])))

void title_scene_init(TitleScene *s, AppContext *app) {
    s->app = app;
    s->sel = 0;
    s->rot = 0.0f;
    s->t = 0.0f;
    s->bg_ok = app_montar_animal(0, 1, &s->bg, &s->bg_m); /* Delfín de fondo */
}

SceneId title_scene_update(TitleScene *s, const WgInput *in, float dt) {
    if (in->pressed & PSP_CTRL_UP)   s->sel = (s->sel + MENU_N - 1) % MENU_N;
    if (in->pressed & PSP_CTRL_DOWN) s->sel = (s->sel + 1) % MENU_N;
    if (in->pressed & (PSP_CTRL_CROSS | PSP_CTRL_START))
        return MENU[s->sel].target;

    s->t += dt;
    s->rot += dt * 0.6f;
    if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;
    return SCENE_STAY;
}

void title_scene_render(TitleScene *s, float fps) {
    (void)fps;
    const float eye[3]    = { 2.4f, 1.8f, 4.6f };
    const float center[3] = { 0.0f, 0.8f, 0.0f };

    wg_gfx_begin();
    wg_gfx_camera(eye, center);
    wg_gfx_draw_floor(2.0f);
    if (s->bg_ok) {
        float pos[3] = { 0.0f, 0.15f, 0.0f };
        wg_gfx_draw_montaje(&s->bg_m, pos, s->rot, montaje_escala_lado(&s->bg_m, 2.4f),
                            s->t, WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO);
    }

    /* --- Interfaz 2D --- */
    wg_text_begin();

    /* Logo del título centrado arriba (256x256, contenido centrado vertical). */
    if (s->app->title_tex)
        wg_text_sprite(s->app->title_tex, 256, 256, (480 - 240) / 2, -30, 240, 240, 0xffffffff);

    /* Menú. */
    for (int i = 0; i < MENU_N; i++) {
        int y = 160 + i * 24;
        unsigned int col = (i == s->sel) ? 0xff40ffff : 0xffb0b0b0;
        if (i == s->sel)
            wg_text_draw(150, y, 0xff40ffff, ">");
        wg_text_draw(172, y, col, MENU[i].label);
    }

    wg_text_draw(140, 252, 0xff909090, "Cruceta: mover   X: seleccionar");

    wg_gfx_finish();
    wg_gfx_present();
}
