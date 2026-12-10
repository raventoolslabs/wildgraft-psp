/* title_scene.c — Pantalla inicial, variante "cinemática" (mock 1c): fondo
 * teal-negro con panel diagonal de borde lima, logo de la quimera a la derecha y
 * menú vertical con barra de selección diagonal. Lógica de menú con ítems
 * bloqueados (aún no implementados). */
#include "title_scene.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>

/* Menú: num + etiqueta (MAYÚSCULAS) + destino + bloqueado. Solo los no
 * bloqueados se pueden seleccionar; el cursor arranca en el primero útil. */
static const struct { const char *num, *label; SceneId target; int bloqueado; } MENU[] = {
    { "01", "INICIAR PARTIDA",    SCENE_BATTLE_SELECT, 0 },  /* TODO: combate de prueba, no la partida real */
    { "02", "CARGAR PARTIDA",     SCENE_STAY,       1 },
    { "03", "LABORATORIO DE ADN", SCENE_LAB,        0 },
    { "04", "BESTIARIO",          SCENE_BESTIARIO,  0 },
    { "05", "SALIR",              SCENE_QUIT,       0 },
};
#define MENU_N ((int)(sizeof(MENU) / sizeof(MENU[0])))

void title_scene_init(TitleScene *s, AppContext *app) {
    s->app = app;
    s->sel = 0;        /* "Iniciar partida" */
    s->t = 0.0f;
}

SceneId title_scene_update(TitleScene *s, const WgInput *in, float dt) {
    if (in->pressed & (PSP_CTRL_UP | PSP_CTRL_LEFT))
        do { s->sel = (s->sel + MENU_N - 1) % MENU_N; } while (MENU[s->sel].bloqueado);
    if (in->pressed & (PSP_CTRL_DOWN | PSP_CTRL_RIGHT))
        do { s->sel = (s->sel + 1) % MENU_N; } while (MENU[s->sel].bloqueado);
    if ((in->pressed & (PSP_CTRL_CROSS | PSP_CTRL_START)) && !MENU[s->sel].bloqueado)
        return MENU[s->sel].target;

    s->t += dt;
    return SCENE_STAY;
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
        int bloq = MENU[i].bloqueado;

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

    wg_gfx_finish();
    wg_gfx_present();
}
