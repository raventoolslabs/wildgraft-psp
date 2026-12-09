/* result_scene.c — «Fusión completada» (estética del mock): cabecera, caja 3D con
 * la criatura y su composición a la izquierda, ficha (nombre, tipos, stats,
 * ataques) a la derecha. Se llega aquí al guardar una fusión en el lab. */
#include "result_scene.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include "../core/creature.h"
#include <pspctrl.h>
#include <stdio.h>

#define PI 3.14159265358979f

#define HDR_H   22
#define BAR_Y   246
#define COL_BOX    0xff05090bu   /* interior de la caja 3D */
#define COL_PANELO 0xff0c1218u   /* panel opaco */
#define COL_BORDE  0x40b4b89fu   /* borde fino de panel */
#define COL_SEP    0x14ffffffu   /* separadores y fondo de barra */

/* Caja del modelo (izquierda). */
#define MX 6
#define MY 26
#define MW 238
#define MH 216
/* Hueco 3D dentro de la caja: deja arriba sitio al recuadro de composición. */
#define M3X (MX + 1)
#define M3Y (MY + 30)
#define M3W (MW - 2)
#define M3H (MH - 31)

/* Ficha (derecha). */
#define RX 250
#define RY 26
#define RW 224
#define RH 216
#define X0 (RX + 8)
#define X1 (RX + RW - 8)

/* Lista de ataques. */
#define AT_Y    158
#define AT_PASO 10
#define AT_VIS  8

#define STAT_MAX 120   /* escala de las barras */

void result_scene_init(ResultScene *s, AppContext *app) {
    s->app = app;
    s->rot = 0.0f;
    s->t = 0.0f;
    s->scroll = 0;
    s->mont_ok = 0;

    /* Un slot de modelo por donante distinto; cada ranura apunta al suyo. */
    const Fusion *f = &app->fusion;
    int ids[WG_MODEL_SLOTS], ok[WG_MODEL_SLOTS], n = 0;
    const Mesh *fuente[WG_NUM_PARTES];
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        fuente[p] = 0;
        int id = f->donante_id[p];
        if (!id) continue;                       /* ranura vacía */
        int k = 0;
        while (k < n && ids[k] != id) k++;
        if (k == n) {
            ids[n] = id;
            ok[n] = app_load_model(n, id, &s->mesh[n]);
            n++;
        }
        if (ok[k]) fuente[p] = &s->mesh[k];
    }
    s->mont_ok = (montar(fuente, &s->mont) == 0);
}

SceneId result_scene_update(ResultScene *s, const WgInput *in, float dt) {
    if (in->pressed & PSP_CTRL_CIRCLE)
        return SCENE_LAB;

    int max_scroll = s->app->fusion.num_ataques - AT_VIS;
    if (max_scroll < 0) max_scroll = 0;
    if ((in->pressed & PSP_CTRL_UP)   && s->scroll > 0)          s->scroll--;
    if ((in->pressed & PSP_CTRL_DOWN) && s->scroll < max_scroll) s->scroll++;

    s->t += dt;
    s->rot += dt * 0.8f;
    if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;
    return SCENE_STAY;
}

/* Color de un donante: cian si es el A del lab, naranja si es el B. */
static unsigned int color_donante(const AppContext *app, const Criatura *c) {
    if (c && c == app->fusion_ab[0]) return WG_COL_CIAN;
    if (c && c == app->fusion_ab[1]) return WG_COL_NARANJA;
    return WG_COL_TEAL;
}

/* Recuadro «COMPOSICIÓN» sobre la esquina de la caja 3D. */
static void panel_composicion(const AppContext *app) {
    char nombre[32];
    const int cx = MX + 5, cy = MY + 5, xn = cx + 48;
    int w = 98;
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        const Criatura *d = app->fusion_donantes[p];
        if (!d) continue;
        wg_ascii_fold(d->nombre, nombre, sizeof nombre);
        int need = (xn - cx) + wg_text_width(nombre, 0.7f) + 6;
        if (need > w) w = need;
    }
    const int h = 15 + WG_NUM_PARTES * 11 + 2;
    wg_ui_rect(cx, cy, w, h, WG_COL_PANEL);
    wg_ui_rect(cx, cy, 2, h, WG_COL_LIMA);
    wg_text_draw_scaled(cx + 7, cy + 3, WG_COL_TEAL, "COMPOSICION", 0.7f);
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        const Criatura *d = app->fusion_donantes[p];
        int y = cy + 15 + p * 11;
        wg_text_draw_scaled(cx + 7, y, WG_COL_APAGADO, WG_PARTE_NOMBRE[p], 0.7f);
        if (d) {
            wg_ascii_fold(d->nombre, nombre, sizeof nombre);
            wg_text_draw_scaled(xn, y, color_donante(app, d), nombre, 0.7f);
        } else {
            wg_text_draw_scaled(xn, y, WG_COL_TENUE, "(vacia)", 0.7f);
        }
    }
}

