/* explore_ui.c — Interfaz común de las zonas explorables (ver explore_ui.h). */
#include "explore_ui.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <ctype.h>

#define TILE 32
#define COL_DIALOG 0xf0100e05u   /* rgba(5,14,16,.94) */

void explore_draw_place(const LevelMap *m) {
    char name[32];
    wg_ascii_fold(m->info->name, name, sizeof name);
    for (char *c = name; *c; c++) *c = (char)toupper((unsigned char)*c);
    wg_ui_rect(6, 5, wg_text_width(name, 1.0f) + 16, 17, EXPLORE_COL_HUD);
    wg_ui_rect(6, 5, 2, 17, WG_COL_LIMA);
    wg_text_draw(14, 6, WG_COL_LIMA, name);
}

void explore_draw_gate(const LevelMap *m, int cam_x, int cam_y) {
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

void explore_draw_alert(int x, int y) {
    const unsigned int red = 0xff2a3ad2u;                               /* #d23a2a */
    x += 7;
    y -= 45;
    wg_ui_rect(x, y, 18, 20, WG_COL_FONDO);
    wg_ui_rect(x + 2, y + 2, 14, 16, 0xffffffffu);
    wg_ui_rect(x + 8, y + 4, 3, 8, red);
    wg_ui_rect(x + 8, y + 14, 3, 2, red);
}

void explore_draw_dialog(const DialogBox *d, int top) {
    /* convert_data.py comprueba que cada texto quepa en 2 líneas de w - 18 px. */
    const int x = 8, w = WG_SCR_W - 16, h = 84, y = top ? 28 : WG_SCR_H - 6 - h;
    wg_ui_rect(x, y, w, h, COL_DIALOG);
    wg_ui_border(x, y, w, h, 1, d->color);
    wg_text_draw_scaled(x + 9, y + 5, d->color, d->kicker, 0.7f);
    wg_text_draw_scaled(x + w - 9 - wg_text_width(d->meta, 0.7f), y + 5, WG_COL_CALIDO, d->meta, 0.7f);
    wg_text_draw_scaled(x + 9, y + 16, 0xffffffffu, d->title, wg_text_fit(d->title, w - 18, 1.0f));
    wg_text_draw_wrapped(x + 9, y + 33, w - 18, 2, 15, 0xffd4d8c9u, d->text, 1.0f);
    int hx = x + w - 9 - wg_ui_pista_ancho(WG_BOTON_CRUZ, d->action, 1.0f);
    if (d->cancel) hx -= 12 + wg_ui_pista_ancho(WG_BOTON_CIRCULO, d->cancel, 1.0f);
    wg_ui_pista(&hx, y + h - 18, WG_BOTON_CRUZ, d->action, WG_COL_TEXTO, 1.0f);
    if (d->cancel) wg_ui_pista(&hx, y + h - 18, WG_BOTON_CIRCULO, d->cancel, WG_COL_TEXTO, 1.0f);
}

void explore_draw_pause(int sel, const char *leave) {
    const char *const item[2] = { "Continuar", leave };
    const int w = 200, h = 96, x = (WG_SCR_W - w) / 2, y = (WG_SCR_H - h) / 2;
    wg_ui_rect(0, 0, WG_SCR_W, WG_SCR_H, 0x80000000u);
    wg_ui_rect(x, y, w, h, 0xff1d1a0bu);
    wg_ui_border(x, y, w, h, 2, WG_COL_LIMA);
    wg_text_draw_scaled(x + (w - wg_text_width("PAUSA", 0.7f)) / 2, y + 8, WG_COL_TEAL, "PAUSA", 0.7f);
    for (int i = 0; i < 2; i++) {
        int on = (i == sel), iy = y + 26 + i * 22;
        if (on) wg_ui_rect(x + 8, iy, w - 16, 20, WG_COL_LIMA);
        wg_text_draw(x + (w - wg_text_width(item[i], 1.0f)) / 2, iy + 3,
                     on ? WG_COL_FONDO : WG_COL_TEXTO, item[i]);
    }
    int hx = x + (w - wg_ui_pista_ancho(WG_BOTON_CRUCETA_V, "Navegar", 0.7f) - 12
                  - wg_ui_pista_ancho(WG_BOTON_CRUZ, "Elegir", 0.7f)) / 2;
    wg_ui_pista(&hx, y + h - 15, WG_BOTON_CRUCETA_V, "Navegar", WG_COL_APAGADO, 0.7f);
    wg_ui_pista(&hx, y + h - 15, WG_BOTON_CRUZ, "Elegir", WG_COL_APAGADO, 0.7f);
}
