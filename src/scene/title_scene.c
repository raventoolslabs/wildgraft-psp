/* title_scene.c — Pantalla inicial, variante "cinemática" (mock 1c): fondo
 * teal-negro con panel diagonal de borde lima, logo de la quimera a la derecha y
 * menú vertical con barra de selección diagonal. */
#include "title_scene.h"
#include "../psp/audio.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <stdio.h>

/* Menú: num + etiqueta (MAYÚSCULAS) + destino. Los bloqueados (ver
 * locked) no se pueden seleccionar. */
static const struct { const char *num, *label; SceneId target; } MENU[] = {
    { "01", "INICIAR PARTIDA",    SCENE_HERO_SELECT },
    { "02", "CARGAR PARTIDA",     SCENE_STAY },      /* donde estuviera: app_resume */
    { "03", "TELAR",              SCENE_LAB },
    { "04", "BESTIARIO",          SCENE_BESTIARIO },
    { "05", "SALIR",              SCENE_QUIT },
};
#define MENU_N ((int)(sizeof(MENU) / sizeof(MENU[0])))
enum { ITEM_NEW = 0, ITEM_LOAD };

static int locked(const TitleScene *s, int i) {
    if (i == ITEM_NEW) return !s->app->level_ok || !s->app->town_ok;
    return i == ITEM_LOAD && !s->app->progress_ok;
}

void title_scene_init(TitleScene *s, AppContext *app) {
    s->app = app;
    s->sel = app->progress_ok ? ITEM_LOAD : ITEM_NEW;
    while (locked(s, s->sel)) s->sel++;
    s->confirm = 0;
    s->t = 0.0f;
}

SceneId title_scene_update(TitleScene *s, const WgInput *in, float dt) {
    if (s->confirm) {
        if (in->pressed & PSP_CTRL_CROSS) return MENU[ITEM_NEW].target;
        if (in->pressed & PSP_CTRL_CIRCLE) s->confirm = 0;
        return SCENE_STAY;
    }
    int old = s->sel;
    if (in->pressed & (PSP_CTRL_UP | PSP_CTRL_LEFT))
        do { s->sel = (s->sel + MENU_N - 1) % MENU_N; } while (locked(s, s->sel));
    if (in->pressed & (PSP_CTRL_DOWN | PSP_CTRL_RIGHT))
        do { s->sel = (s->sel + 1) % MENU_N; } while (locked(s, s->sel));
    if (s->sel != old) wg_sfx_play(WG_SFX_CURSOR);
    if (in->pressed & (PSP_CTRL_CROSS | PSP_CTRL_START)) {
        if (s->sel == ITEM_LOAD) return app_resume(s->app);
        if (s->sel != ITEM_NEW || !s->app->progress_ok) return MENU[s->sel].target;
        s->confirm = 1;
    }

    s->t += dt;
    return SCENE_STAY;
}

static void draw_confirm(const TitleScene *s) {
    const int pw = 320, ph = 104, px = (480 - pw) / 2, py = (272 - ph) / 2;
    const char *title = "YA HAY UNA PARTIDA GUARDADA", *warn = "Si empiezas otra, se perdera.";
    char buf[64];
    wg_ui_rect(0, 0, 480, 272, WG_COL_OVERLAY);
    wg_ui_rect(px, py, pw, ph, 0xff1d1a0b);
    wg_ui_border(px, py, pw, ph, 2, WG_COL_NARANJA);
    wg_text_draw_scaled(px + (pw - wg_text_width(title, 0.7f)) / 2, py + 12, WG_COL_NARANJA, title, 0.7f);
    snprintf(buf, sizeof buf, "%s - Nivel %d", WG_HERO_NAME[s->app->progress.hero], s->app->progress.level);
    wg_text_draw_scaled(px + (pw - wg_text_width(buf, 1.0f)) / 2, py + 28, WG_COL_TEXTO, buf, 1.0f);
    wg_text_draw_scaled(px + (pw - wg_text_width(warn, 0.7f)) / 2, py + 50, WG_COL_APAGADO, warn, 0.7f);
    int hx = px + (pw - wg_ui_pista_ancho(WG_BOTON_CRUZ, "Empezar otra", 1.0f) - 12
                   - wg_ui_pista_ancho(WG_BOTON_CIRCULO, "Cancelar", 1.0f)) / 2;
    wg_ui_pista(&hx, py + 76, WG_BOTON_CRUZ, "Empezar otra", WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, py + 76, WG_BOTON_CIRCULO, "Cancelar", WG_COL_APAGADO, 1.0f);
}