/* Ficha derecha: nombre, tipos, estadísticas y ataques. */
static void panel_ficha(const ResultScene *s) {
    const AppContext *app = s->app;
    const Fusion *f = &app->fusion;
    char buf[64], nombre[40], na[24], nb[24];

    wg_ui_rect(RX, RY, RW, RH, COL_PANELO);
    wg_ui_border(RX, RY, RW, RH, 1, COL_BORDE);

    /* Nombre: ×2 si cabe (mayúsculas en RY+10..RY+27); si no, ×1 o pequeña. */
    wg_ascii_fold(f->nombre, nombre, sizeof nombre);
    float sn = wg_text_fit(nombre, X1 - X0, 2.0f);
    int yn = sn > 1.5f ? RY + 4 : (sn > 0.95f ? RY + 12 : RY + 14);
    wg_text_draw_scaled(X0, yn, 0xffffffffu, nombre, sn);
    int wnombre = wg_text_width(nombre, sn);

    /* «A x B» en pequeña: en la línea del nombre si cabe (misma línea base), si
     * no en la de los tipos; si tampoco, se omite (la composición ya lo dice). */
    const Criatura *A = app->fusion_ab[0], *B = app->fusion_ab[1];
    int wab = 0, wa = 0, wx = 0;
    if (A && B) {
        wg_ascii_fold(A->nombre, na, sizeof na);
        wg_ascii_fold(B->nombre, nb, sizeof nb);
        wa = wg_text_width(na, 0.7f);
        wx = wg_text_width(" x ", 0.7f);
        wab = wa + wx + wg_text_width(nb, 0.7f);
    }
    int y_ab = -1;
    const int yt = RY + 32;                                    /* tipos ×1 */
    if (wab && wnombre + 10 + wab <= X1 - X0)
        y_ab = sn > 1.5f ? yn + 15 : (sn > 0.95f ? yn + 3 : yn); /* base común */

    snprintf(buf, sizeof buf, "%s / %s", wg_tipo_nombre(f->tipo1), wg_tipo_nombre(f->tipo2));
    int wt_max = X1 - X0;
    if (y_ab < 0 && wab && wg_text_width(buf, 1.0f) + 10 + wab <= X1 - X0) {
        y_ab = yt + 3;
        wt_max = X1 - X0 - wab - 10;
    }
    float st = wg_text_fit(buf, wt_max, 1.0f);
    wg_text_draw_scaled(X0, st < 0.95f ? yt + 3 : yt, WG_COL_LIMA, buf, st);
    if (y_ab >= 0) {
        int x = X1 - wab;
        wg_text_draw_scaled(x, y_ab, WG_COL_CIAN, na, 0.7f);
        wg_text_draw_scaled(x + wa, y_ab, WG_COL_TENUE, " x ", 0.7f);
        wg_text_draw_scaled(x + wa + wx, y_ab, WG_COL_NARANJA, nb, 0.7f);
    }

    /* --- Estadísticas --- */
    wg_ui_rect(X0, RY + 49, X1 - X0, 1, COL_SEP);
    wg_text_draw_scaled(X0, RY + 52, WG_COL_TEAL, "ESTADISTICAS", 0.7f);
    static const char *const ETQ[5] = { "VIDA", "ATQ", "DEF", "VEL", "ESP" };
    const int val[5] = { f->vida, f->atq, f->def, f->vel, f->esp };
    /* Las barras toman el color del donante del torso (el 40 % de cada stat). */
    unsigned int cbar = color_donante(app, app->fusion_donantes[PARTE_TORSO]);
    const int bx = X0 + 30, bw = (X1 - 28) - bx;
    for (int i = 0; i < 5; i++) {
        int y = RY + 64 + i * 10;                 /* pequeña: mayúsculas y+2..y+8 */
        wg_text_draw_scaled(X0, y, WG_COL_APAGADO, ETQ[i], 0.7f);
        wg_ui_rect(bx, y + 3, bw, 4, COL_SEP);
        int fw = val[i] * bw / STAT_MAX;
        if (fw > bw) fw = bw;
        wg_ui_rect(bx, y + 3, fw, 4, cbar);
        snprintf(buf, sizeof buf, "%d", val[i]);
        /* ×1 con la misma línea base que la etiqueta pequeña (y+8 -> y-3+11). */
        wg_text_draw(X1 - wg_text_width(buf, 1.0f), y - 3, 0xffffffffu, buf);
    }

    /* --- Ataques --- */
    wg_ui_rect(X0, RY + 117, X1 - X0, 1, COL_SEP);
    const int yh = RY + 120;
    wg_text_draw_scaled(X0, yh, WG_COL_TEAL, "NV", 0.7f);
    wg_text_draw_scaled(X0 + 27, yh, WG_COL_TEAL, "ATAQUES", 0.7f);
    wg_text_draw_scaled(X1 - wg_text_width("POT", 0.7f), yh, WG_COL_TEAL, "POT", 0.7f);
    int n = f->num_ataques;
    if (n > AT_VIS) {                              /* indicadores de desplazamiento */
        int ax = X0 + 27 + wg_text_width("ATAQUES", 0.7f) + 8;
        unsigned int cu = s->scroll > 0 ? WG_COL_LIMA : 0xff3f5552u;
        unsigned int cd = s->scroll + AT_VIS < n ? WG_COL_LIMA : 0xff3f5552u;
        wg_ui_quad(ax + 3, yh + 2, ax + 6, yh + 7, ax, yh + 7, ax, yh + 7, cu);           /* ▲ */
        wg_ui_quad(ax + 10, yh + 3, ax + 16, yh + 3, ax + 13, yh + 8, ax + 13, yh + 8, cd); /* ▼ */
    }
    if (n == 0)
        wg_text_draw_scaled(X0, AT_Y, WG_COL_TENUE, "(sin datos de ataques)", 0.7f);
    for (int r = 0; r < AT_VIS && s->scroll + r < n; r++) {
        int i = s->scroll + r;
        const Ataque *a = ataque_por_id(&app->ataques, f->ataque_id[i]);
        if (!a) continue;
        int y = AT_Y + r * AT_PASO;
        snprintf(buf, sizeof buf, "%d", f->ataque_nivel[i]);
        wg_text_draw_scaled(X0, y, WG_COL_TENUE, buf, 0.7f);
        const Criatura *d = a->parte < WG_NUM_PARTES ? app->fusion_donantes[a->parte] : 0;
        wg_ui_rombo(X0 + 21, y + 5, 3, color_donante(app, d));
        wg_ascii_fold(a->nombre, nombre, sizeof nombre);
        wg_text_draw_scaled(X0 + 27, y, WG_COL_SALMON, nombre, 0.7f);
        if (a->potencia) {
            snprintf(buf, sizeof buf, "%d", a->potencia);
            wg_text_draw_scaled(X1 - wg_text_width(buf, 0.7f), y, 0xffffffffu, buf, 0.7f);
        }
    }
}

