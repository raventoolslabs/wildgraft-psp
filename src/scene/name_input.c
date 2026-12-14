/* name_input.c — Teclado en pantalla (ver name_input.h). */
#include "name_input.h"
#include "../psp/audio.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <stdio.h>
#include <string.h>

/* 37 caracteres + DEL + OK = 39 celdas (3 filas × 13). */
static const char KEYS[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ";
enum { KEY_DEL = 37, KEY_OK, KEY_CELLS };
#define KEY_COLS 13
#define NAME_MAX_LEN 12

void name_input_open(NameInput *n, const char *suggested) {
    wg_ascii_fold(suggested, n->text, sizeof n->text);
    n->text[NAME_MAX_LEN] = '\0';
    n->len = (int)strlen(n->text);
    n->cell = KEY_OK;                           /* X acepta el nombre sugerido */
}

static void erase(NameInput *n) {
    if (n->len > 0) n->text[--n->len] = '\0';
}

NameResult name_input_update(NameInput *n, const WgInput *in) {
    unsigned p = in->pressed;
    if (p & PSP_CTRL_LEFT)  n->cell = (n->cell + KEY_CELLS - 1) % KEY_CELLS;
    if (p & PSP_CTRL_RIGHT) n->cell = (n->cell + 1) % KEY_CELLS;
    if (p & PSP_CTRL_UP)    n->cell = (n->cell + KEY_CELLS - KEY_COLS) % KEY_CELLS;
    if (p & PSP_CTRL_DOWN)  n->cell = (n->cell + KEY_COLS) % KEY_CELLS;
    if (p & (PSP_CTRL_LEFT | PSP_CTRL_RIGHT | PSP_CTRL_UP | PSP_CTRL_DOWN)) wg_sfx_play(WG_SFX_CURSOR);
    if (p & PSP_CTRL_CROSS) {
        if (n->cell == KEY_OK) return NAME_ACCEPTED;
        if (n->cell == KEY_DEL) erase(n);
        else if (n->len < NAME_MAX_LEN) {
            n->text[n->len++] = KEYS[n->cell];
            n->text[n->len] = '\0';
        }
    }
    if (p & PSP_CTRL_SQUARE) erase(n);
    if (p & PSP_CTRL_START)  return NAME_ACCEPTED;
    if (p & PSP_CTRL_CIRCLE) return NAME_CANCELLED;
    return NAME_EDITING;
}

const char *name_input_value(const NameInput *n) {
    return n->len ? n->text : "Sin nombre";
}

void name_input_render(const NameInput *n, const char *title) {
    const int pw = 300, ph = 176, px = (480 - pw) / 2, py = (272 - ph) / 2;
    char buf[WG_GUARDADO_NOMBRE_CAP + 2];
    wg_ui_rect(0, 0, 480, 272, WG_COL_OVERLAY);
    wg_ui_rect(px, py, pw, ph, 0xff0b1a1d);
    wg_ui_border(px, py, pw, ph, 2, WG_COL_LIMA);
    wg_text_draw_scaled(px + (pw - wg_text_width(title, 0.7f)) / 2, py + 8, WG_COL_TEAL, title, 0.7f);

    snprintf(buf, sizeof buf, "%s_", n->text);              /* nombre + cursor */
    float sc = wg_text_fit(buf, pw - 30, 2.0f);
    wg_text_draw_scaled(px + (pw - wg_text_width(buf, sc)) / 2, py + 24, WG_COL_TEXTO, buf, sc);

    const int cw = 20, ch = 20;
    int kx = px + (pw - KEY_COLS * cw) / 2, ky = py + 56;
    for (int c = 0; c < KEY_CELLS; c++) {
        int cx = kx + (c % KEY_COLS) * cw, cy = ky + (c / KEY_COLS) * ch;
        int on = (c == n->cell);
        if (on) wg_ui_rect(cx, cy, cw - 2, ch - 2, WG_COL_LIMA);
        else    wg_ui_border(cx, cy, cw - 2, ch - 2, 1, 0x40b4b89f);
        char key[2] = { '_', 0 };
        if (c < KEY_DEL && KEYS[c] != ' ') key[0] = KEYS[c];
        const char *label = c == KEY_DEL ? "DEL" : c == KEY_OK ? "OK" : key;
        wg_text_draw_scaled(cx + (cw - 2 - wg_text_width(label, 0.7f)) / 2, cy + 4,
                            on ? WG_COL_FONDO : WG_COL_TEXTO, label, 0.7f);
    }

    int hx = px + 10, hy = py + ph - 15;
    wg_ui_pista(&hx, hy, WG_BOTON_CRUZ,     "Elegir",   WG_COL_APAGADO, 0.7f);
    wg_ui_pista(&hx, hy, WG_BOTON_CUADRADO, "Borrar",   WG_COL_APAGADO, 0.7f);
    wg_ui_pista(&hx, hy, WG_BOTON_START,    "Guardar",  WG_COL_APAGADO, 0.7f);
    wg_ui_pista(&hx, hy, WG_BOTON_CIRCULO,  "Cancelar", WG_COL_APAGADO, 0.7f);
}