/* x de la diagonal divisoria a la altura y (de 216 arriba a 180 abajo). Todo lo
 * de la izquierda (menú) se queda a su izquierda; el logo, a su derecha. */
static int xdiv(int y) { return 216 - (36 * y) / 272; }

void title_scene_render(TitleScene *s, float fps) {
    (void)fps;
    wg_gfx_begin();              /* sin 3D: el título es íntegramente 2D */
    wg_text_begin();

    /* --- Fondo cinemático --- */
    wg_ui_rect(0, 0, 480, 272, WG_COL_FONDO);                 /* base #071012 */
    wg_ui_vgrad(0, 0, 480, 110, 0x2ac4d45f, 0x00c4d45f);      /* glow teal superior */
    /* Panel diagonal izquierdo + borde lima en el canto (la diagonal divide la
     * pantalla en dos: menú a la izquierda, logo a la derecha). */
    wg_ui_quad(0, 0, xdiv(0), 0, xdiv(272), 272, 0, 272, 0xff1f1c0c);
    wg_ui_quad(xdiv(0) - 2, 0, xdiv(0) + 2, 0, xdiv(272) + 2, 272, xdiv(272) - 2, 272, WG_COL_LIMA);

    /* --- Logo (quimera) a la derecha, grande y sin cruzar la diagonal. El
     * contenido ocupa el 75% central de la textura (márgenes transparentes), así
     * que la quimera visible arranca ~1/8·ancho a la derecha del borde dibujado. */
    if (s->app->logo_tex)
        wg_text_sprite(s->app->logo_tex, 512, 256, 176, 44, 344, 172, 0xffffffff);

    /* --- Menú vertical (todo a la izquierda de la diagonal) --- */
    const int y0 = 60, dy = 26;
    for (int i = 0; i < MENU_N; i++) {
        int y = y0 + i * dy;
        int sel = (i == s->sel);
        int bloq = locked(s, i);

        if (sel) {
            /* Barra de selección con el canto derecho PARALELO a la diagonal,
             * 8 px por dentro, para no invadir el lado del logo. */
            int xt = xdiv(y - 2) - 8, xb = xdiv(y + 20) - 8;
            wg_ui_quad(0, y - 2, xt, y - 2, xb, y + 20, 0, y + 20, WG_COL_LIMA);
        }
        unsigned int c_num = sel ? WG_COL_FONDO : (bloq ? 0x66c4d45f : WG_COL_TEAL);
        unsigned int c_lab = sel ? WG_COL_FONDO : (bloq ? 0x66b4b89f : 0xffd9dccf);
        /* Fuente grande a escala 1 (nítida en hardware: a 0,85 el NEAREST se
         * saltaba filas) con 1 px menos de espaciado para no cruzar la diagonal. */
        wg_text_draw_track(8, y + 2, c_num, MENU[i].num, 1.0f, -1);
        wg_text_draw_track(32, y + 2, c_lab, MENU[i].label, 1.0f, -1);
    }

    /* --- Pie: hint de botón y versión --- */
    int hx = 20;
    wg_ui_pista(&hx, 250, WG_BOTON_CRUZ, "Seleccionar", WG_COL_APAGADO, 1.0f);
    const char *ver = "V 1.0";
    wg_text_draw(480 - wg_text_width(ver, 1.0f) - 12, 250, WG_COL_TENUE, ver);

    if (s->confirm) draw_confirm(s);

    wg_gfx_finish();
    wg_gfx_present();
}