void result_scene_render(ResultScene *s, float fps) {
    (void)fps;
    const AppContext *app = s->app;

    wg_gfx_begin();

    /* ===== PASE A (2D): fondo, rejilla e interior de la caja 3D ===== */
    wg_text_begin();
    wg_ui_rect(0, 0, 480, 272, WG_COL_FONDO2);
    for (int gx = 0; gx < 480; gx += 16) wg_ui_rect(gx, 0, 1, 272, 0x0dc4d45f);
    for (int gy = 0; gy < 272; gy += 16) wg_ui_rect(0, gy, 480, 1, 0x0dc4d45f);
    wg_ui_rect(MX + 1, MY + 1, MW - 2, MH - 2, COL_BOX);

    /* ===== PASE B (3D): la criatura, confinada al hueco ===== */
    wg_gfx_resume_3d();
    if (s->mont_ok)
        wg_gfx_draw_montaje_en_caja(&s->mont, M3X, M3Y, M3W, M3H, s->rot, s->t,
                                    WG_DIBUJO_SUELO | WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO);
    wg_gfx_scissor_full();

    /* ===== PASE C (2D): UI opaca encima ===== */
    wg_text_begin();
    /* El 3D va recortado (scissor) al hueco: basta el borde de la caja. */
    wg_ui_border(MX, MY, MW, MH, 1, 0x403cf0c8);

    /* Cabecera. */
    wg_ui_rect(0, 0, 480, HDR_H, 0xf0060b0f);
    wg_ui_rect(0, HDR_H, 480, 1, 0x333cf0c8);
    wg_ui_rombo(10, HDR_H / 2, 5, WG_COL_LIMA);
    wg_text_draw_scaled(22, 3, WG_COL_LIMA, "FUSION COMPLETADA", 1.0f);
    const char *aux = app->fusion_guardada == WG_GUARDADA_NUEVA      ? "GUARDADO EN EL BESTIARIO"
                    : app->fusion_guardada == WG_GUARDADA_SOBRESCRITA ? "GUARDADO (SOBRESCRITO)"
                    :                                                   "GUARDADOS LLENOS: NO SE GUARDO";
    wg_text_draw_scaled(474 - wg_text_width(aux, 0.7f), 6,
                        app->fusion_guardada != WG_GUARDADA_NO ? WG_COL_TEAL : WG_COL_SALMON, aux, 0.7f);

    panel_composicion(app);
    panel_ficha(s);

    /* Barra de ayuda: controles reales de result_scene_update(), a la derecha. */
    wg_ui_rect(0, BAR_Y, 480, 272 - BAR_Y, 0xf0060b0f);
    wg_ui_rect(0, BAR_Y, 480, 1, 0x333cf0c8);
    const char *volver = "Volver al laboratorio";
    int w = 13 + wg_text_width(volver, 1.0f);
    if (app->fusion.num_ataques > AT_VIS) w += 12 + 13 + wg_text_width("Ataques", 1.0f);
    int hx = 472 - w;
    if (app->fusion.num_ataques > AT_VIS)
        wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUCETA_V, "Ataques", WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CIRCULO, volver, WG_COL_TEXTO, 1.0f);

    wg_gfx_finish();
    wg_gfx_present();
}
